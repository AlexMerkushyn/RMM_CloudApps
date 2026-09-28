#!/usr/bin/env bash
# Installs the privileged helper of the portal's SSL management (docs/PROJECT_STATE.md §5.14).
#
#   sudo bash scripts/install_tls_helper.sh            # install / update the helper (idempotent)
#   sudo bash scripts/install_tls_helper.sh --diff     # also show what the portal would write to nginx
#
# What it does:
#   - /usr/local/sbin/servicedesk-nginx (root, 0755) from scripts/tls/servicedesk-nginx
#   - /etc/servicedesk/nginx.json with this checkout's paths (kept if it already exists; --reconfigure rewrites it)
#   - /etc/sudoers.d/servicedesk-tls: the app user may run only that helper as root, without a password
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

if [ ! -f /etc/servicedesk/nginx.json ] || [ "$RECONF" -eq 1 ]; then
  cat > /etc/servicedesk/nginx.json <<EOF
{
  "site_file": "$SITE_FILE",
  "frontend_dist": "$REPO/frontend/dist",
  "drawio_dir": "$REPO/vendor/drawio",
  "uploads_dir": "$REPO/backend/data/uploads",
  "api_upstream": "http://localhost:8000",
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

if [ ! -e "/etc/nginx/sites-enabled/$(basename "$SITE_FILE")" ] && [ -f "$SITE_FILE" ]; then
  echo "note: $SITE_FILE is not enabled in /etc/nginx/sites-enabled" >&2
fi

echo "helper: $(/usr/local/sbin/servicedesk-nginx status)"
if [ "$DIFF" -eq 1 ] && [ -f "$SITE_FILE" ]; then
  NAMES="$(grep -m1 -oP '^\s*server_name\s+\K[^;]+' "$SITE_FILE" | tr ' ' '\n' | grep -v '^$' | sed 's/.*/"&"/' | paste -sd, -)"
  echo "{\"https\": false, \"server_names\": [${NAMES:-\"localhost\"}]}" | /usr/local/sbin/servicedesk-nginx render > /tmp/servicedesk-nginx.render
  diff -u "$SITE_FILE" /tmp/servicedesk-nginx.render || true
fi
echo "done: user $APP_USER may run 'sudo -n /usr/local/sbin/servicedesk-nginx'"
