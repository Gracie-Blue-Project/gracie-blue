#!/usr/bin/env bash
set -euo pipefail

XDG_DATA_HOME="${XDG_DATA_HOME:-$HOME/.local/share}"
BIN_DIR="$HOME/.local/bin"
APPS_DIR="$XDG_DATA_HOME/applications"
ICON_DIR="$XDG_DATA_HOME/icons/hicolor/scalable/apps"
MIME_DIR="$XDG_DATA_HOME/mime/packages"

rm -f "$BIN_DIR/gracie-blue" \
      "$APPS_DIR/gracie-blue.desktop" \
      "$ICON_DIR/gracie-blue.svg" \
      "$MIME_DIR/gracie-blue.xml"

if command -v update-mime-database >/dev/null 2>&1; then
    update-mime-database "$XDG_DATA_HOME/mime" || true
fi
if command -v update-desktop-database >/dev/null 2>&1; then
    update-desktop-database "$APPS_DIR" || true
fi

echo "Removed Gracie Blue desktop launcher and MIME association."
