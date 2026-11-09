#!/usr/bin/env bash
# Installs the systemd unit `servicedesk-pbx` — the AMI listener that brings the PBX calls into the portal (backend/app/services/pbx/ami_service.py).
# Run ONCE as root on the server (the owner or the production agent); the portal never installs it itself.
#   sudo APP_DIR=/opt/servicedesk/app APP_USER=servicedesk bash scripts/install_pbx_service.sh
# What it does: writes /etc/systemd/system/servicedesk-pbx.service (runs as the app user, reads backend/.env, restarts on failure), enables and starts it.
# What it does NOT do: touch sudoers or update.sh (see the note at the end), open any port, create any PBX access.
set -euo pipefail

APP_DIR="${APP_DIR:-/opt/servicedesk/app}"
APP_USER="${APP_USER:-servicedesk}"
UNIT=/etc/systemd/system/servicedesk-pbx.service

[ "$(id -u)" -eq 0 ] || { echo "Run as root (sudo)." >&2; exit 1; }
[ -x "$APP_DIR/backend/venv/bin/python" ] || { echo "No $APP_DIR/backend/venv/bin/python — set APP_DIR." >&2; exit 1; }
id "$APP_USER" >/dev/null 2>&1 || { echo "No user $APP_USER — set APP_USER." >&2; exit 1; }
[ ! -e "$UNIT" ] || grep -q "servicedesk-portal-ami-listener" "$UNIT" || { echo "$UNIT exists and is not ours — not overwriting." >&2; exit 1; }

cat > "$UNIT" <<UNIT_EOF
# servicedesk-portal-ami-listener (written by scripts/install_pbx_service.sh)
[Unit]
Description=Service Desk PBX listener (AMI, read-only)
After=network.target postgresql.service redis.service

[Service]
User=$APP_USER
Group=$APP_USER
WorkingDirectory=$APP_DIR/backend
Environment="PATH=$APP_DIR/backend/venv/bin:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin"
EnvironmentFile=$APP_DIR/backend/.env
ExecStart=$APP_DIR/backend/venv/bin/python -m app.services.pbx.ami_service
Restart=always
RestartSec=5
NoNewPrivileges=yes
PrivateTmp=yes

[Install]
WantedBy=multi-user.target
UNIT_EOF
chmod 644 "$UNIT"
systemctl daemon-reload
systemctl enable --now servicedesk-pbx
sleep 2
systemctl is-active servicedesk-pbx
echo
echo "Done. The unit idles until the listener is switched on in the portal (Administration → Modules → Telephony → «שיחות מהמרכזייה»)."
echo "Next: add 'servicedesk-pbx' to the services update.sh restarts after a deploy, and to the restart rule of /etc/sudoers.d/servicedesk-deploy"
echo "(by hand — this script never edits sudoers). Logs: journalctl -u servicedesk-pbx -n 100 --no-pager"
