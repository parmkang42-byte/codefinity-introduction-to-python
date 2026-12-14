"""High score and preferences.

Kept in %APPDATA%\\SpaceInvaders\\settings.json on Windows and in
~/.config/SpaceInvaders/settings.json (or $XDG_CONFIG_HOME) on Linux.

The game folder itself may sit on OneDrive or a read-only share, so nothing is
written next to the code.  Every failure here is swallowed: losing a high
score is not a reason to stop a game from starting.
"""

import json
import os

import config

APP_NAME = "SpaceInvaders"

DEFAULTS = {
    "high_score": 0,
    "difficulty": config.DEFAULT_DIFFICULTY,
    "sound": True,
    "music": True,
    "window": config.DEFAULT_WINDOW_SIZE,
}


def settings_path():
    base = (os.environ.get("APPDATA")
            or os.environ.get("XDG_CONFIG_HOME")
            or os.path.join(os.path.expanduser("~"), ".config"))
    return os.path.join(base, APP_NAME, "settings.json")


def load():
    data = dict(DEFAULTS)
    try:
        with open(settings_path(), "r", encoding="utf-8") as handle:
            stored = json.load(handle)
        if isinstance(stored, dict):
            data.update({key: stored[key] for key in DEFAULTS if key in stored})
    except (OSError, ValueError):
        pass

    # Guard against a hand-edited or truncated file.
    if not isinstance(data["high_score"], int) or data["high_score"] < 0:
        data["high_score"] = 0
    if data["difficulty"] not in config.DIFFICULTIES:
        data["difficulty"] = config.DEFAULT_DIFFICULTY
    data["sound"] = bool(data["sound"])
    data["music"] = bool(data["music"])
    if data["window"] not in config.WINDOW_SIZES:
        data["window"] = config.DEFAULT_WINDOW_SIZE
    return data


def save(data):
    path = settings_path()
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        temporary = path + ".tmp"
        with open(temporary, "w", encoding="utf-8") as handle:
            json.dump({key: data.get(key, DEFAULTS[key]) for key in DEFAULTS},
                      handle, indent=2)
        os.replace(temporary, path)   # never leave a half-written file behind
    except OSError:
        pass
