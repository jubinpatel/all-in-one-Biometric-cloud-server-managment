# PyDahua Biometric — Cloud Fleet Manager & Python SDK

[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue.svg)](https://www.python.org/downloads/)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.115%2B-009688.svg)](https://fastapi.tiangolo.com/)
[![Database](https://img.shields.io/badge/Database-MSSQL%20%7C%20SQLite-CC2927.svg)](https://www.microsoft.com/en-us/sql-server)
[![Platform](https://img.shields.io/badge/Platform-Linux%20%7C%20Windows%20%7C%20Docker-lightgrey.svg)](#deployment)

**PyDahua Biometric** is an enterprise-ready, multi-device biometric attendance synchronization engine, fleet management Admin UI, and Python CGI SDK for **Dahua Access Control & Time Attendance terminals**.

Originally built as a Python wrapper for Dahua HTTP CGI APIs, it now ships with a complete **FastAPI + MSSQL Cloud Server** and a **zero-build Admin & Operations Console** capable of concurrently managing dozens of biometric devices across Linux and Windows Cloud VMs.

---

## Key Features

### 1. Live Fleet Dashboard & Telemetry
* **Real-Time Heartbeat Monitoring:** Concurrent background health checks (`30s` configurable interval) track device online/offline status, round-trip CGI latency (`ms`), and last seen timestamps.
* **Clock Drift Detection & One-Click Sync:** Automatically calculates time drift between biometric hardware and the server clock, flagging drifted terminals with instant single or bulk clock synchronization.
* **Last Punch Sync Tracking:** View exact timestamps and record counts of the latest attendance log pull per terminal, plus manual **Ping** and **Sync Now** triggers.

### 2. Complete Hardware Operations UI
Perform every supported Dahua terminal operation directly from the browser without touching CGI URLs:
* **Device Onboarding & Auto-Discovery:** Test connection and automatically fetch Serial Number, Device Type, and Hardware Version before saving.
* **Biometric / Card Enrollment:** Enroll employees (Card No, User ID, Name, PIN) onto a single device or broadcast across multiple branch devices simultaneously.
* **Terminal Users & Access Cards:** Inspect, add, or delete local terminal operator accounts and enrolled access cards.
* **Remote Configuration Editor:** Read and update General, Basic, Record, and Language device configurations.
* **Hardware Buffer Inspector & Power Controls:** Query raw attendance logs directly from device memory and execute protected remote **Reboot** or **Shutdown** commands.

### 3. Enterprise MSSQL Persistence & Deduplication
* **SQL Server Native (`mssql+pyodbc`):** Built on SQLAlchemy 2.0 with Microsoft ODBC Driver 18 for SQL Server (includes automatic SQLite fallback for quick local testing).
* **Zero-Duplicate Incremental Sync:** Uses high-water mark cursors with a 5-minute safety overlap window and database-level unique composite indexes `(device_id, card_no, punch_time, attendance_state)` so overlapping pulls or manual re-syncs never create duplicate attendance records.
* **Encrypted Device Credentials:** Terminal Digest Auth passwords are encrypted at rest using Fernet symmetric encryption.
* **Role-Based Access Control (RBAC) & Audit Trail:** JWT-secured Admin UI (`superadmin`, `operator`, `viewer`) logging all manual operations and sync errors.

### 4. Cross-Platform Cloud VM Ready
* **Identical Runtime on Linux & Windows:** Powered by an in-process `APScheduler` + bounded `ThreadPoolExecutor` (`30` concurrent workers) + per-device thread locks—no Redis or Celery required.
* **Hybrid Pull + Webhook Push:** Supports standard outbound HTTP Digest CGI polling (via VPN/LAN/Static IP) as well as an inbound `/api/webhooks/dahua-push` receiver for remote devices behind 4G/CGNAT routers.

---

## System Architecture

```text
+-----------------------------------------------------------------------+
|                     Admin Panel & Operations SPA                      |
|   Fleet Dashboard | Hardware Ops | MSSQL Logs | Multi-Enroll | Audit  |
+-----------------------------------+-----------------------------------+
                                    | REST API (JWT Auth)
+-----------------------------------v-----------------------------------+
|                        FastAPI Backend Server                         |
|  +-----------------------------+   +-------------------------------+  |
|  |   APScheduler + ThreadPool  |   |   REST Routers & Push Hook    |  |
|  | - 30s Heartbeat & Drift     |   | - /api/devices & /operations  |  |
|  | - Incremental Punch Sync    |   | - /api/punches (CSV Export)   |  |
|  +--------------+--------------+   +---------------+---------------+  |
|                 | Per-Device Thread Lock & Session |                  |
|  +--------------v----------------------------------v---------------+  |
|  |        DahuaAdapter + pydahua SDK (HTTP Digest Pooling)         |  |
|  +--------------+----------------------------------+---------------+  |
+-----------------|----------------------------------|------------------+
                  | CGI over HTTP/HTTPS              | SQLAlchemy 2.0 (pyodbc)
     +------------v------------+        +------------v------------+
     |  Dahua Biometric Fleet  |        |  Microsoft SQL Server   |
     | (Device 1 ... Device N) |        | (Punches, Fleet, Audit) |
     +-------------------------+        +-------------------------+
```

---

## Repository Structure

```text
pydahua-biometric/
├── pydahua/                         # Core Python SDK for Dahua HTTP CGI APIs
├── server/
│   ├── main.py                      # FastAPI entry point, lifespan scheduler & UI mount
│   ├── config.py                    # Environment settings (MSSQL, JWT, Fernet, intervals)
│   ├── db.py                        # SQLAlchemy 2.0 Engine (MSSQL pyodbc / SQLite fallback)
│   ├── models.py                    # ORM models (Devices, Punches, Employees, Users, Audit)
│   ├── schemas.py                   # Pydantic v2 request/response schemas
│   ├── security.py                  # Bcrypt hashing, JWT tokens & Fernet credential encryption
│   ├── sdk/
│   │   └── dahua_adapter.py         # Session-pooled, timeout-safe wrapper around pydahua
│   ├── services/
│   │   ├── device_manager.py        # Per-device locks & cached HTTP Digest sessions
│   │   └── workers.py               # Concurrent heartbeat & incremental punch sync workers
│   ├── routers/
│   │   ├── auth.py                  # Login, current user & Admin RBAC management
│   │   ├── devices.py               # Fleet CRUD, dashboard stats, manual ping & sync
│   │   ├── operations.py            # Direct hardware proxy endpoints (config, time, users, reboot)
│   │   └── punches.py               # Paginated attendance search, CSV export & webhook push
│   └── static/
│       ├── index.html               # Zero-build Admin Panel & Operations UI
│       └── app.js                   # Frontend state, API client & live dashboard polling
├── sql/
│   └── mssql_schema.sql             # Production T-SQL schema & deduplicating indexes
├── deploy/
│   ├── linux/                       # Ubuntu/Debian systemd service & ODBC 18 installer
│   └── windows/                     # Windows Server PowerShell + NSSM service installer
├── Dockerfile                       # Production Linux container with msodbcsql18
├── docker-compose.yml               # App + SQL Server 2022 stack
├── requirements-server.txt          # Server & MSSQL Python dependencies
└── .env.example                     # Configuration template
```

---

## Quick Start

### 1. Clone & Install Dependencies
```bash
git clone https://github.com/jubinpatel/pydahua-biometric.git
cd pydahua-biometric

python -m venv .venv
# Linux / macOS:
source .venv/bin/activate
# Windows PowerShell:
# .\.venv\Scripts\Activate.ps1

pip install -r requirements-server.txt
```

### 2. Configure Environment (`.env`)
Copy `.env.example` to `.env` and set your database and security keys:
```bash
cp .env.example .env
```

Key settings in `.env`:
```ini
# Set to "mssql" for production SQL Server, or "sqlite" for instant local testing
DB_ENGINE=mssql

# Microsoft SQL Server Connection
DB_HOST=127.0.0.1
DB_PORT=1433
DB_NAME=PyDahuaBiometric
DB_USER=sa
DB_PASSWORD=YourStrong!Password123
DB_ODBC_DRIVER=ODBC Driver 18 for SQL Server

# Security (Generate fresh keys in production!)
JWT_SECRET_KEY=change-this-to-a-long-random-secret
FERNET_KEY=generate-with-cryptography-fernet-generate-key

# Default Bootstrap Superadmin
DEFAULT_ADMIN_USER=admin
DEFAULT_ADMIN_PASS=Admin@12345

# Background Worker Concurrency & Polling Intervals
WORKER_THREADS=30
HEARTBEAT_INTERVAL_SEC=30
PUNCH_SYNC_INTERVAL_SEC=120
```

> **Tip:** Generate a valid `FERNET_KEY` with:
> `python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"`

### 3. Initialize MSSQL Schema & Run
Tables are auto-created on startup, or you can run `sql/mssql_schema.sql` directly in SSMS / `sqlcmd` to apply MSSQL-specific `IGNORE_DUP_KEY` optimizations.

```bash
uvicorn server.main:app --host 0.0.0.0 --port 8000 --workers 1
```
> **Important:** Keep `--workers 1` when running the background scheduler inside the web process so multiple Uvicorn workers do not duplicate device polling loops.

Open **`http://localhost:8000`** in your browser and sign in with `admin` / `Admin@12345`.

---

## Cloud VM Deployment

### Option A: Docker Compose (Linux Cloud VM + SQL Server 2022)
```bash
docker compose up -d --build
```
Spins up both the **PyDahua Cloud Server** (preloaded with Microsoft `msodbcsql18`) on port `8000` and a persistent **SQL Server 2022** container on port `1433`.

### Option B: Native Linux VM (`systemd`)
Installs `msodbcsql18`, creates a Python virtual environment under `/opt/pydahua-biometric`, and registers an auto-restarting `systemd` service:
```bash
sudo bash deploy/linux/install_linux_vm.sh
sudo systemctl status pydahua-biometric
```

### Option C: Windows Cloud VM (Windows Service via NSSM)
Prerequisite: Install **Python 3.12 (x64)** and **Microsoft ODBC Driver 18 for SQL Server (`msodbcsql.msi`)**, then run in an Administrator PowerShell:
```powershell
Set-ExecutionPolicy Bypass -Scope Process -Force
.\deploy\windows\install_windows_vm.ps1
```

### Cloud Networking Note for Remote Biometric Devices
Because Dahua CGI polling initiates HTTP connections from the Cloud VM to each biometric terminal:
1. **Recommended:** Connect branch networks to your Cloud VM using **WireGuard, Tailscale Subnet Routers, or Site-to-Site IPSec VPN** so terminals remain on private LAN IPs (`192.168.x.x` / `10.x.x.x`).
2. **Public Static IP / Port Forwarding:** Restrict inbound access on your branch firewall strictly to your Cloud VM's static public IP.
3. **4G / CGNAT Sites:** Point the terminal's HTTP Event Push / Auto-Register webhook to `POST https://<your-cloud-vm>/api/webhooks/dahua-push`.

---

## REST API Overview

Interactive Swagger / OpenAPI documentation is available at **`http://localhost:8000/docs`**.

| Endpoint Group | Base Path | Description |
| :--- | :--- | :--- |
| **Authentication & RBAC** | `/api/auth/*` | JWT login, current profile, create/manage admin & operator accounts |
| **Fleet & Dashboard** | `/api/devices/*` | Fleet KPI summary, device CRUD, connection test, instant ping & sync |
| **Hardware Operations** | `/api/operations/{device_id}/*` | System info, clock sync, config get/set, terminal users, card enrollment, raw logs, reboot/shutdown |
| **Attendance Punches** | `/api/punches/*` | Paginated MSSQL attendance search, CSV export, multi-device employee enrollment & push webhook |

---

## Using the Standalone Python SDK (`pydahua`)

You can still use the core Python package directly in custom scripts without running the web platform:

```python
from server.sdk.dahua_adapter import DahuaClient

client = DahuaClient(
    host="192.168.1.108",
    port=80,
    username="admin",
    password="your_device_password",
    protocol="http",
)

# Fetch hardware metadata & clock
print(client.get_device_overview())

# Pull incremental attendance punches
punches = client.fetch_punches(start_time="2026-01-01 00:00:00")
for p in punches:
    print(p["punch_time"], p["card_no"], p["card_name"], p["attendance_state"])
```

---

## Security Checklist for Production

- [ ] Change `DEFAULT_ADMIN_PASS` immediately after first login.
- [ ] Set unique, high-entropy `JWT_SECRET_KEY` and `FERNET_KEY` values in `.env` (back up `FERNET_KEY` safely—it decrypts stored device passwords).
- [ ] Terminate HTTPS in front of port `8000` using **Nginx**, **Caddy**, or **IIS Reverse Proxy**.
- [ ] Never expose biometric device HTTP ports (`80`/`443`/`37777`) openly to `0.0.0.0/0` without a VPN or Cloud VM IP allowlist.

---

## License

Released under the [MIT License](LICENSE). Contributions, issues, and feature requests are welcome!
