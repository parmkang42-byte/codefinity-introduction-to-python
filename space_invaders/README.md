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
Your MacBook Pro's Core Duo (2006) is a 32-bit (i386) CPU, so the `.deb` files must be
the **i386** builds, from the same Debian release as antiX 26. Do not use pip wheels:
pygame publishes none for 32-bit Linux. Easiest is to download them on the MacBook
itself while it has internet, then reuse the folder on other machines:

    mkdir debs && cd debs
    apt-get download $(apt-cache depends --recurse --no-recommends --no-suggests \
        --no-conflicts --no-breaks --no-replaces --no-enhances python3-pygame \
        | grep '^\w' | sort -u)

Copy `debs/` next to `install.sh` on the drive. Already-installed packages are harmless
to reinstall.

## Hardware notes
- antiX is an x86 distribution: Intel MacBook Pros work, Apple Silicon ones do not.
- The game uses software rendering at 800x600 and 60 FPS; it is light enough for a
  1.67 GHz Core Duo with 2 GB RAM. If it stutters, lower `FPS` at the top of
  `space_invaders.py` to 30.
