#!/usr/bin/env bash
set -euo pipefail

APP_DIR="/opt/pydahua-biometric"
echo ">>> Installing PyDahua Biometric Cloud Service on Linux VM..."

sudo mkdir -p "$APP_DIR"
sudo cp -r . "$APP_DIR"
cd "$APP_DIR"

python3 -m venv .venv
source .venv/bin/activate
pip install --upgrade pip
pip install -r requirements-server.txt
if [ -f "setup.py" ] || [ -f "pyproject.toml" ]; then
  pip install -e .
fi

if [ ! -f ".env" ]; then
  cp .env.example .env
  echo ">>> Created .env from .env.example — update MSSQL credentials and FERNET_KEY!"
fi

sudo cp deploy/linux/pydahua-biometric.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now pydahua-biometric.service
echo ">>> Service running on port 8000! Check status: sudo systemctl status pydahua-biometric"
