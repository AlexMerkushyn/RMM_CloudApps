#!/usr/bin/env bash
# Installs the migration step of the deploy (docs/PROJECT_STATE.md §3 «Деплой», owner 2026-11-08, variant 1).
#
#   sudo bash scripts/install_deploy_helper.sh                        # install / update (idempotent)
#   sudo bash scripts/install_deploy_helper.sh --deploy-user compu --app-user servicedesk --app-dir /opt/servicedesk/app
#   sudo bash scripts/install_deploy_helper.sh --uninstall
#
# What it does:
#   - /usr/local/sbin/servicedesk-migrate (root:root 0755) from scripts/deploy/servicedesk-migrate.tpl with the app dir filled in:
#     loads backend/.env and runs `alembic upgrade head`, nothing else, no arguments
#   - /etc/sudoers.d/servicedesk-migrate (its OWN file — never servicedesk-deploy, which holds the deploy user's restart rule): the DEPLOY user may run exactly that file as the APP user, without a password, with no arguments
#     (checked with visudo before it is put in place)
# backend/.env stays 0600 for the app user. update.sh then calls:   sudo -n -u <app user> /usr/local/sbin/servicedesk-migrate
# Trust note: the deploy user already deploys the code the services run (git pull), so this adds no power beyond the deploy itself.
set -euo pipefail

[ "$(id -u)" -eq 0 ] || { echo "run with sudo" >&2; exit 1; }
REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
DEPLOY_USER="compu"; APP_USER=""; APP_DIR="$REPO"; UNINSTALL=0
while [ $# -gt 0 ]; do
  case "$1" in
    --deploy-user) DEPLOY_USER="${2:?}"; shift 2 ;;
    --app-user) APP_USER="${2:?}"; shift 2 ;;
    --app-dir) APP_DIR="${2:?}"; shift 2 ;;
    --uninstall) UNINSTALL=1; shift ;;
    *) echo "unknown option $1" >&2; exit 1 ;;
  esac
done
TARGET=/usr/local/sbin/servicedesk-migrate
SUDOERS=/etc/sudoers.d/servicedesk-migrate        # not servicedesk-deploy: that file is the deploy user's «systemctl restart» rule on the server
MARK='# scripts/install_deploy_helper.sh'

# never touch a sudoers file this script did not write
if [ -e "$SUDOERS" ] && ! grep -qF "$MARK" "$SUDOERS"; then
  echo "$SUDOERS exists and was not made by this script — not touching it" >&2
  exit 1
fi

if [ "$UNINSTALL" -eq 1 ]; then
  rm -f "$TARGET" "$SUDOERS"
  echo "removed $TARGET and $SUDOERS"
  exit 0
fi

[ -n "$APP_USER" ] || APP_USER="$(stat -c %U "$APP_DIR/backend")"
name_ok() { [[ "$1" =~ ^[a-z_][a-z0-9_-]{0,31}$ ]]; }
name_ok "$DEPLOY_USER" && name_ok "$APP_USER" || { echo "bad user name" >&2; exit 1; }
[[ "$APP_DIR" =~ ^/[A-Za-z0-9_./-]+$ ]] || { echo "bad app dir (letters, digits, _ . / - only)" >&2; exit 1; }
id "$DEPLOY_USER" >/dev/null 2>&1 || { echo "no such user: $DEPLOY_USER" >&2; exit 1; }
id "$APP_USER" >/dev/null 2>&1 || { echo "no such user: $APP_USER" >&2; exit 1; }
[ "$DEPLOY_USER" != "$APP_USER" ] || { echo "deploy user and app user are the same: nothing to install" >&2; exit 1; }
[ -x "$APP_DIR/backend/venv/bin/alembic" ] || { echo "no $APP_DIR/backend/venv/bin/alembic" >&2; exit 1; }
command -v visudo >/dev/null || { echo "visudo is not installed" >&2; exit 1; }

tmp="$(mktemp)"; trap 'rm -f "$tmp" "${tmp}.sudoers"' EXIT
sed "s#@APP_DIR@#${APP_DIR}#" "$REPO/scripts/deploy/servicedesk-migrate.tpl" > "$tmp"
bash -n "$tmp"
install -m 0755 -o root -g root "$tmp" "$TARGET"

printf '%s: %s may run the migration step as %s\n%s ALL=(%s) NOPASSWD: %s ""\n' "$MARK" "$DEPLOY_USER" "$APP_USER" "$DEPLOY_USER" "$APP_USER" "$TARGET" > "${tmp}.sudoers"
visudo -cf "${tmp}.sudoers" >/dev/null || { echo "the sudoers line did not pass visudo" >&2; exit 1; }
install -m 0440 -o root -g root "${tmp}.sudoers" "$SUDOERS"

echo "installed $TARGET (app dir $APP_DIR) and $SUDOERS"
echo "in update.sh replace the lines that load backend/.env and run alembic with:"
echo "    sudo -n -u $APP_USER $TARGET"
