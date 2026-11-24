# Space Invaders (pygame)

Controls: Left/Right or A/D move, Space fire, P pause, Esc quit.
High score is saved to `~/.space_invaders_high`.

## Install on antiX from an external drive
1. Copy this folder to the drive.
2. On antiX, open a terminal in the folder and run `sh install.sh`.
   It installs `python3-pygame` via apt, or from `.deb` files in a `debs/`
   folder if you put them there (see below), then copies the game to `~/space_invaders`.
3. Launch with `~/space_invaders/play.sh`.

## Fully offline install
On any internet-connected antiX/Debian machine of the same release and architecture:

    mkdir debs && cd debs
    apt-get download $(apt-cache depends --recurse --no-recommends --no-suggests \
        --no-conflicts --no-breaks --no-replaces --no-enhances python3-pygame \
        | grep '^\w' | sort -u)

Copy `debs/` next to `install.sh` on the drive. (Packages already installed on the
target are harmless to reinstall.)

## Hardware note
antiX is an x86 distribution. It runs on Intel MacBook Pros, not Apple Silicon
(M1 and later) ones.
