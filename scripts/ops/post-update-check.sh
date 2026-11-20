#!/bin/bash
# post-update-check.sh — is the portal server healthy after a package update or a reboot? READ-ONLY: changes nothing.
# Why: on 2026-11-20 a GUI update broke the database for 19 hours and nobody looked (docs/ops/PROD_UPDATES_AND_TIMESCALEDB.md).
# Run as root after every `apt upgrade` / reboot:   sudo bash scripts/ops/post-update-check.sh
# Exit 0 = all OK, 1 = something to fix (lines marked FAIL), warnings (WARN) do not fail it.
# PORTAL_API overrides the API address (default http://127.0.0.1:8000). Prints no secrets and no log contents beyond one short line.
set -u
API="${PORTAL_API:-http://127.0.0.1:8000}"
fails=0
ok()   { printf '  OK    %s\n' "$*"; }
warn() { printf '  WARN  %s\n' "$*"; }
fail() { printf '  FAIL  %s\n' "$*"; fails=$((fails + 1)); }

echo "== PostgreSQL clusters"
while read -r ver name port status _; do
  [ -z "$ver" ] && continue
  start=$(cat "/etc/postgresql/$ver/$name/start.conf" 2>/dev/null | grep -v '^#' | tr -d '[:space:]')
  if [ "$status" = "online" ]; then
    ok "$ver/$name on $port online"
    pre=$(sudo -u postgres psql -p "$port" -XAtc "SHOW shared_preload_libraries" 2>/dev/null)
    [ -n "$pre" ] && warn "$ver/$name shared_preload_libraries = '$pre' (the portal needs none)"
    for db in $(sudo -u postgres psql -p "$port" -XAtc "SELECT datname FROM pg_database WHERE datallowconn AND NOT datistemplate" 2>/dev/null); do
      ext=$(sudo -u postgres psql -p "$port" -d "$db" -XAtc "SELECT string_agg(extname || ' ' || extversion, ', ') FROM pg_extension WHERE extname <> 'plpgsql'" 2>&1)
      [ -n "$ext" ] && warn "$ver/$name db $db: extensions $ext (unused by the portal — a package update can break them)"
    done
  elif [ "$start" = "auto" ]; then
    fail "$ver/$name on $port is $status but starts automatically"
  else
    ok "$ver/$name on $port $status (start.conf: ${start:-?})"
  fi
done < <(pg_lsclusters -h 2>/dev/null)

echo "== PostgreSQL errors in the last 30 minutes"
port1=$(pg_lsclusters -h 2>/dev/null | awk '$4=="online"{print $3; exit}')
ltz=$( [ -n "$port1" ] && sudo -u postgres psql -p "$port1" -XAtc "SHOW log_timezone" 2>/dev/null)
since=$(TZ="${ltz:-UTC}" date -d '30 min ago' '+%Y-%m-%d %H:%M')     # the log's own time zone
for log in /var/log/postgresql/postgresql-*-main.log; do
  [ -f "$log" ] || continue
  lines=$(tail -n 5000 "$log" | awk -v s="$since" 'substr($0,1,16) >= s' | grep -E 'ERROR|FATAL|PANIC|ОШИБКА|ВАЖНО|ПАНИКА' \
          | grep -vE 'administrator command|по команде администратора')       # a normal restart, not an error
  n=$(printf '%s' "$lines" | grep -c .)
  if [ "$n" -gt 0 ]; then
    first=$(printf '%s\n' "$lines" | tail -n 1 | cut -c1-200 | iconv -f utf-8 -t utf-8 -c)
    fail "$(basename "$log"): $n error lines, last: $first"
  else
    ok "$(basename "$log"): no errors"
  fi
done

echo "== Services"
for u in servicedesk-api servicedesk-worker servicedesk-beat servicedesk-voice servicedesk-pbx nginx redis-server cloudflared; do
  systemctl cat "$u" >/dev/null 2>&1 || continue          # not installed here
  st=$(systemctl is-active "$u" 2>/dev/null)
  en=$(systemctl is-enabled "$u" 2>/dev/null)
  if [ "$st" = "active" ]; then ok "$u active"
  elif [ "$en" = "enabled" ]; then fail "$u is $st (enabled)"
  else warn "$u is $st ($en)"; fi
done

echo "== Portal"
body=$(curl -s -m 10 -w '\n%{http_code}' "$API/api/health")
code=$(printf '%s' "$body" | tail -n 1)
if [ "$code" = "200" ]; then ok "GET /api/health 200"
else fail "GET /api/health $code $(printf '%s' "$body" | head -n 1 | cut -c1-120) — wait 2 minutes after a restart (the worker heartbeat) and run again"; fi

echo "== Packages"
[ -f /var/run/reboot-required ] && warn "a reboot is required ($(tr '\n' ' ' < /var/run/reboot-required.pkgs 2>/dev/null | cut -c1-120))"
held=$(apt-mark showhold 2>/dev/null | tr '\n' ' ')
[ -n "$held" ] && warn "held packages: $held"
up=$(apt list --upgradable 2>/dev/null | grep -c upgradable)
[ "$up" -gt 0 ] && warn "$up packages can still be upgraded" || ok "nothing left to upgrade"

echo
if [ "$fails" -eq 0 ]; then echo "RESULT: OK"; exit 0; else echo "RESULT: $fails problem(s) — see FAIL above"; exit 1; fi
