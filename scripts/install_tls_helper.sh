#!/usr/bin/env bash
# Installs the privileged helper of the portal's SSL management (docs/PROJECT_STATE.md §5.14).
#
#   sudo bash scripts/install_tls_helper.sh            # install / update the helper (idempotent)
#   sudo bash scripts/install_tls_helper.sh --diff     # also show what the portal would write to nginx
#
# What it does:
#   - /usr/local/sbin/servicedesk-nginx (root, 0755) from scripts/tls/servicedesk-nginx
#   - /etc/servicedesk/nginx.json with this checkout's paths, plus access_log / error_log / proxy_pass taken from the
#     current nginx site (kept if the file already exists; --reconfigure rewrites it)
#   - /etc/sudoers.d/servicedesk-tls: the app user may run only that helper as root, without a password
#   - queue mode for units with NoNewPrivileges=yes (sudo is blocked there): /var/lib/servicedesk-tls/{in,out} and
#     servicedesk-nginx.path/.service; for units with ProtectSystem a drop-in allows writing the TLS store and the queue
#   - backend/data/tls/{webroot,store,letsencrypt} owned by the app user
# It does NOT touch the current nginx site: the portal takes it over on the first "Apply" in ניהול → SSL
# (a backup of the old file is kept in /etc/servicedesk/backup/).
set -euo pipefail

[ "$(id -u)" -eq 0 ] || { echo "run with sudo" >&2; exit 1; }
REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
APP_USER="${APP_USER:-$(stat -c %U "$REPO/backend")}"
SITE_FILE="${SITE_FILE:-/etc/nginx/sites-available/servicedesk}"
DIFF=0; RECONF=0
for a in "$@"; do
  case "$a" in
    --diff) DIFF=1 ;;
    --reconfigure) RECONF=1 ;;
    *) echo "unknown option $a" >&2; exit 1 ;;
  esac
done

command -v nginx >/dev/null || { echo "nginx is not installed" >&2; exit 1; }
command -v openssl >/dev/null || { echo "openssl is not installed" >&2; exit 1; }

install -m 0755 -o root -g root "$REPO/scripts/tls/servicedesk-nginx" /usr/local/sbin/servicedesk-nginx
install -d -m 0700 -o root -g root /etc/servicedesk /etc/servicedesk/backup

TLS_DATA="$REPO/backend/data/tls"
install -d -m 0755 -o "$APP_USER" -g "$APP_USER" "$TLS_DATA" "$TLS_DATA/webroot" "$TLS_DATA/webroot/.well-known" \
  "$TLS_DATA/webroot/.well-known/acme-challenge"
install -d -m 0700 -o "$APP_USER" -g "$APP_USER" "$TLS_DATA/store" "$TLS_DATA/letsencrypt"
# nginx (www-data) must reach the ACME webroot: make sure the parents are traversable
for d in "$REPO" "$REPO/backend" "$REPO/backend/data"; do chmod o+x "$d"; done
# …but nothing else under data/ is for other local users: exports, feedback, attachments, backups (audit 2026-11-06, M8)
for d in exports feedback backups uploads/attachments uploads/kms_attachments; do if [ -d "$REPO/backend/data/$d" ]; then chmod -R o-rwx "$REPO/backend/data/$d"; fi; done
for f in "$REPO/backend/.env" "$REPO/backend/.env.bak"; do if [ -f "$f" ]; then chmod 0600 "$f"; fi; done

if [ ! -f /etc/servicedesk/nginx.json ] || [ "$RECONF" -eq 1 ]; then
  # keep the site's own log files and API address from the current (hand-made) nginx site
  ACCESS_LOG=""; ERROR_LOG=""; API_UPSTREAM="http://127.0.0.1:8000"
  if [ -f "$SITE_FILE" ]; then
    ACCESS_LOG="$(grep -m1 -oP '^\s*access_log\s+\K/[^ ;]+' "$SITE_FILE" || true)"
    ERROR_LOG="$(grep -m1 -oP '^\s*error_log\s+\K/[^ ;]+' "$SITE_FILE" || true)"
    UP="$(grep -m1 -oP '^\s*proxy_pass\s+\Khttps?://[^ ;/]+' "$SITE_FILE" || true)"
    [ -n "$UP" ] && API_UPSTREAM="$UP"
  fi
  cat > /etc/servicedesk/nginx.json <<EOF
{
  "site_file": "$SITE_FILE",
  "frontend_dist": "$REPO/frontend/dist",
  "drawio_dir": "$REPO/vendor/drawio",
  "uploads_dir": "$REPO/backend/data/uploads",
  "api_upstream": "$API_UPSTREAM",
  "access_log": "$ACCESS_LOG",
  "error_log": "$ERROR_LOG",
  "acme_webroot": "$TLS_DATA/webroot",
  "store_dir": "$TLS_DATA/store",
  "client_max_body_size": "600m",
  "ipv6": false
}
EOF
  chmod 0600 /etc/servicedesk/nginx.json
  echo "wrote /etc/servicedesk/nginx.json"
fi

SUDOERS=/etc/sudoers.d/servicedesk-tls
TMP="$(mktemp)"
echo "$APP_USER ALL=(root) NOPASSWD: /usr/local/sbin/servicedesk-nginx" > "$TMP"
if visudo -cf "$TMP" >/dev/null; then
  install -m 0440 -o root -g root "$TMP" "$SUDOERS"
else
  rm -f "$TMP"; echo "sudoers check failed" >&2; exit 1
fi
rm -f "$TMP"

# Queue mode: works when the app cannot use sudo (systemd NoNewPrivileges=yes). The app drops a request into
# /var/lib/servicedesk-tls/in, servicedesk-nginx.path starts the helper as root, the answer appears in .../out.
APP_GROUP="$(id -gn "$APP_USER")"
SPOOL=/var/lib/servicedesk-tls
install -d -m 0750 -o root -g "$APP_GROUP" "$SPOOL"
install -d -m 0770 -o root -g "$APP_GROUP" "$SPOOL/in"
install -d -m 0770 -o root -g "$APP_GROUP" "$SPOOL/out"   # the app deletes answers it has read
cat > /etc/systemd/system/servicedesk-nginx.service <<UNIT
[Unit]
Description=Portal SSL helper (processes requests from $SPOOL/in)
# the queue is started per request: no start rate limit (it once stopped the queue with start-limit-hit)
StartLimitIntervalSec=0

[Service]
Type=oneshot
ExecStart=/usr/local/sbin/servicedesk-nginx spool
UNIT
cat > /etc/systemd/system/servicedesk-nginx.path <<UNIT
[Unit]
Description=Portal SSL helper queue

[Path]
DirectoryNotEmpty=$SPOOL/in
Unit=servicedesk-nginx.service
TriggerLimitIntervalSec=10s
TriggerLimitBurst=500

[Install]
WantedBy=paths.target
UNIT

# A hardened app unit (ProtectSystem=strict/full) cannot write the certificate store or the queue: allow exactly those
RESTART=""
for unit in servicedesk-api servicedesk-worker; do
  systemctl cat "$unit" >/dev/null 2>&1 || continue
  PS="$(systemctl show -p ProtectSystem --value "$unit" 2>/dev/null || echo no)"
  if [ -n "$PS" ] && [ "$PS" != "no" ]; then
    install -d -m 0755 "/etc/systemd/system/$unit.service.d"
    printf '[Service]\nReadWritePaths=%s %s\n' "$TLS_DATA" "$SPOOL/in" > "/etc/systemd/system/$unit.service.d/servicedesk-tls.conf"
    RESTART="$RESTART $unit"
    echo "$unit: ProtectSystem=$PS -> ReadWritePaths $TLS_DATA $SPOOL/in"
  fi
done
systemctl daemon-reload
systemctl reset-failed servicedesk-nginx.service servicedesk-nginx.path >/dev/null 2>&1 || true
systemctl enable servicedesk-nginx.path >/dev/null 2>&1
systemctl restart servicedesk-nginx.path >/dev/null 2>&1
echo "queue: $(systemctl is-active servicedesk-nginx.path) ($SPOOL)"
if [ -n "$RESTART" ]; then
  systemctl restart $RESTART
  echo "restarted:$RESTART"
fi

if [ ! -e "/etc/nginx/sites-enabled/$(basename "$SITE_FILE")" ] && [ -f "$SITE_FILE" ]; then
  echo "note: $SITE_FILE is not enabled in /etc/nginx/sites-enabled" >&2
fi

echo "helper: $(/usr/local/sbin/servicedesk-nginx status)"
if [ "$DIFF" -eq 1 ] && [ -f "$SITE_FILE" ]; then
  NAMES="$(grep -m1 -oP '^\s*server_name\s+\K[^;]+' "$SITE_FILE" | tr ' ' '\n' | grep -v '^$' | sed 's/.*/"&"/' | paste -sd, -)"
  RENDER_TMP="$(mktemp)"; trap 'rm -f "$RENDER_TMP"' EXIT      # not a predictable /tmp name (audit 2026-11-06, I6)
  echo "{\"https\": false, \"server_names\": [${NAMES:-\"localhost\"}]}" | /usr/local/sbin/servicedesk-nginx render > "$RENDER_TMP"
  diff -u "$SITE_FILE" "$RENDER_TMP" || true
fi
echo "done: user $APP_USER may run 'sudo -n /usr/local/sbin/servicedesk-nginx'"
