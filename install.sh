#!/usr/bin/env bash
# Installs Snowflake for the current user, straight from this clone.
set -euo pipefail

SRC="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BIN="$HOME/.local/bin"
APPS="$HOME/.local/share/applications"
ICONS="$HOME/.local/share/icons/hicolor"

command -v python3 >/dev/null || { echo "python3 is required" >&2; exit 1; }
python3 -c "import PySide6.QtWidgets" 2>/dev/null || {
    echo "PySide6 is required:  sudo dnf install python3-pyside6" >&2; exit 1; }
command -v systemctl >/dev/null || echo "warning: systemctl not found" >&2
command -v podman    >/dev/null || echo "warning: podman not found (needed to run the proxy)" >&2

mkdir -p "$BIN" "$APPS"

cat > "$BIN/snowflake-control" <<LAUNCHER
#!/usr/bin/env bash
exec env PYTHONPATH="$SRC\${PYTHONPATH:+:\$PYTHONPATH}" python3 -m snowflakecontrol "\$@"
LAUNCHER
chmod +x "$BIN/snowflake-control"

for s in 48 64 128 256 512; do
    install -Dm 0644 "$SRC/assets/snowflake-control-${s}.png" \
        "$ICONS/${s}x${s}/apps/snowflake-control.png"
done
install -Dm 0644 "$SRC/assets/snowflake-control.svg" \
    "$ICONS/scalable/apps/snowflake-control.svg"
sed "s|^Exec=snowflake-control$|Exec=$BIN/snowflake-control|" \
    "$SRC/packaging/snowflake-control.desktop" > "$APPS/snowflake-control.desktop"
update-desktop-database "$APPS" 2>/dev/null || true

echo "Installed:"
echo "  $BIN/snowflake-control"
echo "  $APPS/snowflake-control.desktop"
echo
echo "Run it with: snowflake-control"
