# PyDahua Biometric Cloud Fleet Manager & MSSQL Sync

Non-destructive full-stack upgrade for `pydahua-biometric` adding:
1. **Admin Panel UI** (JWT Auth + `superadmin` / `operator` / `viewer` RBAC)
2. **All Dahua Operations UI** (System Info, Clock Sync, Config Manager, Local Terminal Users, Multi-Device Card Enrollment, Live Hardware Logs, Remote Reboot/Shutdown)
3. **Connected Fleet Dashboard** (Real-time Online/Offline badge, Heartbeat timestamp & latency in ms, Clock Drift warning, Last Punch Sync timestamp & inserted record count)
4. **Cross-Platform Cloud VM Support** (Linux Docker / `systemd` & Windows Server NSSM Service connecting to 30+ devices concurrently via persistent HTTP Digest connection pools)
5. **Microsoft SQL Server (MSSQL) Storage** (SQLAlchemy 2.0 + `pyodbc` + `ODBC Driver 18 for SQL Server` with deduplicated `attendance_punches` storage)

## Quick Start (Local Test)
```bash
pip install -r requirements-server.txt
cp .env.example .env
# For instant local UI testing before MSSQL is connected, set DB_ENGINE=sqlite in .env
uvicorn server.main:app --host 0.0.0.0 --port 8000 --workers 1
```
Open `http://localhost:8000` and sign in with `admin` / `Admin@12345`.

## Production Deployment (Linux Docker + MSSQL)
```bash
cp .env.example .env
# Update MSSQL_PASSWORD, FERNET_KEY, and JWT_SECRET_KEY in .env
docker compose up -d --build
```

## Production Deployment (Windows Cloud VM)
1. Install **Python 3.12 (x64)** and **Microsoft ODBC Driver 18 for SQL Server (`msodbcsql.msi`)**.
2. Run `sql/mssql_schema.sql` on your SQL Server instance (or let SQLAlchemy auto-create tables on boot).
3. Open Administrator PowerShell and run:
   ```powershell
   .\deploy\windows\install_windows_vm.ps1
   ```
