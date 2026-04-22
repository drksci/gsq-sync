#!/usr/bin/env bash
# Wrap dist/gsq-sync into a double-clickable macOS .app bundle.
# The bundle's launcher opens Terminal.app and runs the TUI there.
#
# Usage:  bash scripts/build_app_bundle.sh
# Output: dist/GSQ Sync.app/

set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(cd "$HERE/.." && pwd)"

BIN="$ROOT/dist/gsq-sync"
ICON="$ROOT/build/icon.icns"
APP="$ROOT/dist/GSQ Sync.app"

if [ ! -x "$BIN" ]; then
    echo "error: $BIN missing — run 'uv run pyinstaller pyinstaller.spec' first" >&2
    exit 1
fi

echo "==> assembling $(basename "$APP")"
rm -rf "$APP"
mkdir -p "$APP/Contents/MacOS" "$APP/Contents/Resources"

# Binary sits in Resources (runs from terminal), launcher sits in MacOS.
cp "$BIN" "$APP/Contents/Resources/gsq-sync"
chmod +x "$APP/Contents/Resources/gsq-sync"

if [ -f "$ICON" ]; then
    cp "$ICON" "$APP/Contents/Resources/icon.icns"
fi

# Launcher: opens Terminal.app and runs the binary.
cat > "$APP/Contents/MacOS/GSQ Sync" <<'LAUNCHER'
#!/bin/bash
# Double-click launcher — opens Terminal.app and runs gsq-sync in it.
set -e
DIR="$(cd "$(dirname "$0")/../Resources" && pwd)"
BIN="$DIR/gsq-sync"

# Quote path for osascript (handles spaces).
QUOTED="${BIN//\"/\\\"}"

osascript <<EOF
tell application "Terminal"
    activate
    do script "clear; '$QUOTED'; echo; echo '(session ended — close this window)'; exit"
end tell
EOF
LAUNCHER
chmod +x "$APP/Contents/MacOS/GSQ Sync"

# Info.plist — makes it a proper .app bundle.
cat > "$APP/Contents/Info.plist" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>CFBundleName</key>                    <string>GSQ Sync</string>
    <key>CFBundleDisplayName</key>             <string>GSQ Sync</string>
    <key>CFBundleIdentifier</key>              <string>com.drksci.gsq-sync</string>
    <key>CFBundleVersion</key>                 <string>0.1.0</string>
    <key>CFBundleShortVersionString</key>      <string>0.1.0</string>
    <key>CFBundleExecutable</key>              <string>GSQ Sync</string>
    <key>CFBundleIconFile</key>                <string>icon.icns</string>
    <key>CFBundlePackageType</key>             <string>APPL</string>
    <key>CFBundleSignature</key>               <string>????</string>
    <key>LSMinimumSystemVersion</key>          <string>11.0</string>
    <key>NSHighResolutionCapable</key>         <true/>
    <key>LSUIElement</key>                     <false/>
    <key>NSHumanReadableCopyright</key>        <string>© 2026 d/rksci · drksci.com</string>
</dict>
</plist>
PLIST

# Ad-hoc codesign so Gatekeeper doesn't whinge on launch from Finder.
codesign --force --deep --sign - "$APP" 2>&1 | tail -3 || true

echo "==> built: $APP"
echo "   size:   $(du -sh "$APP" | cut -f1)"
echo "   open:   open '$APP'"
