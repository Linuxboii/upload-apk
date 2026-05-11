#!/usr/bin/env bash
# deploy.sh — Run on a fresh Ubuntu/Debian VPS as root (or with sudo)
set -euo pipefail

# ── Config ──────────────────────────────────────────────────────────────────
echo ""
echo "=== APK Update Server — VPS Deploy ==="
echo ""
read -rp "Domain (e.g. updates.example.com): " DOMAIN
read -rp "API key (strong random string):     " API_KEY
read -rp "Deploy path [/root/upload_backend]:  " DEPLOY_PATH
DEPLOY_PATH="${DEPLOY_PATH:-/root/upload_backend}"

# ── System packages ──────────────────────────────────────────────────────────
echo ""
echo ">> Installing system packages…"
apt-get update -q
apt-get install -y python3 python3-pip python3-venv nginx certbot python3-certbot-nginx

# ── App files ────────────────────────────────────────────────────────────────
echo ">> Copying files to $DEPLOY_PATH…"
mkdir -p "$DEPLOY_PATH"
cp -r backend frontend nginx .env.example "$DEPLOY_PATH/"
cd "$DEPLOY_PATH/backend"

# Python venv + deps
echo ">> Setting up Python environment…"
python3 -m venv venv
# shellcheck disable=SC1091
source venv/bin/activate
pip install --quiet -r requirements.txt

# .env
if [[ ! -f .env ]]; then
  cat > .env <<EOF
API_KEY=${API_KEY}
UPLOAD_DIR=uploads
EOF
fi
mkdir -p uploads

# ── systemd service ──────────────────────────────────────────────────────────
echo ">> Creating systemd service…"
cat > /etc/systemd/system/apk-updater.service <<EOF
[Unit]
Description=APK Update Server
After=network.target

[Service]
Type=simple
User=root
WorkingDirectory=${DEPLOY_PATH}/backend
ExecStart=${DEPLOY_PATH}/backend/venv/bin/uvicorn main:app --host 127.0.0.1 --port 8008
Restart=always
RestartSec=3
Environment=PYTHONUNBUFFERED=1

[Install]
WantedBy=multi-user.target
EOF

systemctl daemon-reload
systemctl enable apk-updater
systemctl restart apk-updater

# ── nginx ────────────────────────────────────────────────────────────────────
echo ">> Configuring nginx…"
sed \
  -e "s/YOUR_DOMAIN/${DOMAIN}/g" \
  -e "s|FRONTEND_PATH|${DEPLOY_PATH}/frontend|g" \
  "${DEPLOY_PATH}/nginx/apk-updater.conf" \
  > /etc/nginx/sites-available/apk-updater

ln -sf /etc/nginx/sites-available/apk-updater /etc/nginx/sites-enabled/apk-updater
rm -f /etc/nginx/sites-enabled/default
nginx -t
systemctl reload nginx

# ── HTTPS via Let's Encrypt ──────────────────────────────────────────────────
echo ">> Obtaining SSL certificate…"
certbot --nginx -d "${DOMAIN}" \
  --non-interactive --agree-tos \
  -m "admin@${DOMAIN}" || echo "WARNING: certbot failed — configure SSL manually."

# ── Done ─────────────────────────────────────────────────────────────────────
echo ""
echo "✓ Deploy complete!"
echo "  URL:     https://${DOMAIN}"
echo "  API key: ${API_KEY}"
echo "  Logs:    journalctl -u apk-updater -f"
echo ""
