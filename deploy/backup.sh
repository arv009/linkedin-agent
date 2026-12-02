#!/usr/bin/env bash
# Daily backup of LinkedIn Agent's data: the database (accounts, drafts, connections) and everyone's
# uploads, models and graphics. Keeps 14 days. Installed as /usr/local/bin/linkedin-agent-backup.
#
# Restore: sudo systemctl stop linkedin-agent
#          sudo tar -xzf /var/backups/linkedin-agent/<file>.tar.gz -C /var/lib/linkedin-agent
#          sudo chown -R linkedin:linkedin /var/lib/linkedin-agent && sudo systemctl start linkedin-agent
set -euo pipefail

DATA_DIR=/var/lib/linkedin-agent
BACKUP_DIR=/var/backups/linkedin-agent
KEEP_DAYS=14
STAMP=$(date +%Y%m%d-%H%M)
WORK=$(mktemp -d)
trap 'rm -rf "$WORK"' EXIT

mkdir -p "$BACKUP_DIR"
# A consistent copy of the database even while the app is writing to it.
[ -f "$DATA_DIR/app.db" ] && sqlite3 "$DATA_DIR/app.db" ".backup '$WORK/app.db'"
[ -f "$DATA_DIR/.secret_key" ] && cp "$DATA_DIR/.secret_key" "$WORK/"
[ -d "$DATA_DIR/users" ] && cp -a "$DATA_DIR/users" "$WORK/"

tar -czf "$BACKUP_DIR/linkedin-agent-$STAMP.tar.gz" -C "$WORK" .
chmod 600 "$BACKUP_DIR/linkedin-agent-$STAMP.tar.gz"
find "$BACKUP_DIR" -name 'linkedin-agent-*.tar.gz' -mtime +"$KEEP_DAYS" -delete
echo "Backup saved: $BACKUP_DIR/linkedin-agent-$STAMP.tar.gz"
