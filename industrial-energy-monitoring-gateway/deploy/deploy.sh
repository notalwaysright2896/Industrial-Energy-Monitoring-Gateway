#!/usr/bin/env bash
# Variables in the ssh commands are expanded locally on purpose:
# shellcheck disable=SC2029
#
# Deploy the exporter to a bridge over ssh/scp and (re)start it as a service.
#
#   ./deploy/deploy.sh pi@192.168.1.20
#
# What it does:
#   1. copies the code and requirements with scp
#   2. copies config.json ONLY if the bridge has none yet: the config is
#      site-specific (sensor IP, device_id...) and must survive deploys
#   3. creates the venv if missing and installs the pinned requirements
#   4. installs the systemd service and restarts it (graceful SIGTERM)
#
# Requirements on the bridge: python3 (3.7+) with the venv module
# (Raspberry Pi OS: `sudo apt install python3-venv`), sudo rights for
# systemctl, and internet access for pip (see README for offline installs).

set -euo pipefail

if [ $# -ne 1 ]; then
    echo "Usage: $0 user@bridge-host" >&2
    exit 1
fi

TARGET="$1"
REMOTE_DIR="/home/pi/industrial-energy-gateway"
SERVICE="industrial-energy-gateway"
cd "$(dirname "$0")/.."   # run from the repository root

echo ">> Copying code to $TARGET:$REMOTE_DIR"
ssh "$TARGET" "mkdir -p $REMOTE_DIR"
# Remove the old package first so deleted files do not linger.
ssh "$TARGET" "rm -rf $REMOTE_DIR/ecoadapt_exporter"
scp -q -r ecoadapt_exporter requirements.txt "deploy/$SERVICE.service" "$TARGET:$REMOTE_DIR/"

echo ">> Copying config.json only if the bridge has none"
if ssh "$TARGET" "test -f $REMOTE_DIR/config.json"; then
    echo "   existing config kept"
else
    scp -q config.json "$TARGET:$REMOTE_DIR/config.json"
    echo "   default config installed: EDIT IT for this site (sensor IP, device_id, server URL)"
fi

echo ">> Installing dependencies"
ssh "$TARGET" "cd $REMOTE_DIR \
    && (test -d venv || python3 -m venv venv) \
    && venv/bin/pip install --quiet -r requirements.txt \
    && find ecoadapt_exporter -name '__pycache__' -prune -exec rm -rf {} +"

echo ">> Installing and restarting the service"
ssh "$TARGET" "sudo cp $REMOTE_DIR/$SERVICE.service /etc/systemd/system/ \
    && sudo systemctl daemon-reload \
    && sudo systemctl enable --quiet $SERVICE \
    && sudo systemctl restart $SERVICE"

sleep 3
ssh "$TARGET" "systemctl is-active $SERVICE && journalctl -u $SERVICE -n 10 --no-pager"
echo ">> Done. Follow the logs with: ssh $TARGET journalctl -u $SERVICE -f"
