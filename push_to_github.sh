#!/usr/bin/env bash
# ==============================================================================
# Overlay PyDahua Cloud Admin & MSSQL package onto jubinpatel/pydahua-biometric
# ==============================================================================
set -euo pipefail

REPO_URL="${1:-https://github.com/jubinpatel/pydahua-biometric.git}"
BRANCH_NAME="${2:-feature/cloud-admin-mssql}"
SRC_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
WORK_DIR="$(mktemp -d)/pydahua-biometric"

echo ">>> Cloning $REPO_URL ..."
git clone "$REPO_URL" "$WORK_DIR"
cd "$WORK_DIR"

git checkout -b "$BRANCH_NAME"

echo ">>> Copying Cloud Server, UI, MSSQL schema, and Deployment files..."
cp -R "$SRC_DIR/server" ./
cp -R "$SRC_DIR/sql" ./
cp -R "$SRC_DIR/deploy" ./
cp -R "$SRC_DIR/.github" ./
cp "$SRC_DIR/.env.example" ./
cp "$SRC_DIR/requirements-server.txt" ./
cp "$SRC_DIR/Dockerfile" ./
cp "$SRC_DIR/docker-compose.yml" ./
cp "$SRC_DIR/CLOUD_DEPLOYMENT.md" ./

git add .
git commit -m "feat: add multi-device Admin UI, all Dahua operations UI, heartbeat/sync engine & MSSQL support"
git push -u origin "$BRANCH_NAME"

echo ">>> Successfully pushed branch '$BRANCH_NAME' to GitHub!"
