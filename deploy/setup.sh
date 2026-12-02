#!/usr/bin/env bash
# One-time setup of LinkedIn Agent on a fresh Ubuntu 24.04 server (e.g. a Hostinger KVM VPS).
#
#   sudo bash setup.sh app.yourdomain.com you@email.com
#
# Safe to run again: it updates the code and settings without touching existing data or keys.
# What it does: installs Python, Nginx and Let's Encrypt; creates a "linkedin" system user; puts the app in
# /opt/linkedin-agent, its data in /var/lib/linkedin-agent and its settings in /etc/linkedin-agent.env;
# runs it as a service behind Nginx with HTTPS; turns on the firewall; sets up daily backups.
set -euo pipefail

DOMAIN="${1:-}"
EMAIL="${2:-}"
REPO="${REPO:-https://github.com/arv009/linkedin-agent.git}"
BRANCH="${BRANCH:-main}"

APP_USER=linkedin
APP_DIR=/opt/linkedin-agent
CODE_DIR=$APP_DIR/app
DATA_DIR=/var/lib/linkedin-agent
ENV_FILE=/etc/linkedin-agent.env
BACKUP_DIR=/var/backups/linkedin-agent

say() { printf '\n\033[1;34m==> %s\033[0m\n' "$*"; }
die() { printf '\n\033[1;31mError: %s\033[0m\n' "$*" >&2; exit 1; }

[ "$(id -u)" -eq 0 ] || die "Run this with sudo (or as root)."
[ -n "$DOMAIN" ] && [ -n "$EMAIL" ] || die "Usage: sudo bash setup.sh app.yourdomain.com you@email.com"
case "$DOMAIN" in http*|*/*) die "Give the domain only, like app.yourdomain.com (no https://, no slash).";; esac

say "Installing system packages"
export DEBIAN_FRONTEND=noninteractive
apt-get update -q
apt-get install -y -q python3 python3-venv python3-pip git nginx certbot python3-certbot-nginx ufw sqlite3 \
    dnsutils curl

say "Creating the app user and folders"
id -u "$APP_USER" >/dev/null 2>&1 || useradd --system --home-dir "$APP_DIR" --shell /usr/sbin/nologin "$APP_USER"
mkdir -p "$APP_DIR" "$DATA_DIR" "$BACKUP_DIR"
chown "$APP_USER:$APP_USER" "$APP_DIR" "$DATA_DIR"
chmod 750 "$DATA_DIR"
chmod 700 "$BACKUP_DIR"

say "Getting the code from $REPO ($BRANCH)"
if [ -d "$CODE_DIR/.git" ]; then
    sudo -u "$APP_USER" git -C "$CODE_DIR" fetch -q origin "$BRANCH"
    sudo -u "$APP_USER" git -C "$CODE_DIR" reset -q --hard "origin/$BRANCH"
else
    sudo -u "$APP_USER" git clone -q --branch "$BRANCH" "$REPO" "$CODE_DIR" \
        || die "Couldn't clone $REPO. If the repo is private, see 'Private repo' in deploy/DEPLOY.md."
fi

say "Installing Python packages (a few minutes the first time)"
[ -d "$APP_DIR/venv" ] || sudo -u "$APP_USER" python3 -m venv "$APP_DIR/venv"
sudo -u "$APP_USER" "$APP_DIR/venv/bin/pip" install -q --upgrade pip
sudo -u "$APP_USER" "$APP_DIR/venv/bin/pip" install -q -r "$CODE_DIR/requirements.txt"

say "Settings file $ENV_FILE"
if [ ! -f "$ENV_FILE" ]; then
    cp "$CODE_DIR/.env.example" "$ENV_FILE"
    SECRET=$(python3 -c "import secrets; print(secrets.token_urlsafe(48))")
    CODE=$(python3 -c "import secrets; print(secrets.token_urlsafe(8))")
    sed -i "s|^APP_SECRET_KEY=.*|APP_SECRET_KEY=$SECRET|; s|^SIGNUP_CODE=.*|SIGNUP_CODE=$CODE|" "$ENV_FILE"
    NEW_ENV=1
fi
sed -i "s|^APP_URL=.*|APP_URL=https://$DOMAIN|" "$ENV_FILE"
grep -q '^APP_DATA_DIR=' "$ENV_FILE" || printf '\nAPP_DATA_DIR=%s\n' "$DATA_DIR" >> "$ENV_FILE"
chown root:"$APP_USER" "$ENV_FILE"
chmod 640 "$ENV_FILE"

say "App service"
sed -e "s|@APP_USER@|$APP_USER|g; s|@APP_DIR@|$APP_DIR|g; s|@CODE_DIR@|$CODE_DIR|g; s|@DATA_DIR@|$DATA_DIR|g; s|@ENV_FILE@|$ENV_FILE|g" \
    "$CODE_DIR/deploy/linkedin-agent.service" > /etc/systemd/system/linkedin-agent.service
systemctl daemon-reload
systemctl enable -q linkedin-agent
systemctl restart linkedin-agent

say "Nginx (web server) for $DOMAIN"
sed "s|@DOMAIN@|$DOMAIN|g" "$CODE_DIR/deploy/nginx.conf" > /etc/nginx/sites-available/linkedin-agent
ln -sf /etc/nginx/sites-available/linkedin-agent /etc/nginx/sites-enabled/linkedin-agent
rm -f /etc/nginx/sites-enabled/default
nginx -t -q
systemctl reload nginx

say "Firewall: allow SSH and web traffic only"
ufw allow OpenSSH >/dev/null
ufw allow 'Nginx Full' >/dev/null
ufw --force enable >/dev/null

say "Daily backups at 02:30 (kept 14 days in $BACKUP_DIR)"
install -m 750 "$CODE_DIR/deploy/backup.sh" /usr/local/bin/linkedin-agent-backup
echo "30 2 * * * root /usr/local/bin/linkedin-agent-backup >/dev/null 2>&1" > /etc/cron.d/linkedin-agent-backup
install -m 750 "$CODE_DIR/deploy/update.sh" /usr/local/bin/linkedin-agent-update

say "HTTPS certificate (Let's Encrypt)"
SERVER_IP=$(curl -4 -s --max-time 10 https://ifconfig.me || true)
DNS_IP=$(dig +short A "$DOMAIN" | tail -n1)
if [ -n "$SERVER_IP" ] && [ "$DNS_IP" != "$SERVER_IP" ]; then
    echo "  $DOMAIN points to '${DNS_IP:-nothing}', but this server is $SERVER_IP."
    echo "  Add an A record ($DOMAIN -> $SERVER_IP) in Hostinger DNS, wait a few minutes, then run this again."
    HTTPS=skipped
else
    certbot --nginx -d "$DOMAIN" --non-interactive --agree-tos -m "$EMAIL" --redirect -q && HTTPS=ok || HTTPS=failed
fi

sleep 3
STATUS=$(systemctl is-active linkedin-agent || true)
say "Done"
echo "  App service: $STATUS   (logs: journalctl -u linkedin-agent -f)"
case "${HTTPS:-}" in
    ok)      echo "  Open: https://$DOMAIN" ;;
    skipped) echo "  HTTPS not set up yet (DNS). For now: http://$SERVER_IP" ;;
    *)       echo "  HTTPS failed (see above). The site works on http://$DOMAIN meanwhile." ;;
esac
if [ "${NEW_ENV:-}" = 1 ]; then
    echo
    echo "  Next: add your keys (Claude, Cloudinary, Canva, Google) to the settings file:"
    echo "      sudo nano $ENV_FILE      then: sudo systemctl restart linkedin-agent"
    echo "  Team sign-up code: $(grep '^SIGNUP_CODE=' "$ENV_FILE" | cut -d= -f2)"
    echo "  Back up APP_SECRET_KEY from that file somewhere safe: losing it means everyone reconnects their accounts."
fi
