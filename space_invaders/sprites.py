"""Pixel-art sprites, built once at start-up into Tkinter PhotoImages.

Each sprite is a small bitmap written with the shading characters documented
in config.PALETTES - "." is a hole, everything else picks a colour off that
sprite's ramp, so a sprite has an outline, a lit side and a highlight instead
of being one flat silhouette.

Nearly every sprite is left-right symmetric, so most are written as their left
half and run through _mirror().  That halves the typing and makes it
impossible to draw a lopsided invader by miscounting a row.

build order matters: a Tk root window must already exist before SpriteSheet()
is constructed, because PhotoImage needs one.
"""

import tkinter as tk

import config


def _mirror(halves):
    """Expand left halves into full rows: 'ab' -> 'abba'.

    Note that anything touching the right edge of a half ends up doubled in
    the middle of the finished sprite, so eyes and other paired features have
    to sit well inside the half or they merge into one blob at the centre.
    """
    return [half + half[::-1] for half in halves]


# --------------------------------------------------------------------------
# Invaders - 18 x 12, drawn at scale 2 so they land at 36 x 24 on screen
# --------------------------------------------------------------------------

# Bottom two rows: a squat, heavy-shelled thing walking on four legs.
OCTOPUS = [
    _mirror([
        "......###",
        "....#++++",
        "..##+****",
        ".#++*****",
        "#+**o@o==",
        "#+**o@o==",
        "#+*======",
        "#+*==----",
        "##+==----",
        ".#+=.+=..",
        ".#+=.+=..",
        ".##=.#=..",
    ]),
    _mirror([
        "......###",
        "....#++++",
        "..##+****",
        ".#++*****",
        "#+**o@o==",
        "#+**o@o==",
        "#+*======",
        "#+*==----",
        "##+==----",
        "..#+=.+=.",
        ".#+=..+=.",
        "##=...#=.",
    ]),
]

# Middle two rows: wider, with antennae that sweep as it walks.
CRAB = [
    _mirror([
        "..#......",
        "..##.....",
        "...##....",
        ".#++*****",
        "#+**o@o==",
        "#+**o@o==",
        "#+*======",
        "#+*==----",
        "##+==----",
        "##+==-.##",
        "#+=..#...",
        "##...##..",
    ]),
    _mirror([
        ".........",
        "..#......",
        "...##....",
        ".#++*****",
        "#+**o@o==",
        "#+**o@o==",
        "#+*======",
        "#+*==----",
        "##+==----",
        "##+==-.##",
        "#+=...#..",
        "#=..##...",
    ]),
]

# Top row: narrow and tall, trailing a tentacle skirt.
SQUID = [
    _mirror([
        "......###",
        ".....#+++",
        "....#+***",
        "...#+****",
        "...#+o@o=",
        "...#+o@o=",
        "...#+*===",
        "...#+*=--",
        "...##+=--",
        "...#+=.##",
        "...#=..#.",
        "...##..#.",
    ]),
    _mirror([
        "......###",
        ".....#+++",
        "....#+***",
        "...#+****",
        "...#+o@o=",
        "...#+o@o=",
        "...#+*===",
        "...#+*=--",
        "...##+=--",
        "...#+=##.",
        "...#=.#..",
        "...##.#..",
    ]),
]

# --------------------------------------------------------------------------
# Player, mystery ship, shots
# --------------------------------------------------------------------------

# 20 x 12 -> 40 x 24: a hulled ship with a glass canopy and twin engines.
PLAYER = _mirror([
    ".........#",
    "........#*",
    "........#*",
    ".......#*=",
    ".......#*@",
    "......#*=@",
    ".....#*+=@",
    "...##*++==",
    ".##*++====",
    "##*++=====",
    "#*+=------",
    "##---@@---",
])

# 24 x 11 -> 48 x 22: domed saucer with a lit rim.
UFO = _mirror([
    "........####",
    "......##+***",
    ".....#*+=@@@",
    "....#*+==-==",
    "..##*+======",
    "###*++======",
    "#**+=-------",
    "#=--@--@--@-",
    ".##---------",
    ".....-######",
    "........####",
])

# 2 x 8 -> 4 x 16: a bolt that fades from white-hot nose to dim tail.
BULLET = [
    "**",
    "**",
    "++",
    "++",
    "==",
    "==",
    "--",
    "##",
]

# 4 x 9 -> 8 x 18.  Falling fire is lit from the left like everything else,
# and asymmetric, so these are written out in full rather than mirrored.
BOMBS = {
    "zigzag": [
        [".*=.", ".*=.", "*=..", "*=..", ".*=.", ".*=.", "..*=", "..*=", ".*=."],
        ["..*=", "..*=", ".*=.", ".*=.", "*=..", "*=..", ".*=.", ".*=.", "..*="],
    ],
    "dagger": [
        [".*=.", ".*=.", "**=#", ".*=.", ".*=.", "**=#", ".*=.", ".*=.", ".*=."],
        [".*=.", "**=#", ".*=.", ".*=.", "**=#", ".*=.", ".*=.", "**=#", ".*=."],
    ],
    "plunger": [
        ["****", ".*=.", ".*=.", ".*=.", "****", ".*=.", ".*=.", ".*=.", "*==#"],
        [".*=.", "****", ".*=.", ".*=.", ".*=.", "****", ".*=.", ".*=.", "*==#"],
    ],
}

# --------------------------------------------------------------------------
# Explosions - fire colours, radiating debris
# --------------------------------------------------------------------------

BOOM_INVADER = _mirror([
    "#....#....",
    ".#...#..-.",
    "..#..#.-=-",
    "...#.#-=*=",
    "....##=*++",
    "..--#=*+**",
    "-==-#=*+**",
    "..--#=*+**",
    "....##=*++",
    "...#.#-=*=",
    "..#..#.-=-",
    ".#...#..-.",
    "#....#....",
])

BOOM_PLAYER = [
    _mirror([
        "#..#...#..",
        ".#..#..#.-",
        "..#.#.#-=*",
        "#..#.#-=*+",
        ".#..##=*+*",
        "..--#=*+**",
        "-=--#=*+**",
        "..--#=*+**",
        ".#..##=*+*",
        "#..#.#-=*+",
        "..#.#.#-=*",
        ".#..#..#.-",
        "#..#...#..",
    ]),
    _mirror([
        "..#...#...",
        "#..#..#...",
        ".#..#.#.-=",
        "..#.##-=*+",
        "#..##=*+**",
        ".--#=*+***",
        "==-#=*+***",
        ".--#=*+***",
        "#..##=*+**",
        "..#.##-=*+",
        ".#..#.#.-=",
        "#..#..#...",
        "..#...#...",
    ]),
]

BOOM_UFO = _mirror([
    "#..#...#....",
    ".#..#..#.-=-",
    "..#.#.#-=*+*",
    "...##=*+****",
    "..-#=*+*****",
    "-=-#=*+*****",
    "..-#=*+*****",
    "...##=*+****",
    "..#.#.#-=*+*",
    ".#..#..#.-=-",
    "#..#...#....",
])


# --------------------------------------------------------------------------
# Turning bitmaps into images
# --------------------------------------------------------------------------

def _make_image(rows, palette, scale):
    """Paint one shaded bitmap into a transparent, scaled-up PhotoImage."""
    height = len(rows)
    width = len(rows[0])
    bad = [i for i, row in enumerate(rows) if len(row) != width]
    if bad:
        raise ValueError(f"rows {bad} are not {width} wide")

    unknown = {c for row in rows for c in row if c != "." and c not in palette}
    if unknown:
        raise ValueError(f"characters {sorted(unknown)} are not in the palette")

    image = tk.PhotoImage(width=width, height=height)
    # One bulk put() is far cheaper than painting pixel by pixel.  Holes are
    # given an arbitrary colour here and knocked out with transparency below.
    image.put(
        " ".join(
            "{" + " ".join(palette.get(c, "#000000") for c in row) + "}"
            for row in rows
        ),
        to=(0, 0),
    )
    for y, row in enumerate(rows):
        for x, char in enumerate(row):
            if char == ".":
                image.transparency_set(x, y, True)

    return image.zoom(scale) if scale > 1 else image


def _tight_size(rows, scale):
    """Screen size of the art itself, ignoring blank padding around it.

    Hit boxes use this, so a narrow sprite drawn inside a wider grid is not
    unfairly easy to hit.
    """
    columns = [x for row in rows for x, char in enumerate(row) if char != "."]
    lines = [y for y, row in enumerate(rows) if any(c != "." for c in row)]
    width = (max(columns) - min(columns) + 1) * scale
    height = (max(lines) - min(lines) + 1) * scale
    return width, height


class SpriteSheet:
    """Every PhotoImage the game draws, looked up by name.

    `scale` only affects how big the images are drawn.  size() always reports
    the *logical* size - what the sprite measures at config.PIXEL - because
    that is what the rules use for hit boxes, and a bigger window must not
    change how easy anything is to hit.

    The images are kept alive by this object; Tkinter drops any PhotoImage
    that loses its last Python reference, which shows up as blank canvas
    items rather than as an error.
    """

    def __init__(self, scale=1.0):
        self.scale = scale
        self._images = {}
        self._sizes = {}
        self._build()

    def _add(self, name, rows, palette, base=None):
        base = config.PIXEL if base is None else base
        colors = config.PALETTES[palette]
        # Zoom is integer-only, so the drawn size is the nearest whole step.
        self._images[name] = _make_image(rows, colors, max(1, round(base * self.scale)))
        self._sizes[name] = _tight_size(rows, base)

    def _build(self):
        invaders = (("squid", SQUID), ("crab", CRAB), ("octopus", OCTOPUS))
        for kind, (palette, frames) in enumerate(invaders):
            for frame, rows in enumerate(frames):
                self._add(f"invader{kind}_{frame}", rows, palette)

        self._add("player", PLAYER, "player")
        self._add("ufo", UFO, "ufo")
        self._add("bullet", BULLET, "bullet")

        for kind, frames in BOMBS.items():
            for frame, rows in enumerate(frames):
                self._add(f"bomb_{kind}_{frame}", rows, "bomb")

        self._add("boom_invader", BOOM_INVADER, "boom")
        self._add("boom_ufo", BOOM_UFO, "boom")
        for frame, rows in enumerate(BOOM_PLAYER):
            self._add(f"boom_player_{frame}", rows, "boom")

        # A half-size ship for the "lives remaining" row in the HUD.
        self._add("player_small", PLAYER, "player", base=config.PIXEL // 2)

    def image(self, name):
        return self._images[name]

    def size(self, name):
        """(width, height) of the drawn art, in screen pixels."""
        return self._sizes[name]

    def names(self):
        return sorted(self._images)
