#!/bin/sh
# Install Space Invaders on antiX (or any Debian-based Linux).
# Run from the folder on your drive:   sh install.sh
#
# Needs: python3 with Tk (package python3-tk), a sound player (paplay, pw-play,
# aplay or sox) and DejaVu fonts.  Missing ones are installed from ./debs/*.deb
# if that folder exists (offline), otherwise with apt-get (needs internet).
set -e
HERE="$(cd "$(dirname "$0")" && pwd)"
DEST="$HOME/space_invaders"
PYTHON="${PYTHON:-python3}"

have_player() {
    for p in paplay pw-play aplay play; do command -v "$p" >/dev/null 2>&1 && return 0; done
    return 1
}

NEED=""
"$PYTHON" -c "import tkinter" 2>/dev/null || NEED="$NEED python3-tk"
have_player || NEED="$NEED alsa-utils"
fc-list 2>/dev/null | grep -qi "dejavu sans" || NEED="$NEED fonts-dejavu-core"

if [ -n "$NEED" ]; then
    echo "Missing:$NEED"
    if ls "$HERE"/debs/*.deb >/dev/null 2>&1; then
        echo "Installing from $HERE/debs (offline)..."
        sudo dpkg -i "$HERE"/debs/*.deb
    else
        echo "Installing with apt-get (needs internet)..."
        sudo apt-get update
        # shellcheck disable=SC2086
        sudo apt-get install -y $NEED
    fi
fi

"$PYTHON" -c "import tkinter" || { echo "Tk is still not available - stopping."; exit 1; }

mkdir -p "$DEST"
cp "$HERE"/*.py "$DEST/"
cat > "$DEST/play.sh" <<EOT
#!/bin/sh
cd "\$(dirname "\$0")"
exec $PYTHON main.py
EOT
chmod +x "$DEST/play.sh"

# Menu entry (shows up in most application menus after a menu refresh).
mkdir -p "$HOME/.local/share/applications"
cat > "$HOME/.local/share/applications/space-invaders.desktop" <<EOT
[Desktop Entry]
Type=Application
Name=Space Invaders
Exec=$DEST/play.sh
Terminal=false
Categories=Game;ArcadeGame;
EOT

echo "Rendering the sound effects and music once (can take a minute on an old CPU)..."
"$PYTHON" "$DEST/sound.py" --prerender || echo "(audio render failed; the game will run silently)"

echo "Done. Play with:  $DEST/play.sh"
