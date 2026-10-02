#!/usr/bin/env bash
# Cloudflare Tunnel connector for remote access (docs/REMOTE_ACCESS.md).
#   sudo bash scripts/install_cloudflared.sh <TUNNEL_TOKEN>
# The token comes from Cloudflare Zero Trust → Networks → Tunnels → <tunnel> → Install connector. It is stored only by
# cloudflared's own systemd unit (root-readable), never in the portal. In the tunnel's "Public hostname" settings point
# the hostname (e.g. portal2.example.com) to  http://127.0.0.1:<port>  — the port of «ניהול» → «גישה מרחוק» (8088).
# Remove:  sudo cloudflared service uninstall && sudo apt-get remove cloudflared
set -euo pipefail
TOKEN="${1:-}"
if [ -z "$TOKEN" ] || [ "$(id -u)" != "0" ]; then
  echo "usage: sudo bash $0 <TUNNEL_TOKEN>" >&2
  exit 2
fi
if ! command -v cloudflared >/dev/null 2>&1; then
  install -d -m 0755 /usr/share/keyrings
  curl -fsSL https://pkg.cloudflare.com/cloudflare-main.gpg -o /usr/share/keyrings/cloudflare-main.gpg
  echo "deb [signed-by=/usr/share/keyrings/cloudflare-main.gpg] https://pkg.cloudflare.com/cloudflared any main" \
    > /etc/apt/sources.list.d/cloudflared.list
  apt-get update -qq
  apt-get install -y -qq cloudflared
fi
if systemctl list-unit-files cloudflared.service >/dev/null 2>&1 && systemctl cat cloudflared >/dev/null 2>&1; then
  cloudflared service uninstall >/dev/null 2>&1 || true
fi
cloudflared service install "$TOKEN"
# metrics on loopback: the portal checks /ready (ניהול → גישה מרחוק → מצב cloudflared)
UNIT=/etc/systemd/system/cloudflared.service
if [ -f "$UNIT" ] && ! grep -q -- "--metrics" "$UNIT"; then
  # recent cloudflared already listens on 127.0.0.1:20241-20245; pin it for older versions
  sed -i 's#tunnel run#tunnel --metrics 127.0.0.1:20241 run#' "$UNIT"
  systemctl daemon-reload
  systemctl restart cloudflared
fi
sleep 3
echo "cloudflared: $(systemctl is-active cloudflared)"
curl -fsS http://127.0.0.1:20241/ready || echo "(metrics not ready yet)"
