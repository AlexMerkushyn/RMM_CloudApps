#!/bin/bash
# Installs the self-hosted draw.io web app used by the diagram module (served at /drawio/).
# Pinned version + checksum; idempotent. Run on every host after pulling (also done by `npm run build`'s prebuild).
#   bash scripts/install_drawio.sh            -> installs into vendor/drawio
set -euo pipefail
VERSION="31.5.3"
SHA256="6c4ab25145c3479bf0097e4fccd20c602968615986bc999af8a214719fabd3f4"
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
DEST="$ROOT/vendor/drawio"

if [ -f "$DEST/VERSION" ] && [ "$(cat "$DEST/VERSION")" = "$VERSION" ]; then
  cp "$ROOT/scripts/drawio/PostConfig.js" "$DEST/js/PostConfig.js"
  echo "draw.io $VERSION already installed in $DEST (overrides refreshed)"
  exit 0
fi

TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT
echo "Downloading draw.io $VERSION ..."
curl -fsSL -o "$TMP/draw.war" "https://github.com/jgraph/drawio/releases/download/v$VERSION/draw.war"
echo "$SHA256  $TMP/draw.war" | sha256sum -c --quiet
mkdir -p "$TMP/web"
(cd "$TMP/web" && unzip -q ../draw.war)
# Server-side Java parts and cloud-storage connectors are not used in embed mode
rm -rf "$TMP/web/WEB-INF" "$TMP/web/META-INF" "$TMP/web/connect"
rm -f "$TMP/web/"{dropbox,github,gitlab,onedrive3,teams,open,clear}.html "$TMP/web/monday-app-association.json"
# Our overrides (sidebar on small screens etc.)
cp "$ROOT/scripts/drawio/PostConfig.js" "$TMP/web/js/PostConfig.js"
echo "$VERSION" > "$TMP/web/VERSION"
rm -rf "$DEST.new" && mkdir -p "$(dirname "$DEST")" && mv "$TMP/web" "$DEST.new"
rm -rf "$DEST" && mv "$DEST.new" "$DEST"
echo "draw.io $VERSION installed in $DEST ($(du -sh "$DEST" | cut -f1))"
