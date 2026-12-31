import asyncio
import hmac
import json
import logging
import os
import re
import subprocess
import threading
from datetime import datetime, timedelta, timezone
from typing import Any

import yaml
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

with open(os.path.join(os.path.dirname(__file__), "config.yaml"), "r") as f:
    CONFIG = yaml.safe_load(f)

COOLDOWN_DURATION = timedelta(minutes=CONFIG["cooldown"]["duration_minutes"])
PLAYBOOK_DIR = CONFIG["ansible"]["playbook_dir"]
INVENTORY = CONFIG["ansible"]["inventory"]

log_level = getattr(logging, CONFIG["logging"]["level"], logging.INFO)
log_formatter = logging.Formatter("%(asctime)s - %(levelname)s - %(message)s")

logger = logging.getLogger("remediation")
logger.setLevel(log_level)

console_handler = logging.StreamHandler()
console_handler.setLevel(log_level)
console_handler.setFormatter(log_formatter)
logger.addHandler(console_handler)

try:
    file_handler = logging.FileHandler(CONFIG["logging"]["file"])
    file_handler.setLevel(log_level)
    file_handler.setFormatter(log_formatter)
    logger.addHandler(file_handler)
except OSError:
    logger.warning(
        "Log file %s is not writable; logging to stderr only",
        CONFIG["logging"]["file"],
    )

app = FastAPI(title="Panoptes Remediation Webhook Receiver")

PLAYBOOK_MAP = {
    "disk_cleanup": "playbooks/disk_cleanup.yml",
    "restart_service": "playbooks/restart_service.yml",
    "clear_memory": "playbooks/clear_memory.yml",
    "rotate_logs": "playbooks/rotate_logs.yml",
    "docker_cleanup": "playbooks/docker_cleanup.yml",
}

cooldowns: dict[str, datetime] = {}
history: list[dict[str, Any]] = []
MAX_HISTORY = 50
MAX_WEBHOOK_BODY_BYTES = 1 << 20

RESERVED_HOSTS = frozenset({"all", "localhost", "ungrouped", "127.0.0.1", "::1"})
PROTECTED_SERVICES = frozenset({
    "ssh",
    "ssh.service",
    "sshd",
    "sshd.service",
    "docker",
    "docker.service",
    "containerd",
    "containerd.service",
    "systemd-journald",
    "systemd-journald.service",
    "systemd-udevd",
    "systemd-udevd.service",
    "networking",
    "networking.service",
    "networkmanager",
    "networkmanager.service",
    "systemd-networkd",
    "systemd-networkd.service",
})

_cooldowns_lock = threading.Lock()
_history_lock = threading.Lock()


def validate_input(value: str) -> str:
    if not value or value.startswith("-") or not re.fullmatch(r"[a-zA-Z0-9_.:@-]+", value):
        raise ValueError(f"Invalid input: {value}")
    return value


def validate_host(value: str) -> str:
    if (
        not value
        or value.startswith("-")
        or value.lower() in RESERVED_HOSTS
        or not re.fullmatch(r"[a-zA-Z0-9_.-]+", value)
    ):
        raise ValueError(f"Invalid input: {value}")
    return value


def _collect_hosts(node: Any, out: set[str]) -> None:
    if not isinstance(node, dict):
        return
    hosts = node.get("hosts")
    if isinstance(hosts, dict):
        for host in hosts:
            if isinstance(host, str) and host.lower() not in RESERVED_HOSTS:
                out.add(host)
    children = node.get("children")
    if isinstance(children, dict):
        for child in children.values():
            _collect_hosts(child, out)


def load_inventory_hosts() -> set[str] | None:
    if not os.path.isfile(INVENTORY):
        return None
    try:
        with open(INVENTORY, "r") as f:
            data = yaml.safe_load(f)
    except Exception:
        logger.warning("Failed to parse inventory file %s", INVENTORY)
        return set()
    if not isinstance(data, dict):
        return set()
    hosts: set[str] = set()
    for group in data.values():
        _collect_hosts(group, hosts)
    return hosts


def _check_auth(request: Request) -> JSONResponse | None:
    token = os.environ.get("WEBHOOK_AUTH_TOKEN", "")
    if not token:
        return None
    auth_header = request.headers.get("authorization", "")
    scheme, _, provided = auth_header.partition(" ")
    if scheme.lower() != "bearer" or not hmac.compare_digest(provided, token):
        return JSONResponse(status_code=401, content={"error": "unauthorized"})
    return None


def is_in_cooldown(host: str, remediation: str) -> bool:
    key = f"{host}:{remediation}"
    with _cooldowns_lock:
        if key in cooldowns:
            if datetime.now(timezone.utc) - cooldowns[key] < COOLDOWN_DURATION:
                return True
            del cooldowns[key]
    return False


def set_cooldown(host: str, remediation: str) -> None:
    key = f"{host}:{remediation}"
    with _cooldowns_lock:
        cooldowns[key] = datetime.now(timezone.utc)


def try_acquire_cooldown(host: str, remediation: str) -> bool:
    key = f"{host}:{remediation}"
    now = datetime.now(timezone.utc)
    with _cooldowns_lock:
        started = cooldowns.get(key)
        if started is not None and now - started < COOLDOWN_DURATION:
            return False
        cooldowns[key] = now
        return True


def run_playbook(playbook: str, target_host: str, extra_vars: dict | None = None) -> dict:
    playbook_path = os.path.join(PLAYBOOK_DIR, os.path.basename(playbook))
    validate_host(target_host)
    cmd = [
        "ansible-playbook",
        playbook_path,
        "-i", INVENTORY,
        "--extra-vars", f"target_host={target_host}",
    ]
    if extra_vars:
        for k, v in extra_vars.items():
            validate_input(v)
            cmd.extend(["--extra-vars", f"{k}={v}"])

    logger.info("Running: %s", " ".join(cmd))

    try:
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=300,
        )
        # ansible-playbook exits 0 when the target is missing from the inventory.
        if result.returncode == 0 and "no hosts matched" in result.stdout:
            logger.error("Host %s is not in the Ansible inventory", target_host)
            return {
                "returncode": -1,
                "stdout": result.stdout,
                "stderr": f"Host {target_host} is not in the Ansible inventory",
            }
        if result.returncode != 0:
            logger.error(
                "Playbook %s failed with code %s: %s",
                playbook, result.returncode, (result.stdout + result.stderr)[-2000:],
            )
        return {
            "returncode": result.returncode,
            "stdout": result.stdout,
            "stderr": result.stderr,
        }
    except subprocess.TimeoutExpired:
        logger.error("Playbook timed out: %s", playbook)
        return {
            "returncode": -1,
            "stdout": "",
            "stderr": "Playbook execution timed out after 300 seconds",
        }
    except FileNotFoundError:
        logger.error("ansible-playbook binary not found")
        return {
            "returncode": -1,
            "stdout": "",
            "stderr": "ansible-playbook binary not found",
        }


def add_history(entry: dict) -> None:
    with _history_lock:
        history.insert(0, entry)
        while len(history) > MAX_HISTORY:
            history.pop()


@app.post("/webhook")
async def webhook(request: Request):
    auth_error = _check_auth(request)
    if auth_error is not None:
        return auth_error

    content_length = request.headers.get("content-length")
    if content_length is not None:
        try:
            if int(content_length) > MAX_WEBHOOK_BODY_BYTES:
                return JSONResponse(status_code=413, content={"error": "request body too large"})
        except ValueError:
            return JSONResponse(status_code=400, content={"error": "invalid content-length"})

    raw_body = await request.body()
    if len(raw_body) > MAX_WEBHOOK_BODY_BYTES:
        return JSONResponse(status_code=413, content={"error": "request body too large"})

    try:
        payload = json.loads(raw_body)
    except Exception:
        return JSONResponse(status_code=400, content={"error": "invalid json"})

    if not isinstance(payload, dict):
        return JSONResponse(status_code=400, content={"error": "invalid payload"})

    alerts = payload.get("alerts")
    if alerts is None:
        alerts = []
    if not isinstance(alerts, list):
        return JSONResponse(status_code=400, content={"error": "invalid payload"})

    allowed_hosts = load_inventory_hosts()
    results = []

    for alert in alerts:
        if not isinstance(alert, dict):
            results.append({
                "alert": "unknown",
                "status": "skipped",
                "reason": "invalid alert object",
            })
            continue

        labels = alert.get("labels", {})
        annotations = alert.get("annotations", {})
        remediation = labels.get("remediation", annotations.get("remediation", ""))
        instance = labels.get("instance", "localhost")
        # "instance" is the scrape address (e.g. a container name), so prefer the real hostname.
        target_host = labels.get("hostname") or instance.split(":")[0]
        alert_name = labels.get("alertname", "unknown")
        service_name = (
            labels.get("service_name")
            or labels.get("name")
            or labels.get("job")
            or "unknown"
        )
        status = alert.get("status", payload.get("status", "firing"))

        if status != "firing":
            results.append({
                "alert": alert_name,
                "status": "skipped",
                "reason": f"alert status is {status}",
            })
            continue

        if not remediation:
            logger.warning("No remediation label for alert: %s", alert_name)
            results.append({
                "alert": alert_name,
                "status": "skipped",
                "reason": "no remediation label",
            })
            continue

        # Remote agents choose their own hostname, which could collide with one of ours.
        if labels.get("tenant"):
            results.append({
                "alert": alert_name,
                "status": "skipped",
                "reason": "tenant alerts are not remediated",
            })
            continue

        if remediation not in PLAYBOOK_MAP:
            logger.warning("Unknown remediation: %s", remediation)
            results.append({
                "alert": alert_name,
                "status": "skipped",
                "reason": f"unknown remediation: {remediation}",
            })
            continue

        extra_vars = {}
        cooldown_action = remediation
        if remediation == "restart_service":
            if service_name.lower() in PROTECTED_SERVICES:
                logger.warning("Refusing to restart protected service: %s", service_name)
                results.append({
                    "alert": alert_name,
                    "status": "skipped",
                    "reason": f"protected service: {service_name}",
                })
                continue
            extra_vars["service_name"] = service_name
            cooldown_action = f"{remediation}:{service_name}"

        try:
            validate_host(target_host)
            for v in extra_vars.values():
                validate_input(v)
        except ValueError as exc:
            logger.warning("Skipping alert %s: %s", alert_name, exc)
            results.append({
                "alert": alert_name,
                "status": "skipped",
                "reason": str(exc),
            })
            continue

        if allowed_hosts is not None and target_host not in allowed_hosts:
            logger.warning("Target host %s is not in inventory", target_host)
            results.append({
                "alert": alert_name,
                "status": "skipped",
                "reason": f"host not in inventory: {target_host}",
            })
            continue

        if not try_acquire_cooldown(target_host, cooldown_action):
            logger.info("Cooldown active for %s on %s", cooldown_action, target_host)
            results.append({
                "alert": alert_name,
                "status": "skipped",
                "reason": "cooldown active",
            })
            continue

        logger.info("Executing %s for alert %s on %s", remediation, alert_name, target_host)

        playbook_result = await asyncio.to_thread(
            run_playbook, PLAYBOOK_MAP[remediation], target_host, extra_vars
        )

        entry = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "alert": alert_name,
            "remediation": remediation,
            "target_host": target_host,
            "returncode": playbook_result["returncode"],
            "status": "success" if playbook_result["returncode"] == 0 else "failed",
        }
        add_history(entry)

        results.append({
            "alert": alert_name,
            "remediation": remediation,
            "target_host": target_host,
            "status": entry["status"],
        })

    return JSONResponse(content={"results": results})


@app.get("/health")
async def health():
    return {"status": "healthy"}


@app.get("/history")
async def get_history(request: Request):
    auth_error = _check_auth(request)
    if auth_error is not None:
        return auth_error
    with _history_lock:
        return {"history": list(history)}


@app.get("/cooldowns")
async def get_cooldowns(request: Request):
    auth_error = _check_auth(request)
    if auth_error is not None:
        return auth_error
    now = datetime.now(timezone.utc)
    active = {}
    expired_keys = []

    with _cooldowns_lock:
        for key, timestamp in cooldowns.items():
            elapsed = now - timestamp
            if elapsed < COOLDOWN_DURATION:
                remaining = COOLDOWN_DURATION - elapsed
                active[key] = {
                    "started": timestamp.isoformat(),
                    "remaining_seconds": int(remaining.total_seconds()),
                }
            else:
                expired_keys.append(key)

        for key in expired_keys:
            del cooldowns[key]

    return {"cooldowns": active}
