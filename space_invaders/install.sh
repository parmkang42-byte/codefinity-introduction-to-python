#!/bin/sh
# Install Space Invaders on antiX (Debian-based). Run from the folder on your drive:
#   sh install.sh
set -e
HERE="$(cd "$(dirname "$0")" && pwd)"
DEST="$HOME/space_invaders"

if ! python3 -c "import pygame" 2>/dev/null; then
    if ls "$HERE"/debs/*.deb >/dev/null 2>&1; then
        echo "Installing pygame from bundled .deb files (offline)..."
        sudo dpkg -i "$HERE"/debs/*.deb
    else
        echo "Installing pygame with apt (needs internet)..."
        sudo apt-get update && sudo apt-get install -y python3-pygame
    fi
fi

mkdir -p "$DEST"
cp "$HERE/space_invaders.py" "$DEST/"
cat > "$DEST/play.sh" <<'EOT'
#!/bin/sh
exec python3 "$(dirname "$0")/space_invaders.py"
EOT
chmod +x "$DEST/play.sh" "$DEST/space_invaders.py"
echo "Done. Play with:  $DEST/play.sh"
