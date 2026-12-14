#!/usr/bin/env bash
# Install the deck-architect render tools without sudo, into one folder.
#
#   node (portable, if no Linux node >= 18 is on PATH), Marp CLI, Mermaid CLI,
#   Chrome for Testing (via puppeteer), missing Chrome shared libraries
#   (extracted from apt packages, no root), LibreOffice AppImage (extracted).
#
# Usage: setup_tools.sh [TOOLS_DIR]      default: ${DECK_TOOLS:-$HOME/.cache/deck-architect}
# Then:  source TOOLS_DIR/env.sh
# Re-running is safe; finished steps are skipped.
set -euo pipefail

T="${1:-${DECK_TOOLS:-$HOME/.cache/deck-architect}}"
mkdir -p "$T"
T="$(cd "$T" && pwd)"
NODE_VERSION="${NODE_VERSION:-v22.11.0}"
LO_URL="${LO_URL:-https://appimages.libreitalia.org/LibreOffice-fresh.basic-x86_64.AppImage}"
log() { printf '[setup] %s\n' "$*"; }

# 1. node. On WSL, PATH often finds the Windows node first; it cannot run these tools.
NODE_BIN=""
if command -v node >/dev/null 2>&1; then
  n="$(command -v node)"
  if [[ "$n" != /mnt/* ]] && node -e 'process.exit(+process.versions.node.split(".")[0] >= 18 ? 0 : 1)'; then
    NODE_BIN="$(dirname "$n")"
  fi
fi
if [[ -z "$NODE_BIN" ]]; then
  NODE_BIN="$T/node/bin"
  if [[ ! -x "$NODE_BIN/node" ]]; then
    log "downloading node $NODE_VERSION"
    curl -fsSL "https://nodejs.org/dist/$NODE_VERSION/node-$NODE_VERSION-linux-x64.tar.xz" | tar -xJ -C "$T"
    mv "$T/node-$NODE_VERSION-linux-x64" "$T/node"
  fi
fi
export PATH="$NODE_BIN:$PATH"
log "node $(node --version) at $NODE_BIN"

# 2. Marp + Mermaid CLIs; puppeteer downloads Chrome for Testing into the tools folder.
export PUPPETEER_CACHE_DIR="$T/puppeteer"
if [[ ! -x "$T/npm/node_modules/.bin/marp" || ! -x "$T/npm/node_modules/.bin/mmdc" ]]; then
  log "installing @marp-team/marp-cli and @mermaid-js/mermaid-cli"
  mkdir -p "$T/npm"
  npm install --silent --no-fund --no-audit --prefix "$T/npm" @marp-team/marp-cli@4 @mermaid-js/mermaid-cli@11
fi
CHROME="$(find "$PUPPETEER_CACHE_DIR" -type f -name chrome -path '*chrome-linux64*' 2>/dev/null | head -1 || true)"
if [[ -z "$CHROME" ]]; then
  log "downloading Chrome for Testing"
  (cd "$T/npm" && npx --yes puppeteer browsers install chrome >/dev/null)
  CHROME="$(find "$PUPPETEER_CACHE_DIR" -type f -name chrome -path '*chrome-linux64*' | head -1)"
fi
log "chrome at $CHROME"

# 3. Missing shared libraries for Chrome, extracted from apt packages without root.
mkdir -p "$T/libs"
export LD_LIBRARY_PATH="$T/libs/usr/lib/x86_64-linux-gnu:$T/libs/lib/x86_64-linux-gnu${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
declare -A PKG=(
  [libnss3.so]=libnss3 [libnssutil3.so]=libnss3 [libsmime3.so]=libnss3
  [libnspr4.so]=libnspr4 [libplc4.so]=libnspr4 [libplds4.so]=libnspr4
  [libasound.so.2]="libasound2t64 libasound2" [libatk-1.0.so.0]="libatk1.0-0t64 libatk1.0-0"
  [libatk-bridge-2.0.so.0]="libatk-bridge2.0-0t64 libatk-bridge2.0-0" [libatspi.so.0]="libatspi2.0-0t64 libatspi2.0-0"
  [libcups.so.2]="libcups2t64 libcups2" [libxkbcommon.so.0]=libxkbcommon0 [libXcomposite.so.1]=libxcomposite1
  [libXdamage.so.1]=libxdamage1 [libXrandr.so.2]=libxrandr2 [libXfixes.so.3]=libxfixes3 [libgbm.so.1]=libgbm1
  [libpango-1.0.so.0]=libpango-1.0-0 [libcairo.so.2]=libcairo2 [libdrm.so.2]=libdrm2 [libdbus-1.so.3]=libdbus-1-3
  [libxshmfence.so.1]=libxshmfence1 [libavahi-common.so.3]=libavahi-common3 [libavahi-client.so.3]=libavahi-client3
)
declare -A DONE=()
for pass in 1 2 3; do
  missing="$(ldd "$CHROME" 2>/dev/null | awk '/not found/{print $1}' | sort -u)"
  [[ -z "$missing" ]] && break
  for lib in $missing; do
    cands="${PKG[$lib]:-}"
    if [[ -z "$cands" ]]; then log "no package known for $lib"; continue; fi
    for p in $cands; do
      [[ -n "${DONE[$p]:-}" ]] && break
      if (cd "$T/libs" && apt-get download "$p" >/dev/null 2>&1); then
        for deb in "$T"/libs/"$p"_*.deb; do dpkg-deb -x "$deb" "$T/libs"; rm -f "$deb"; done
        DONE[$p]=1
        log "extracted $p for $lib"
        break
      fi
    done
  done
done
still="$(ldd "$CHROME" 2>/dev/null | awk '/not found/{print $1}' | sort -u | tr '\n' ' ')"
[[ -n "$still" ]] && log "WARNING: chrome still misses: $still"

# 4. LibreOffice for PPTX -> PDF rendering.
SOFFICE="$(command -v soffice || command -v libreoffice || true)"
if [[ -z "$SOFFICE" ]]; then
  SOFFICE="$(find "$T/libreoffice/squashfs-root/opt" -path '*/program/soffice' -type f 2>/dev/null | head -1 || true)"
  if [[ -z "$SOFFICE" ]]; then
    log "downloading LibreOffice AppImage"
    mkdir -p "$T/libreoffice"
    curl -fsSL -o "$T/libreoffice/lo.AppImage" "$LO_URL"
    chmod +x "$T/libreoffice/lo.AppImage"
    (cd "$T/libreoffice" && ./lo.AppImage --appimage-extract >/dev/null && rm -f lo.AppImage)
    SOFFICE="$(find "$T/libreoffice/squashfs-root/opt" -path '*/program/soffice' -type f | head -1)"
  fi
fi
log "soffice at $SOFFICE"

cat > "$T/env.sh" <<EOF
export PATH="$NODE_BIN:$T/npm/node_modules/.bin:\$PATH"
export PUPPETEER_CACHE_DIR="$PUPPETEER_CACHE_DIR"
export PUPPETEER_EXECUTABLE_PATH="$CHROME"
export CHROME_PATH="$CHROME"
export LD_LIBRARY_PATH="$LD_LIBRARY_PATH"
export DECK_SOFFICE="$SOFFICE"
export DECK_TOOLS="$T"
EOF
log "done. Run: source $T/env.sh"
