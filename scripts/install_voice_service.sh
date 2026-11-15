#!/usr/bin/env bash
# Installs the systemd unit `servicedesk-voice` — «עוזר קולי», the AI that answers instead of Shidurit (backend/app/services/voice_ai/service.py,
# docs/asterisc/VOICE_AI.md). Run ONCE as root on the portal server (the owner or the production agent); the portal never installs it itself.
#   sudo APP_DIR=/opt/servicedesk/app APP_USER=servicedesk PBX_IP=176.88.15.10 bash scripts/install_voice_service.sh
# What it does: writes /etc/systemd/system/servicedesk-voice.service (runs as the app user, reads backend/.env, restarts on failure), enables and
# starts it; with ufw active, opens 9092 (AudioSocket) and 9093 (the dialplan's questions) ONLY from PBX_IP.
# Speech on our own server (optional, docs/asterisc/VOICE_AI.md §«Локальная речь»): LOCAL_SPEECH=1 (default) installs the libraries of
# backend/requirements-voice-local.txt into the venv as the app user (~300 MB, CPU only); MODELS="zipformer noa renikud" (or "… whisper") also
# downloads those models (else: the «הורדה» buttons in the portal). LOCAL_SPEECH=0 skips both. Re-running the script is safe.
# What it does NOT do: touch sudoers or update.sh (see the note at the end), touch the PBX, store any key (keys are entered in the portal).
# The service answers «off» to every call until the assistant is switched on in the portal — installing it changes nothing for the callers.
set -euo pipefail

APP_DIR="${APP_DIR:-/opt/servicedesk/app}"
APP_USER="${APP_USER:-servicedesk}"
PBX_IP="${PBX_IP:-176.88.15.10}"
AUDIO_PORT="${VOICE_AI_AUDIO_PORT:-9092}"
HTTP_PORT="${VOICE_AI_HTTP_PORT:-9093}"
LOCAL_SPEECH="${LOCAL_SPEECH:-1}"
MODELS="${MODELS:-}"
UNIT=/etc/systemd/system/servicedesk-voice.service

[ "$(id -u)" -eq 0 ] || { echo "Run as root (sudo)." >&2; exit 1; }
[ -x "$APP_DIR/backend/venv/bin/python" ] || { echo "No $APP_DIR/backend/venv/bin/python — set APP_DIR." >&2; exit 1; }
id "$APP_USER" >/dev/null 2>&1 || { echo "No user $APP_USER — set APP_USER." >&2; exit 1; }
[ ! -e "$UNIT" ] || grep -q "servicedesk-portal-voice-ai" "$UNIT" || { echo "$UNIT exists and is not ours — not overwriting." >&2; exit 1; }
"$APP_DIR/backend/venv/bin/python" -c "import anthropic" 2>/dev/null || { echo "The 'anthropic' package is missing: $APP_DIR/backend/venv/bin/pip install -r $APP_DIR/backend/requirements.txt" >&2; exit 1; }

if [ "$LOCAL_SPEECH" = "1" ]; then
  echo "Local speech: installing backend/requirements-voice-local.txt into the venv (as $APP_USER)…"
  "$APP_DIR/backend/venv/bin/python" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 12) else 1)' \
    || { echo "Local speech needs Python >= 3.12 in the venv — skipped (LOCAL_SPEECH=0 to silence)." >&2; LOCAL_SPEECH=0; }
fi
if [ "$LOCAL_SPEECH" = "1" ]; then
  sudo -u "$APP_USER" -H "$APP_DIR/backend/venv/bin/pip" install -q -r "$APP_DIR/backend/requirements-voice-local.txt"
  if [ -n "$MODELS" ]; then
    echo "Local speech: downloading models: $MODELS"
    (cd "$APP_DIR/backend" && sudo -u "$APP_USER" -H "$APP_DIR/backend/venv/bin/python" -m app.services.voice_ai.local_speech download $MODELS)
  fi
fi

cat > "$UNIT" <<UNIT_EOF
# servicedesk-portal-voice-ai (written by scripts/install_voice_service.sh)
[Unit]
Description=Service Desk voice assistant («עוזר קולי»: AudioSocket + speech + Claude)
After=network.target postgresql.service redis.service

[Service]
User=$APP_USER
Group=$APP_USER
WorkingDirectory=$APP_DIR/backend
Environment="PATH=$APP_DIR/backend/venv/bin:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin"
Environment="VOICE_AI_AUDIO_PORT=$AUDIO_PORT" "VOICE_AI_HTTP_PORT=$HTTP_PORT"
EnvironmentFile=$APP_DIR/backend/.env
ExecStart=$APP_DIR/backend/venv/bin/python -m app.services.voice_ai.service
Restart=always
RestartSec=3
NoNewPrivileges=yes
PrivateTmp=yes

[Install]
WantedBy=multi-user.target
UNIT_EOF
chmod 644 "$UNIT"
systemctl daemon-reload
systemctl enable servicedesk-voice
systemctl restart servicedesk-voice
sleep 2
systemctl is-active servicedesk-voice

if command -v ufw >/dev/null 2>&1 && ufw status | grep -q "Status: active"; then
  ufw allow from "$PBX_IP" to any port "$AUDIO_PORT" proto tcp comment "servicedesk-voice audio (PBX only)"
  ufw allow from "$PBX_IP" to any port "$HTTP_PORT" proto tcp comment "servicedesk-voice control (PBX only)"
  echo "ufw: $AUDIO_PORT and $HTTP_PORT opened only from $PBX_IP."
else
  echo "No active ufw: make sure only the PBX ($PBX_IP) can reach TCP $AUDIO_PORT and $HTTP_PORT (FortiGate / host firewall)."
fi
echo
echo "Done. The service answers «off» (Shidurit) until the assistant is configured and switched on in the portal (עוזר קולי)."
if [ "$LOCAL_SPEECH" = "1" ]; then
  echo "Local speech: libraries installed; models — «מודולים ואינטגרציות» → «עוזר קולי» → «קול ובינה מלאכותית» → «הורדה» (or MODELS=…)."
fi
echo "Next: add 'servicedesk-voice' to the services update.sh restarts after a deploy, and to the restart rule of /etc/sudoers.d/servicedesk-deploy"
echo "(by hand — this script never edits sudoers). Logs: journalctl -u servicedesk-voice -n 100 --no-pager"
