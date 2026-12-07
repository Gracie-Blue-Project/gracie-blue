#!/usr/bin/env bash
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
XDG_DATA_HOME="${XDG_DATA_HOME:-$HOME/.local/share}"
BIN_DIR="$HOME/.local/bin"
APPS_DIR="$XDG_DATA_HOME/applications"
ICON_DIR="$XDG_DATA_HOME/icons/hicolor/scalable/apps"
MIME_DIR="$XDG_DATA_HOME/mime/packages"

echo "==> Syncing editable gracie-blue entry point via uv..."
(cd "$REPO_ROOT" && uv sync --offline >/dev/null 2>&1 || uv sync)

VENV_BIN="$REPO_ROOT/.venv/bin/gracie-blue"
if [[ ! -x "$VENV_BIN" ]]; then
    echo "Error: expected launcher at $VENV_BIN" >&2
    exit 1
fi

mkdir -p "$BIN_DIR" "$APPS_DIR" "$ICON_DIR" "$MIME_DIR"

echo "==> Linking $BIN_DIR/gracie-blue -> $VENV_BIN"
ln -sfn "$VENV_BIN" "$BIN_DIR/gracie-blue"

echo "==> Installing app icon to $ICON_DIR/gracie-blue.svg"
cp "$REPO_ROOT/assets/gracie-blue.svg" "$ICON_DIR/gracie-blue.svg"

echo "==> Installing desktop entry to $APPS_DIR/gracie-blue.desktop"
sed "s|@EXEC_PATH@|$BIN_DIR/gracie-blue|g" \
    "$REPO_ROOT/packaging/linux/gracie-blue.desktop" \
    > "$APPS_DIR/gracie-blue.desktop"
chmod 644 "$APPS_DIR/gracie-blue.desktop"

echo "==> Registering .gracie MIME type"
cp "$REPO_ROOT/packaging/linux/gracie-blue-mime.xml" "$MIME_DIR/gracie-blue.xml"

if command -v update-mime-database >/dev/null 2>&1; then
    update-mime-database "$XDG_DATA_HOME/mime" || true
fi
if command -v update-desktop-database >/dev/null 2>&1; then
    update-desktop-database "$APPS_DIR" || true
fi
if command -v xdg-mime >/dev/null 2>&1; then
    xdg-mime default gracie-blue.desktop application/x-gracie-blue-quilt || true
fi
if command -v gtk-update-icon-cache >/dev/null 2>&1; then
    gtk-update-icon-cache -f -t "$XDG_DATA_HOME/icons/hicolor" >/dev/null 2>&1 || true
fi

echo ""
echo "Gracie Blue desktop launcher installed!"
echo "  • App menu / dock: Gracie Blue"
echo "  • Terminal command: gracie-blue [file.gracie]"
echo "  • Double-click .gracie files to open directly"
if [[ ":$PATH:" != *":$BIN_DIR:"* ]]; then
    echo "  • Note: add $BIN_DIR to your PATH to run 'gracie-blue' from any terminal."
fi
