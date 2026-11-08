#!/bin/bash
# servicedesk-migrate — the database migration step of a deploy, run as the SERVICE user (installed by scripts/install_deploy_helper.sh).
# Why: backend/.env is 0600 for the service user (security audit 2026-11-06), so the deploy user (update.sh, the GitHub runner) cannot read it to
# run `alembic upgrade head`. The deploy user may run only THIS file as the service user (sudoers, no arguments); it takes none.
# @APP_DIR@ is filled in at install time — nothing a caller passes can change what it does.
set -euo pipefail
APP_DIR='@APP_DIR@'
cd "$APP_DIR/backend"
[ -x venv/bin/alembic ] || { echo "servicedesk-migrate: no venv/bin/alembic in $APP_DIR/backend" >&2; exit 2; }
[ -r .env ] || { echo "servicedesk-migrate: cannot read .env — run it as the service user (sudo -u <service user>)" >&2; exit 3; }
set -a
. ./.env
set +a
exec venv/bin/alembic upgrade head
