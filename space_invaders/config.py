"""Tunable constants for Space Invaders.

Everything that decides how the game looks, how fast it plays and what things
are worth lives here, so the other modules stay free of magic numbers.
"""

import sys

# --------------------------------------------------------------------------
# Fonts - Windows ships Segoe UI and Consolas; Linux (antiX) ships DejaVu.
# --------------------------------------------------------------------------

if sys.platform.startswith("win"):
    FONT_UI, FONT_MONO = "Segoe UI", "Consolas"
else:
    FONT_UI, FONT_MONO = "DejaVu Sans", "DejaVu Sans Mono"

# --------------------------------------------------------------------------
# Pixel-art scaling
# --------------------------------------------------------------------------

PIXEL = 2         # one sprite "pixel" becomes this many screen pixels
BUNKER_PIXEL = 4  # bunker cells are chunkier so erosion stays readable

# --------------------------------------------------------------------------
# Window size
# --------------------------------------------------------------------------
# Everything below is in *logical* pixels and never changes.  The renderer
# multiplies by a display scale on its way to the canvas, and sprites are
# rebuilt at a matching zoom, so making the window bigger cannot alter a hit
# box, a speed or a collision.  Each option is the sprite pixel size it draws
# at; the scale is that over PIXEL.
WINDOW_SIZES = {"Normal": 2, "Large": 3, "Huge": 4}
WINDOW_SIZE_ORDER = ["Normal", "Large", "Huge"]
DEFAULT_WINDOW_SIZE = "Normal"

# --------------------------------------------------------------------------
# Playfield geometry
# --------------------------------------------------------------------------

CANVAS_W = 780
CANVAS_H = 660

HUD_H = 44                      # top strip reserved for score / lives
FLOOR_Y = CANVAS_H - 44         # the green ground line
PLAYER_Y = FLOOR_Y - 24         # centre-y of the player ship
SIDE_MARGIN = 24                # walls that the player and fleet cannot cross

FRAME_MS = 16                   # ~60 frames per second
MAX_DT = 0.05                   # clamp dt so a stalled window can't teleport things

# --------------------------------------------------------------------------
# Colours (Catppuccin Mocha, the same family as the Tic Tac Toe board)
# --------------------------------------------------------------------------

BG = "#181825"          # window chrome behind the canvas
SPACE = "#05050c"       # the playfield itself
TEXT_COLOR = "#cdd6f4"
DIM_TEXT = "#7f849c"
ACCENT = "#f9e2af"
PANEL_BG = "#45475a"
BUTTON_BG = "#585b70"
BUTTON_ACTIVE = "#6c7086"

STAR_COLORS = ["#45475a", "#585b70", "#7f849c", "#bac2de"]

PLAYER_COLOR = "#a6e3a1"
BUNKER_COLOR = "#a6e3a1"
BULLET_COLOR = "#f9e2af"
BOMB_COLOR = "#f38ba8"
UFO_COLOR = "#fab387"
FLOOR_COLOR = "#a6e3a1"

# Invader colours by type: 0 = squid (top row), 1 = crab, 2 = octopus.
# These are the "representative" colours used for score popups and the like;
# the sprites themselves are shaded from the palettes below.
INVADER_COLORS = ["#cba6f7", "#89b4fa", "#94e2d5"]
INVADER_POINTS = [30, 20, 10]

# --------------------------------------------------------------------------
# Sprite palettes
# --------------------------------------------------------------------------
# Every bitmap in sprites.py is written with these characters, so a sprite is
# shaded rather than a flat silhouette.  The ramp assumes a light source at
# the upper left:
#
#   .  transparent      #  outline / darkest    -  shadow
#   =  base colour      +  lit                  *  highlight
#   o  socket / recess  @  glow (eyes, glass, lamps)

PALETTES = {
    "octopus": {
        "#": "#082825", "-": "#0f4f4a", "=": "#1c8078",
        "+": "#3ab9ae", "*": "#8ff2e6", "o": "#03191a", "@": "#ffe08a",
    },
    "crab": {
        "#": "#0d1636", "-": "#1c2e6b", "=": "#3557b8",
        "+": "#6f92ee", "*": "#c3d6ff", "o": "#050a20", "@": "#ffd36e",
    },
    "squid": {
        "#": "#25103a", "-": "#431f68", "=": "#7139b0",
        "+": "#a374e0", "*": "#e7d1ff", "o": "#150726", "@": "#8ef0e4",
    },
    "player": {
        "#": "#0b2410", "-": "#1b5326", "=": "#2f8a3d",
        "+": "#68c96f", "*": "#dcf7d5", "o": "#08202f", "@": "#7fd8ff",
    },
    "ufo": {
        "#": "#371b0b", "-": "#6b3715", "=": "#b8672c",
        "+": "#f0a068", "*": "#ffe3c6", "o": "#2a1206", "@": "#ffe066",
    },
    "bullet": {
        "#": "#7a5c00", "-": "#b08900", "=": "#f9e2af",
        "+": "#fff3c4", "*": "#fffdf2", "o": "#7a5c00", "@": "#fffdf2",
    },
    "bomb": {
        "#": "#59101f", "-": "#8f1c36", "=": "#f38ba8",
        "+": "#ffb3c6", "*": "#ffe4ec", "o": "#59101f", "@": "#ffe4ec",
    },
    "boom": {
        "#": "#6b2400", "-": "#b84400", "=": "#ff8c1a",
        "+": "#ffc247", "*": "#fff6d0", "o": "#6b2400", "@": "#fff6d0",
    },
}

# Bunkers are shaded top-lit too, from lightest at the crown downwards.
BUNKER_SHADES = ["#d6f7cd", "#b4ecac", "#a6e3a1", "#84c684", "#63a468", "#48804f"]

# Which invader type occupies each row, from the top down.
ROW_TYPES = [0, 1, 1, 2, 2]

BOOM_COLOR = "#f9e2af"
BOOM_PLAYER_COLOR = "#fab387"

# --------------------------------------------------------------------------
# The fleet
# --------------------------------------------------------------------------

COLUMNS = 11
ROWS = 5
COLUMN_SPACING = 48
ROW_SPACING = 42
FLEET_START_X = 150             # centre-x of the leftmost column
FLEET_START_Y = HUD_H + 70      # centre-y of the top row on level 1
FLEET_LEVEL_DROP = 20           # each level starts this much lower...
FLEET_LEVEL_DROP_MAX = 120      # ...up to this much in total

FLEET_STEP_X = 11               # horizontal pixels per march step
FLEET_STEP_Y = 18               # vertical drop when the fleet reverses

STEP_INTERVAL_MAX = 0.55        # seconds between steps with a full fleet
STEP_INTERVAL_MIN = 0.05        # ...and with a single invader left
LEVEL_SPEEDUP = 0.88            # step interval multiplier per level

INVASION_Y = PLAYER_Y - 20      # fleet reaching this line ends the game

# --------------------------------------------------------------------------
# Shots
# --------------------------------------------------------------------------

PLAYER_SPEED = 300              # pixels per second
BULLET_SPEED = 560
FIRE_COOLDOWN = 0.22            # minimum gap between shots when holding fire

BOMB_SPEED_BASE = 215
MAX_BOMBS_BASE = 3              # concurrent bombs, plus one per level

# --------------------------------------------------------------------------
# Bunkers
# --------------------------------------------------------------------------

BUNKER_COUNT = 4
BUNKER_COLS = 24
BUNKER_ROWS = 18
BUNKER_Y = PLAYER_Y - 96        # centre-y of each bunker
BLAST_RADIUS_BULLET = 2.6       # in bunker cells
BLAST_RADIUS_BOMB = 3.1

# --------------------------------------------------------------------------
# Mystery ship
# --------------------------------------------------------------------------

UFO_SPEED = 115
UFO_Y = HUD_H + 26
UFO_MIN_GAP = 17.0              # seconds between appearances
UFO_MAX_GAP = 31.0
UFO_POINTS = [50, 100, 150, 300]

# --------------------------------------------------------------------------
# Pacing and scoring
# --------------------------------------------------------------------------

READY_TIME = 1.7                # "get ready" pause at the start of a level
DYING_TIME = 1.3                # player explosion before respawning
LEVEL_CLEAR_TIME = 1.9
RESPAWN_INVULN = 1.6            # invulnerable, blinking, after respawning
BLINK_PERIOD = 0.16

EXTRA_LIFE_EVERY = 3000
MAX_LIVES = 6

# The nuke is earned: shoot this many aliens and it arms. Kills made *by* a
# nuke or a suicide bomb do not count, or it would recharge itself.
NUKE_KILLS_REQUIRED = 10
NUKE_FRACTION = 0.5         # share of the ships on screen that it claims
NUKE_FLASH_TIME = 0.45

# --------------------------------------------------------------------------
# Suicide bomb
# --------------------------------------------------------------------------
# Backspace takes the player and everything in the bottom third of the
# playfield with them - bunkers included. It costs a life, which is its
# only limit.
SUICIDE_ZONE = 0.40
SUICIDE_LINE = FLOOR_Y - (FLOOR_Y - HUD_H) * SUICIDE_ZONE
SUICIDE_FLASH_TIME = 0.65
SUICIDE_RIPPLE_TIME = 0.30
SUICIDE_SHOCKWAVES = 4
SUICIDE_SPARKS = 12
SUICIDE_FLASH_COLOR = "#ff8c1a"
ZONE_LINE_COLOR = "#2a2a3d"     # faint marker so the blast edge is readable

# The blast leaves the player's ship and washes outwards, so distant targets
# go up a moment after near ones rather than all at once.
NUKE_RIPPLE_TIME = 0.55

SHOCKWAVE_COUNT = 3
SHOCKWAVE_STAGGER = 0.11    # seconds between successive rings
SHOCKWAVE_LIFE = 0.80
SHOCKWAVE_MAX_RADIUS = 660
SHOCKWAVE_COLORS = ["#fff6d0", "#ffe08a", "#ffc247", "#ff8c1a", "#c04a00", "#6b2400"]

SPARKS_PER_KILL = 7
SPARK_SPEED = (70, 280)     # pixels per second
SPARK_LIFE = (0.35, 0.95)   # seconds
SPARK_GRAVITY = 240
SPARK_SIZE = 3
SPARK_COLORS = ["#fff6d0", "#ffe08a", "#ffc247", "#ff8c1a", "#c04a00"]

# --------------------------------------------------------------------------
# Difficulty presets
# --------------------------------------------------------------------------

DIFFICULTIES = {
    "Cadet": {
        "lives": 4,
        "max_shots": 3,
        "bomb_rate": 0.75,      # higher fires more often
        "bomb_speed": 180,
        "fleet_speed": 0.90,    # higher marches faster
    },
    "Pilot": {
        "lives": 3,
        "max_shots": 2,
        "bomb_rate": 1.00,
        "bomb_speed": 215,
        "fleet_speed": 1.00,
    },
    "Classic": {
        "lives": 3,
        "max_shots": 1,         # one shot on screen at a time, like 1978
        "bomb_rate": 1.30,
        "bomb_speed": 255,
        "fleet_speed": 1.14,
    },
}

DIFFICULTY_ORDER = ["Cadet", "Pilot", "Classic"]
DEFAULT_DIFFICULTY = "Pilot"
