#!/usr/bin/env bash
# Put the latest code from GitHub live: back up, pull, install packages, restart.
# Installed as /usr/local/bin/linkedin-agent-update, so on the server just run:  sudo linkedin-agent-update
set -euo pipefail

APP_DIR=/opt/linkedin-agent
CODE_DIR=$APP_DIR/app
BRANCH="${BRANCH:-main}"

[ "$(id -u)" -eq 0 ] || { echo "Run with sudo." >&2; exit 1; }

/usr/local/bin/linkedin-agent-backup
sudo -u linkedin git -C "$CODE_DIR" fetch -q origin "$BRANCH"
OLD=$(sudo -u linkedin git -C "$CODE_DIR" rev-parse --short HEAD)
sudo -u linkedin git -C "$CODE_DIR" reset -q --hard "origin/$BRANCH"
NEW=$(sudo -u linkedin git -C "$CODE_DIR" rev-parse --short HEAD)
sudo -u linkedin "$APP_DIR/venv/bin/pip" install -q -r "$CODE_DIR/requirements.txt"
systemctl restart linkedin-agent
sleep 3
echo "Updated $OLD -> $NEW. Service: $(systemctl is-active linkedin-agent)"
