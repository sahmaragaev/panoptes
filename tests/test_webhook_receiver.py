import os
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import MagicMock, patch

import pytest

sys.path.insert(
    0,
    os.path.join(
        os.path.dirname(__file__), "..", "remediation", "webhook-receiver"
    ),
)

with patch("builtins.open", MagicMock()), patch(
    "yaml.safe_load",
    return_value={
        "cooldown": {"duration_minutes": 30},
        "ansible": {
            "playbook_dir": "/app/ansible/playbooks",
            "inventory": "/app/ansible/inventory/hosts.yml",
        },
        "logging": {"file": "/dev/null", "level": "INFO"},
    },
):
    import receiver

from fastapi.testclient import TestClient

client = TestClient(receiver.app)

SAMPLE_ALERT_PAYLOAD = {
    "version": "4",
    "groupKey": "test",
    "status": "firing",
    "receiver": "webhook-remediation",
    "alerts": [
        {
            "status": "firing",
            "labels": {
                "alertname": "DiskSpaceCritical",
                "severity": "critical",
                "instance": "panoptes-vps:9100",
                "remediation": "disk_cleanup",
            },
            "annotations": {
                "summary": "Disk space critical on panoptes-vps:9100",
                "description": "Disk usage is above 90%",
            },
            "startsAt": "2026-01-01T00:00:00Z",
            "endsAt": "0001-01-01T00:00:00Z",
        }
    ],
}


@pytest.fixture(autouse=True)
def _reset_state():
    receiver.cooldowns.clear()
    receiver.history.clear()
    yield
    receiver.cooldowns.clear()
    receiver.history.clear()


@patch("receiver.subprocess.run")
def test_webhook_valid_payload(mock_run):
    mock_run.return_value = MagicMock(returncode=0, stdout="ok", stderr="")

    response = client.post("/webhook", json=SAMPLE_ALERT_PAYLOAD)

    assert response.status_code == 200
    data = response.json()
    assert len(data["results"]) == 1
    assert data["results"][0]["remediation"] == "disk_cleanup"
    assert data["results"][0]["target_host"] == "panoptes-vps"


@patch("receiver.subprocess.run")
def test_webhook_cooldown(mock_run):
    mock_run.return_value = MagicMock(returncode=0, stdout="ok", stderr="")

    first_response = client.post("/webhook", json=SAMPLE_ALERT_PAYLOAD)
    assert first_response.status_code == 200

    second_response = client.post("/webhook", json=SAMPLE_ALERT_PAYLOAD)
    assert second_response.status_code == 200
    data = second_response.json()
    assert data["results"][0]["status"] == "skipped"
    assert data["results"][0]["reason"] == "cooldown active"


@patch("receiver.subprocess.run")
def test_webhook_unknown_remediation(mock_run):
    payload = {
        "version": "4",
        "groupKey": "test",
        "status": "firing",
        "receiver": "webhook-remediation",
        "alerts": [
            {
                "status": "firing",
                "labels": {
                    "alertname": "TestAlert",
                    "severity": "warning",
                    "instance": "host1:9100",
                    "remediation": "unknown_type",
                },
                "annotations": {
                    "summary": "Test alert",
                    "description": "Testing unknown remediation",
                },
                "startsAt": "2026-01-01T00:00:00Z",
                "endsAt": "0001-01-01T00:00:00Z",
            }
        ],
    }

    response = client.post("/webhook", json=payload)
    assert response.status_code == 200
    data = response.json()
    assert data["results"][0]["status"] == "skipped"
    assert "unknown remediation" in data["results"][0]["reason"]


def test_webhook_no_remediation_label():
    payload = {
        "version": "4",
        "groupKey": "test",
        "status": "firing",
        "receiver": "webhook-remediation",
        "alerts": [
            {
                "status": "firing",
                "labels": {
                    "alertname": "HighCPU",
                    "severity": "warning",
                    "instance": "host1:9100",
                },
                "annotations": {
                    "summary": "High CPU usage",
                    "description": "CPU above 90%",
                },
                "startsAt": "2026-01-01T00:00:00Z",
                "endsAt": "0001-01-01T00:00:00Z",
            }
        ],
    }

    response = client.post("/webhook", json=payload)
    assert response.status_code == 200
    data = response.json()
    assert data["results"][0]["status"] == "skipped"
    assert data["results"][0]["reason"] == "no remediation label"


def test_health_endpoint():
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "healthy"}


@patch("receiver.subprocess.run")
def test_history_endpoint(mock_run):
    mock_run.return_value = MagicMock(returncode=0, stdout="ok", stderr="")

    client.post("/webhook", json=SAMPLE_ALERT_PAYLOAD)

    response = client.get("/history")
    assert response.status_code == 200
    data = response.json()
    assert len(data["history"]) == 1
    assert data["history"][0]["alert"] == "DiskSpaceCritical"
    assert data["history"][0]["remediation"] == "disk_cleanup"
    assert data["history"][0]["target_host"] == "panoptes-vps"


@patch("receiver.subprocess.run")
def test_cooldowns_endpoint(mock_run):
    mock_run.return_value = MagicMock(returncode=0, stdout="ok", stderr="")

    client.post("/webhook", json=SAMPLE_ALERT_PAYLOAD)

    response = client.get("/cooldowns")
    assert response.status_code == 200
    data = response.json()
    assert "panoptes-vps:disk_cleanup" in data["cooldowns"]
    cooldown_entry = data["cooldowns"]["panoptes-vps:disk_cleanup"]
    assert "remaining_seconds" in cooldown_entry
    assert cooldown_entry["remaining_seconds"] > 0


def test_webhook_empty_alerts():
    payload = {
        "version": "4",
        "groupKey": "test",
        "status": "firing",
        "receiver": "webhook-remediation",
        "alerts": [],
    }

    response = client.post("/webhook", json=payload)
    assert response.status_code == 200
    data = response.json()
    assert data["results"] == []


@patch("receiver.subprocess.run")
def test_webhook_skips_resolved_alert(mock_run):
    payload = {
        "status": "resolved",
        "alerts": [
            {
                "status": "resolved",
                "labels": {
                    "alertname": "DiskSpaceCritical",
                    "instance": "panoptes-vps:9100",
                    "remediation": "disk_cleanup",
                },
            }
        ],
    }

    response = client.post("/webhook", json=payload)
    assert response.status_code == 200
    data = response.json()
    assert data["results"][0]["status"] == "skipped"
    assert "resolved" in data["results"][0]["reason"]
    mock_run.assert_not_called()


@patch("receiver.subprocess.run")
def test_webhook_restart_service_uses_systemd_name_label(mock_run):
    mock_run.return_value = MagicMock(returncode=0, stdout="ok", stderr="")

    payload = {
        "status": "firing",
        "alerts": [
            {
                "status": "firing",
                "labels": {
                    "alertname": "SystemdServiceFailed",
                    "instance": "panoptes-vps:9100",
                    "job": "node-exporter",
                    "name": "nginx.service",
                    "remediation": "restart_service",
                },
            }
        ],
    }

    response = client.post("/webhook", json=payload)
    assert response.status_code == 200
    assert response.json()["results"][0]["status"] == "success"

    cmd = mock_run.call_args[0][0]
    assert "service_name=nginx.service" in cmd


@patch("receiver.subprocess.run")
def test_webhook_invalid_input_skips_without_crashing_batch(mock_run):
    mock_run.return_value = MagicMock(returncode=0, stdout="ok", stderr="")

    payload = {
        "status": "firing",
        "alerts": [
            {
                "status": "firing",
                "labels": {
                    "alertname": "BadHost",
                    "instance": "bad;host:9100",
                    "remediation": "disk_cleanup",
                },
            },
            {
                "status": "firing",
                "labels": {
                    "alertname": "DiskSpaceCritical",
                    "instance": "panoptes-vps:9100",
                    "remediation": "disk_cleanup",
                },
            },
        ],
    }

    response = client.post("/webhook", json=payload)
    assert response.status_code == 200
    results = response.json()["results"]
    assert len(results) == 2
    assert results[0]["status"] == "skipped"
    assert "Invalid input" in results[0]["reason"]
    assert results[1]["status"] == "success"
    mock_run.assert_called_once()


def test_webhook_invalid_json_returns_400():
    response = client.post(
        "/webhook",
        content="not json",
        headers={"Content-Type": "application/json"},
    )
    assert response.status_code == 400


@patch("receiver.subprocess.run")
def test_webhook_concurrent_requests_respect_cooldown(mock_run):
    started = threading.Event()
    release = threading.Event()

    def slow_run(*args, **kwargs):
        started.set()
        release.wait(timeout=5)
        return MagicMock(returncode=0, stdout="ok", stderr="")

    mock_run.side_effect = slow_run

    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(client.post, "/webhook", json=SAMPLE_ALERT_PAYLOAD)
        assert started.wait(timeout=5)

        second = client.post("/webhook", json=SAMPLE_ALERT_PAYLOAD)
        health = client.get("/health")
        release.set()
        first_resp = first.result(timeout=5)

    assert health.status_code == 200
    assert first_resp.status_code == 200
    assert first_resp.json()["results"][0]["status"] == "success"
    assert second.status_code == 200
    assert second.json()["results"][0]["status"] == "skipped"
    assert second.json()["results"][0]["reason"] == "cooldown active"
    mock_run.assert_called_once()


def _service_alert(service, **labels):
    return {
        "status": "firing",
        "labels": {
            "alertname": "SystemdServiceFailed",
            "instance": "node-exporter:9100",
            "hostname": "panoptes-vps",
            "name": service,
            "remediation": "restart_service",
            **labels,
        },
    }


@patch("receiver.subprocess.run")
def test_webhook_targets_hostname_label(mock_run):
    mock_run.return_value = MagicMock(returncode=0, stdout="ok", stderr="")
    client.post("/webhook", json={"alerts": [_service_alert("nginx.service")]})
    assert "target_host=panoptes-vps" in mock_run.call_args[0][0]


@patch("receiver.subprocess.run")
def test_webhook_reports_failure_when_host_not_in_inventory(mock_run):
    mock_run.return_value = MagicMock(
        returncode=0, stdout="skipping: no hosts matched", stderr=""
    )
    response = client.post("/webhook", json=SAMPLE_ALERT_PAYLOAD)
    assert response.json()["results"][0]["status"] == "failed"


@patch("receiver.subprocess.run")
def test_webhook_restarts_each_failed_service(mock_run):
    mock_run.return_value = MagicMock(returncode=0, stdout="ok", stderr="")
    alerts = [
        _service_alert("nginx.service"),
        _service_alert("getty@tty1.service"),
        _service_alert("nginx.service"),
    ]
    response = client.post("/webhook", json={"alerts": alerts})
    statuses = [r["status"] for r in response.json()["results"]]
    assert statuses == ["success", "success", "skipped"]


@patch("receiver.subprocess.run")
def test_webhook_skips_tenant_alerts(mock_run):
    alert = _service_alert("nginx.service", tenant="acme")
    response = client.post("/webhook", json={"alerts": [alert]})
    assert response.json()["results"][0]["status"] == "skipped"
    mock_run.assert_not_called()


@pytest.mark.parametrize("bad_host", ["all", "localhost", "127.0.0.1", "panoptes-vps:localhost"])
@patch("receiver.subprocess.run")
def test_webhook_rejects_ansible_host_patterns_and_localhost(mock_run, bad_host):
    alert = _service_alert("nginx.service", hostname=bad_host)
    response = client.post("/webhook", json={"alerts": [alert]})
    assert response.status_code == 200
    result = response.json()["results"][0]
    assert result["status"] == "skipped"
    assert "Invalid input" in result["reason"]
    mock_run.assert_not_called()


@patch("receiver.subprocess.run")
def test_webhook_rejects_inventory_group_and_unknown_host(mock_run, tmp_path):
    inv = tmp_path / "hosts.yml"
    inv.write_text(
        "all:\n"
        "  children:\n"
        "    linux_servers:\n"
        "      hosts:\n"
        "        panoptes-vps:\n"
        "          ansible_connection: ssh\n"
    )
    mock_run.return_value = MagicMock(returncode=0, stdout="ok", stderr="")

    with patch.object(receiver, "INVENTORY", str(inv)):
        alerts = [
            _service_alert("nginx.service", hostname="linux_servers"),
            _service_alert("nginx.service", hostname="other-host"),
            _service_alert("nginx.service", hostname="panoptes-vps"),
        ]
        response = client.post("/webhook", json={"alerts": alerts})

    results = response.json()["results"]
    assert [r["status"] for r in results] == ["skipped", "skipped", "success"]
    mock_run.assert_called_once()


@pytest.mark.parametrize("service", ["sshd.service", "ssh.service", "docker.service"])
@patch("receiver.subprocess.run")
def test_webhook_skips_protected_services(mock_run, service):
    response = client.post("/webhook", json={"alerts": [_service_alert(service)]})
    assert response.status_code == 200
    result = response.json()["results"][0]
    assert result["status"] == "skipped"
    assert "protected service" in result["reason"]
    mock_run.assert_not_called()


@patch("receiver.subprocess.run")
def test_webhook_bearer_auth_when_configured(mock_run):
    mock_run.return_value = MagicMock(returncode=0, stdout="ok", stderr="")

    with patch.dict(os.environ, {"WEBHOOK_AUTH_TOKEN": "s3cr3t-token"}):
        assert client.get("/health").status_code == 200
        assert client.post("/webhook", json=SAMPLE_ALERT_PAYLOAD).status_code == 401
        assert client.get("/history").status_code == 401
        assert client.get("/cooldowns").status_code == 401
        assert (
            client.post(
                "/webhook",
                json=SAMPLE_ALERT_PAYLOAD,
                headers={"Authorization": "Bearer wrong"},
            ).status_code
            == 401
        )
        ok = client.post(
            "/webhook",
            json=SAMPLE_ALERT_PAYLOAD,
            headers={"Authorization": "Bearer s3cr3t-token"},
        )
        assert ok.status_code == 200
        assert client.get("/history", headers={"Authorization": "Bearer s3cr3t-token"}).status_code == 200


def test_webhook_rejects_oversized_body():
    oversized = b'{"alerts":[]}' + b" " * (receiver.MAX_WEBHOOK_BODY_BYTES + 1)
    response = client.post(
        "/webhook",
        content=oversized,
        headers={"Content-Type": "application/json"},
    )
    assert response.status_code == 413
