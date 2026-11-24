"""Space Invaders - a Tkinter arcade game.

Run directly (PyCharm: right-click -> Run 'main'), or double-click run.bat.
Requires only the standard library.

    main.py       this launcher
    app.py        the window, the keyboard and the frame loop
    game.py       the rules - no Tkinter anywhere in it
    entities.py   ships, shots, bunkers
    renderer.py   turns a Game into canvas items
    sprites.py    the pixel art
    sound.py      synthesised effects
    config.py     every tunable number
    prefs.py      high score, saved to %APPDATA%
"""

import os
import sys

# A desktop shortcut can start the game from any working directory, so make
# sure the sibling modules are importable before anything else runs.
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from app import SpaceInvadersApp


def main():
    SpaceInvadersApp().mainloop()


if __name__ == "__main__":
    main()
