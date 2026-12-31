```
 ██████╗  █████╗ ███╗   ██╗ ██████╗ ██████╗ ████████╗███████╗███████╗
 ██╔══██╗██╔══██╗████╗  ██║██╔═══██╗██╔══██╗╚══██╔══╝██╔════╝██╔════╝
 ██████╔╝███████║██╔██╗ ██║██║   ██║██████╔╝   ██║   █████╗  ███████╗
 ██╔═══╝ ██╔══██║██║╚██╗██║██║   ██║██╔═══╝    ██║   ██╔══╝  ╚════██║
 ██║     ██║  ██║██║ ╚████║╚██████╔╝██║        ██║   ███████╗███████║
 ╚═╝     ╚═╝  ╚═╝╚═╝  ╚═══╝ ╚═════╝ ╚═╝        ╚═╝   ╚══════╝╚══════╝
 Unified Monitoring & Alerting System
```

![Build Status](https://img.shields.io/badge/build-passing-brightgreen)
![License](https://img.shields.io/badge/license-MIT-blue)
![Docker](https://img.shields.io/badge/docker-compose-2496ED?logo=docker&logoColor=white)
![Kubernetes](https://img.shields.io/badge/kubernetes-K3s-326CE5?logo=kubernetes&logoColor=white)
![Prometheus](https://img.shields.io/badge/prometheus-v3.2.1-E6522C?logo=prometheus&logoColor=white)
![Grafana](https://img.shields.io/badge/grafana-v11.5.2-F46800?logo=grafana&logoColor=white)

---

## Overview

**PANOPTES** (Unified Monitoring & Alerting System) -- named after the all-seeing giant of Greek mythology -- is a comprehensive monitoring and alerting platform for self-hosted servers and networks. It integrates Prometheus, Grafana, Loki, snmp_exporter, and custom-built components into a single, cohesive platform deployed on Kubernetes (K3s). Panoptes provides real-time infrastructure observability, intelligent alerting with multi-channel notifications, log aggregation, SNMP network device monitoring, and automated self-healing remediation -- so that problems are noticed early and the routine ones are repaired without anyone being woken up. A built-in SaaS mode with Grafana Alloy remote agents allows monitoring of distributed hosts behind NAT or firewalls.

---

## Architecture

```mermaid
flowchart TB
    subgraph Targets["Monitored Infrastructure"]
        Linux["Linux Servers"]
        Windows["Windows / Active Directory"]
        Docker["Docker Containers"]
        NetDev["Network Devices\n(SNMP)"]
        Remote["Remote Hosts\n(behind NAT)"]
    end

    subgraph Collectors["Data Collection"]
        NE["Node Exporter\n:9100"]
        CE["Custom Exporter\n:9101"]
        CA["cAdvisor\n:8080"]
        PT["Promtail"]
        SE["snmp_exporter\n:9116"]
        AL["Grafana Alloy\n(remote agent)"]
    end

    subgraph Core["Core Platform"]
        PR["Prometheus\n:9090"]
        LK["Loki\n:3100"]
        AM["Alertmanager\n:9093"]
        NG["nginx Gateway\n:8080"]
    end

    subgraph Visualization["Visualization & Notification"]
        GR["Grafana\n:3000"]
        TG["Telegram"]
        EM["Email / SMTP"]
    end

    subgraph Remediation["Auto-Remediation"]
        WH["Webhook Receiver\n:5001"]
        AN["Ansible Playbooks"]
    end

    Linux --> NE
    Linux --> PT
    Windows --> CE
    Docker --> CA
    Docker --> PT
    NetDev --> SE

    Remote --> AL
    AL -->|"push metrics"| NG
    AL -->|"push logs"| NG
    NG --> PR
    NG --> LK

    NE --> PR
    CE --> PR
    CA --> PR
    SE --> PR
    PT --> LK

    PR --> AM
    PR --> GR
    LK --> GR

    AM --> TG
    AM --> EM
    AM --> WH

    WH --> AN
    AN --> Linux
    AN --> Docker
```

---

## Quick Start

```bash
# 1. Clone the repository
git clone https://github.com/sahmaragaev/panoptes.git && cd panoptes

# 2. Create your environment configuration
cp .env.example .env   # Edit .env with your actual credentials

# 3. Start all services
make up
```

Grafana will be available at [http://localhost:3000](http://localhost:3000) (default credentials: `admin` / `panoptes2026`).

---

## Deployment Profiles

PANOPTES uses Docker Compose profiles to let you choose the footprint that fits your needs.

| Profile | RAM Footprint | Command |
|---|---|---|
| **Core** (default) | ~700 MB | `docker compose up -d` |
| **With Logging** | ~1.1 GB | `docker compose --profile logging up -d` |
| **Full** | ~1.2 GB | `docker compose --profile full up -d` |
| **SaaS mode** | ~1.2 GB | `docker compose --profile logging --profile saas up -d` |

- **Core** starts Prometheus, Grafana, Alertmanager, Node Exporter, cAdvisor, Custom Exporter, and Webhook Receiver.
- **With Logging** adds Loki and Promtail for centralized log aggregation.
- **Full** adds snmp_exporter for SNMP network device monitoring on top of the logging stack.
- **SaaS mode** adds the nginx gateway so that remote Grafana Alloy agents can push metrics and logs into the platform.

---

## Connect a Remote Host

Install the Grafana Alloy agent on any remote Linux host to push metrics and logs back to PANOPTES:

```bash
curl -sSL https://raw.githubusercontent.com/sahmaragaev/panoptes/main/agent/install.sh | bash -s -- \
  --server https://panoptes.example.com:8080 \
  --key pnpt_myhost_xxxxxxxxxxxx \
  --tenant myhost
```

The script installs Grafana Alloy, configures it to push to the nginx gateway using the provided API key, and starts the agent as a systemd service. Generate API keys on the server with `scripts/generate-api-key.sh`.

---

## Features

- **Real-time infrastructure monitoring** -- CPU, memory, disk, network, and system load tracked at 15-second intervals via Prometheus and Node Exporter
- **Log aggregation and analysis** -- Centralized log collection with Loki and Promtail, covering system logs, auth logs, Docker container logs, and systemd journals
- **Intelligent alerting with multi-channel notifications** -- 26 alert rules with routing to Telegram and Email based on severity
- **Automated self-healing remediation** -- Webhook receiver triggers Ansible playbooks to clean disks, clear memory, restart failed services, and more
- **Windows Server / Active Directory monitoring** -- Custom exporter with LDAP health checks for domain controllers and AD replication status
- **Custom metrics collection** -- Python-based exporter for HTTP health checks, TLS certificate expiry, SSH intrusion attempts, and AD health
- **8 pre-built Grafana dashboards** -- Infrastructure Overview, Node Detail, Docker Containers, Loki Logs, Alertmanager Overview, PANOPTES Custom Metrics, Active Directory, and System Health
- **Kubernetes-ready deployment** -- Full K3s manifests with Ingress, PVCs, ConfigMaps, and TLS termination via Traefik

---

## Tech Stack

| Component | Technology | Version | Purpose |
|---|---|---|---|
| Metrics Database | Prometheus | v3.2.1 | Time-series metrics collection and storage |
| Visualization | Grafana | v11.5.2 | Dashboards, alerting UI, and data exploration |
| Log Aggregation | Loki | v3.4.2 | Horizontally-scalable log storage and querying |
| Log Shipping | Promtail | v3.4.2 | Agent that ships logs to Loki |
| Alert Routing | Alertmanager | v0.28.1 | Alert deduplication, grouping, and routing |
| Host Metrics | Node Exporter | v1.9.0 | Hardware and OS metrics for Linux hosts |
| Container Metrics | cAdvisor | v0.51.0 | Resource usage and performance metrics for containers |
| SNMP Monitoring | snmp_exporter | v0.28.0 | SNMP device monitoring |
| Remote Agent | Grafana Alloy | v1.5.1 | Remote agent for SaaS mode |
| API Gateway | nginx / OpenResty | 1.27 | API gateway with per-tenant auth |
| Custom Exporter | Python (prometheus_client) | Custom | HTTP health, cert expiry, AD health, SSH metrics |
| Webhook Receiver | Python (FastAPI) | Custom | Receives alerts and triggers Ansible remediation |
| Remediation | Ansible | Latest | Automated playbooks for self-healing actions |
| Orchestration | K3s (Kubernetes) | Latest | Lightweight Kubernetes for production deployment |
| Reverse Proxy | Traefik | Built into K3s | TLS termination and Ingress routing |
| Containerization | Docker Compose | Latest | Local and VPS deployment orchestration |

---

## Project Structure

```
panoptes/
├── configs/
│   ├── alertmanager/
│   │   └── alertmanager.yml            # Alert routing, receivers, inhibit rules
│   ├── grafana/
│   │   ├── dashboards/
│   │   │   ├── alertmanager-overview.json
│   │   │   ├── docker-containers.json
│   │   │   ├── infrastructure-overview.json
│   │   │   ├── loki-logs.json
│   │   │   ├── node-detail.json
│   │   │   └── panoptes-custom-metrics.json
│   │   └── provisioning/
│   │       ├── dashboards/dashboards.yml
│   │       └── datasources/datasources.yml
│   ├── loki/
│   │   └── loki-config.yaml            # Loki storage, schema, retention
│   ├── nginx/                           # nginx gateway configuration
│   ├── prometheus/
│   │   ├── alert_rules.yml             # 26 alert rules across 4 groups
│   │   └── prometheus.yml              # Scrape configs, global settings
│   ├── promtail/
│   │   └── promtail-config.yaml        # Log scrape targets and pipelines
│   └── snmp/                            # snmp_exporter SNMP module configs
├── docs/
│   ├── architecture.md                 # System architecture deep-dive
│   ├── setup-guide.md                  # Complete deployment guide
│   ├── alert-rules-reference.md        # Alert rules table and reference
│   ├── runbook.md                      # Operational runbook for every alert
│   └── demo-script.md                  # Step-by-step demo presentation guide
├── exporters/
│   └── custom-exporter/
│       ├── collectors/
│       │   ├── __init__.py
│       │   ├── ad_health.py            # Active Directory health checks
│       │   ├── certificate_expiry.py   # TLS certificate expiry monitoring
│       │   ├── http_health.py          # HTTP endpoint health checks
│       │   └── system_metrics.py       # SSH intrusion attempt metrics
│       ├── config.yaml                 # Exporter configuration
│       ├── Dockerfile
│       ├── exporter.py                 # Main exporter entry point
│       └── requirements.txt
├── agent/                                # Grafana Alloy remote agent installer
├── k8s/
│   ├── alertmanager/                   # Alertmanager K8s manifests
│   ├── cadvisor/                       # cAdvisor DaemonSet
│   ├── custom-exporter/                # Custom Exporter Deployment
│   ├── grafana/                        # Grafana Deployment, PVC, Ingress
│   ├── ingress/                        # Traefik Ingress rules
│   ├── nginx/                          # nginx gateway Deployment
│   ├── prometheus/                     # Prometheus Deployment, ConfigMap, PVC
│   ├── snmp-exporter/                  # snmp_exporter Deployment
│   ├── webhook-receiver/               # Webhook Receiver Deployment
│   └── namespace.yml                   # panoptes namespace definition
├── remediation/
│   ├── ansible/
│   │   ├── ansible.cfg
│   │   ├── inventory/hosts.yml
│   │   └── playbooks/
│   │       ├── clear_memory.yml        # Drop caches, restart heavy services
│   │       ├── disk_cleanup.yml        # Docker prune, log truncation, apt clean
│   │       ├── docker_cleanup.yml      # Docker-specific cleanup
│   │       ├── restart_service.yml     # Systemd service restart with retry
│   │       └── rotate_logs.yml         # Log rotation
│   ├── scripts/
│   │   ├── simulate_cpu_spike.sh       # Trigger HighCPUUsage alert
│   │   ├── simulate_disk_full.sh       # Trigger DiskSpaceCritical alert
│   │   ├── simulate_memory_pressure.sh # Trigger HighMemoryUsage alert
│   │   └── simulate_service_down.sh    # Trigger InstanceDown alert
│   └── webhook-receiver/
│       ├── config.yaml                 # Webhook receiver configuration
│       ├── Dockerfile
│       ├── receiver.py                 # FastAPI webhook handler
│       └── requirements.txt
├── scripts/
│   ├── deploy-docker.sh                # Docker Compose deployment script
│   ├── deploy-k8s.sh                   # K3s deployment script
│   ├── import-dashboards.sh            # Grafana dashboard import utility
│   └── setup-vps.sh                    # VPS provisioning (Docker, K3s, UFW)
├── tests/                              # Test suite
├── .env.example                        # Environment variable template
├── .gitignore
├── docker-compose.yml                  # Production compose file
├── docker-compose.dev.yml              # Development overrides (debug ports)
├── Makefile                            # Build and management commands
└── README.md
```

---

## Configuration Guide

PANOPTES is configured through environment variables and YAML configuration files. For a complete step-by-step guide, see **[docs/setup-guide.md](docs/setup-guide.md)**.

### Quick Configuration

1. Copy `.env.example` to `.env` and fill in your credentials:

```bash
cp .env.example .env
```

2. Key variables to configure:

| Variable | Description |
|---|---|
| `GRAFANA_ADMIN_USER` | Grafana admin username |
| `GRAFANA_ADMIN_PASSWORD` | Grafana admin password |
| `TELEGRAM_BOT_TOKEN` | Telegram bot token for alert notifications |
| `TELEGRAM_CHAT_ID` | Telegram chat/group ID for notifications |
| `SMTP_HOST` / `SMTP_PORT` | SMTP server for email alerts |
| `SMTP_USER` / `SMTP_PASSWORD` | SMTP authentication credentials |
| `DOMAIN` | Base domain for Ingress routing |

For detailed configuration of each component, notification channels, and adding new monitoring targets, refer to the [Setup Guide](docs/setup-guide.md).

---

## Dashboard Screenshots

> Screenshots are captured from the live Grafana deployment. Place your screenshots in `docs/screenshots/` and update the paths below.

| Dashboard | Screenshot |
|---|---|
| Infrastructure Overview | ![Infrastructure Overview](docs/screenshots/infrastructure-overview.png) |
| Node Detail | ![Node Detail](docs/screenshots/node-detail.png) |
| Docker Containers | ![Docker Containers](docs/screenshots/docker-containers.png) |
| Loki Log Explorer | ![Loki Logs](docs/screenshots/loki-logs.png) |
| Alertmanager Overview | ![Alertmanager](docs/screenshots/alertmanager-overview.png) |
| PANOPTES Custom Metrics | ![Custom Metrics](docs/screenshots/panoptes-custom-metrics.png) |
| Active Directory | ![Active Directory](docs/screenshots/active-directory.png) |
| System Health | ![System Health](docs/screenshots/system-health.png) |

---

## Alert Rules

PANOPTES ships with **26 pre-configured alert rules** organized into four groups:

- **Host Alerts** (15 rules) -- InstanceDown, CPU, memory, disk, swap, load, network, file descriptors, systemd, clock skew, OOM kills
- **Container Alerts** (4 rules) -- Container CPU, memory, restart loops, OOM kills
- **Monitoring Stack Alerts** (5 rules) -- Self-monitoring for Prometheus, Alertmanager, Loki, Grafana
- **Predictive Alerts** (2 rules) -- Disk fill prediction, memory leak detection

For the complete reference table with expressions, thresholds, and remediation mappings, see **[docs/alert-rules-reference.md](docs/alert-rules-reference.md)**.

For operational runbooks describing investigation and resolution steps for each alert, see **[docs/runbook.md](docs/runbook.md)**.

---

## Auto-Remediation

PANOPTES includes an automated self-healing pipeline that responds to specific alerts without human intervention.

### How It Works

```
Alert fires in Prometheus
    |
    v
Alertmanager routes alerts with a "remediation" label
to the webhook-remediation receiver
    |
    v
Webhook Receiver (FastAPI, port 5001) receives the alert payload,
extracts the remediation type and target host
    |
    v
Ansible playbook executes on the target host
(over SSH, with a 30-minute cooldown per host/action pair,
or per host/service for service restarts)
    |
    v
Remediation result is logged and stored in history
```

Remediation stays off until you configure an SSH key; see [Enabling Auto-Remediation](docs/setup-guide.md#enabling-auto-remediation). Alerts from remote tenants (with a `tenant` label) are never remediated.

### Available Remediation Actions

| Remediation Key | Ansible Playbook | Triggered By | Actions Performed |
|---|---|---|---|
| `disk_cleanup` | `disk_cleanup.yml` | DiskSpaceCritical | Docker prune, truncate large logs, vacuum journal, apt autoclean |
| `restart_service` | `restart_service.yml` | SystemdServiceFailed | Restart the failed systemd service with retry |
| `clear_memory` | `clear_memory.yml` | HostOutOfMemory | Drop page cache, restart memory-heavy services |
| `rotate_logs` | `rotate_logs.yml` | DiskFillingUp | Force log rotation |
| `docker_cleanup` | `docker_cleanup.yml` | ContainerHighMemory | Docker-specific cleanup operations |

The webhook receiver exposes the following API endpoints:

- `POST /webhook` -- Receives Alertmanager webhook payloads
- `GET /health` -- Health check
- `GET /history` -- Recent remediation execution history (last 50 entries)
- `GET /cooldowns` -- Currently active cooldown timers

---

## Contributing

We welcome contributions to PANOPTES. To contribute:

1. Fork the repository
2. Create a feature branch (`git checkout -b feature/your-feature`)
3. Make your changes and ensure all validations pass:
   ```bash
   make validate          # Validates Prometheus config, alert rules, YAML, and Compose
   make lint              # Runs ruff linter on Python code
   make test              # Runs the test suite
   ```
4. Commit your changes with a descriptive message
5. Push to your fork and open a Pull Request

### Development Setup

Use the development override for debug logging and extra ports:

```bash
docker compose -f docker-compose.yml -f docker-compose.dev.yml up -d
```

### Code Style

- Python: Follows [Ruff](https://github.com/astral-sh/ruff) defaults
- YAML: Validated with `yamllint`
- Prometheus rules: Validated with `promtool`

---

## License

This project is licensed under the **MIT License**. See [LICENSE](LICENSE) for details.

---

## Authors

Panoptes Contributors

---

<p align="center">
  <sub>PANOPTES -- Unified Monitoring & Alerting System | 2026</sub>
</p>
