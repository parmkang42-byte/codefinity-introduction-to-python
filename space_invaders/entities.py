"""The things that live in the playfield.

These classes hold position and state only - they never touch Tkinter.  Sizes
are handed in from the sprite sheet so a hit box always matches the art that
is actually drawn.  Positions are centres, which is what Canvas.create_image
expects.
"""

import math
import random

import config


class Entity:
    """Anything with a centre, a size and a sprite name."""

    def __init__(self, x, y, width, height):
        self.x = float(x)
        self.y = float(y)
        self.width = width
        self.height = height
        self.alive = True

    @property
    def left(self):
        return self.x - self.width / 2

    @property
    def right(self):
        return self.x + self.width / 2

    @property
    def top(self):
        return self.y - self.height / 2

    @property
    def bottom(self):
        return self.y + self.height / 2

    def rect(self):
        return (self.left, self.top, self.right, self.bottom)

    def hits(self, other):
        return (
            self.left < other.right
            and self.right > other.left
            and self.top < other.bottom
            and self.bottom > other.top
        )

    def sprite_name(self):
        raise NotImplementedError


class Player(Entity):
    def __init__(self, x, y, size):
        super().__init__(x, y, *size)
        self.invulnerable = 0.0

    def update(self, dt, direction):
        if self.invulnerable > 0:
            self.invulnerable = max(0.0, self.invulnerable - dt)

        self.x += direction * config.PLAYER_SPEED * dt
        half = self.width / 2
        self.x = max(config.SIDE_MARGIN + half,
                     min(config.CANVAS_W - config.SIDE_MARGIN - half, self.x))

    @property
    def visible(self):
        """Blink while invulnerable so a fresh life is obvious."""
        if self.invulnerable <= 0:
            return True
        return int(self.invulnerable / config.BLINK_PERIOD) % 2 == 0

    def sprite_name(self):
        return "player"


class Invader(Entity):
    def __init__(self, kind, row, column, x, y, size):
        super().__init__(x, y, *size)
        self.kind = kind
        self.row = row
        self.column = column
        self.frame = 0

    @property
    def points(self):
        return config.INVADER_POINTS[self.kind]

    def sprite_name(self):
        return f"invader{self.kind}_{self.frame}"


class Bullet(Entity):
    """A player shot, travelling straight up."""

    def __init__(self, x, y, size):
        super().__init__(x, y, *size)

    def update(self, dt):
        self.y -= config.BULLET_SPEED * dt
        if self.bottom < config.HUD_H:
            self.alive = False

    def sprite_name(self):
        return "bullet"


class Bomb(Entity):
    """An invader shot, travelling straight down."""

    KINDS = ("zigzag", "dagger", "plunger")

    def __init__(self, x, y, size, speed):
        super().__init__(x, y, *size)
        self.kind = random.choice(self.KINDS)
        self.speed = speed
        self.frame = 0
        self._animation = 0.0

    def update(self, dt):
        self.y += self.speed * dt
        self._animation += dt
        if self._animation >= 0.08:
            self._animation = 0.0
            self.frame ^= 1
        if self.top > config.FLOOR_Y:
            self.alive = False

    def sprite_name(self):
        return f"bomb_{self.kind}_{self.frame}"


class Ufo(Entity):
    def __init__(self, x, y, size, direction):
        super().__init__(x, y, *size)
        self.direction = direction
        self.points = random.choice(config.UFO_POINTS)

    def update(self, dt):
        self.x += self.direction * config.UFO_SPEED * dt
        if self.right < -20 or self.left > config.CANVAS_W + 20:
            self.alive = False

    def sprite_name(self):
        return "ufo"


class Explosion(Entity):
    """A short-lived burst left behind by something that died."""

    LIFETIMES = {"invader": 0.32, "player": config.DYING_TIME, "ufo": 0.55}

    def __init__(self, x, y, kind):
        super().__init__(x, y, 0, 0)
        self.kind = kind
        self.remaining = self.LIFETIMES[kind]

    def update(self, dt):
        self.remaining -= dt
        if self.remaining <= 0:
            self.alive = False

    def sprite_name(self):
        if self.kind == "player":
            # Flicker between the two debris frames while it burns.
            return f"boom_player_{int(self.remaining / 0.1) % 2}"
        return f"boom_{self.kind}"


class Spark:
    """A speck of burning debris thrown out by a nuke kill."""

    def __init__(self, x, y, vx, vy, life):
        self.x = float(x)
        self.y = float(y)
        self.vx = vx
        self.vy = vy
        self.life = life
        self.max_life = life
        self.alive = True

    def update(self, dt):
        self.x += self.vx * dt
        self.y += self.vy * dt
        self.vy += config.SPARK_GRAVITY * dt
        self.life -= dt
        if self.life <= 0 or self.y > config.FLOOR_Y or not 0 < self.x < config.CANVAS_W:
            self.alive = False

    @property
    def color(self):
        """Cools from white-hot to ember as it burns down."""
        spent = 1.0 - max(0.0, self.life / self.max_life)
        palette = config.SPARK_COLORS
        return palette[min(int(spent * len(palette)), len(palette) - 1)]


class Shockwave:
    """An expanding ring of blast front, drawn as a fading circle."""

    def __init__(self, x, y, delay=0.0):
        self.x = float(x)
        self.y = float(y)
        self.delay = delay
        self.age = 0.0
        self.alive = True

    def update(self, dt):
        if self.delay > 0:
            self.delay -= dt
            return
        self.age += dt
        if self.age >= config.SHOCKWAVE_LIFE:
            self.alive = False

    @property
    def started(self):
        return self.delay <= 0

    @property
    def fraction(self):
        return min(1.0, self.age / config.SHOCKWAVE_LIFE)

    @property
    def radius(self):
        # Ease out, so it bursts away fast and then coasts.
        return config.SHOCKWAVE_MAX_RADIUS * (1 - (1 - self.fraction) ** 2)

    @property
    def color(self):
        palette = config.SHOCKWAVE_COLORS
        return palette[min(int(self.fraction * len(palette)), len(palette) - 1)]

    @property
    def width(self):
        return max(1, int(9 * (1 - self.fraction)))


class ScorePopup:
    """The point value that floats up where a mystery ship was hit."""

    def __init__(self, x, y, text, color):
        self.x = float(x)
        self.y = float(y)
        self.text = text
        self.color = color
        self.remaining = 1.0
        self.alive = True

    def update(self, dt):
        self.y -= 18 * dt
        self.remaining -= dt
        if self.remaining <= 0:
            self.alive = False


# --------------------------------------------------------------------------
# Bunkers
# --------------------------------------------------------------------------

def bunker_bitmap():
    """The classic bunker: square, bevelled shoulders, an arch underneath."""
    width, height = config.BUNKER_COLS, config.BUNKER_ROWS
    arch_height = 7
    centre = (width - 1) / 2
    rows = []
    for y in range(height):
        line = []
        for x in range(width):
            solid = True
            if y < 5 and (x < 5 - y or x >= width - (5 - y)):
                solid = False           # bevel the top corners
            if y >= height - arch_height:
                depth = y - (height - arch_height)
                if abs(x - centre) < 4 + depth // 2:
                    solid = False       # carve the arch, widening downwards
            line.append(solid)
        rows.append(line)
    return rows


class Bunker:
    """A shield that erodes cell by cell as it soaks up fire.

    The cell grid here is the truth; the renderer mirrors it into a PhotoImage
    and only repaints the cells listed in `damaged`.
    """

    def __init__(self, x, y):
        self.cells = bunker_bitmap()
        self.rows = len(self.cells)
        self.columns = len(self.cells[0])
        self.width = self.columns * config.BUNKER_PIXEL
        self.height = self.rows * config.BUNKER_PIXEL
        self.x = float(x)
        self.y = float(y)
        self.left = self.x - self.width / 2
        self.top = self.y - self.height / 2
        self.right = self.left + self.width
        self.bottom = self.top + self.height
        self.damaged = []   # cells destroyed since the renderer last looked

    def _cell_at(self, px, py):
        return (int((px - self.left) // config.BUNKER_PIXEL),
                int((py - self.top) // config.BUNKER_PIXEL))

    def find_hit(self, rect, from_below):
        """First solid cell overlapping `rect`, or None.

        A shot coming up from the player should chew through the underside
        first, so the scan runs bottom-up in that case.
        """
        x1, y1, x2, y2 = rect
        if x2 < self.left or x1 > self.right or y2 < self.top or y1 > self.bottom:
            return None

        cx1, cy1 = self._cell_at(x1, y1)
        cx2, cy2 = self._cell_at(x2, y2)
        cx1 = max(0, cx1)
        cy1 = max(0, cy1)
        cx2 = min(self.columns - 1, cx2)
        cy2 = min(self.rows - 1, cy2)

        rows = range(cy2, cy1 - 1, -1) if from_below else range(cy1, cy2 + 1)
        for cy in rows:
            for cx in range(cx1, cx2 + 1):
                if self.cells[cy][cx]:
                    return (cx, cy)
        return None

    def blast(self, cell, radius):
        """Knock out a rough circle of cells around an impact."""
        cx, cy = cell
        reach = int(math.ceil(radius))
        for dy in range(-reach, reach + 1):
            for dx in range(-reach, reach + 1):
                x, y = cx + dx, cy + dy
                if not (0 <= x < self.columns and 0 <= y < self.rows):
                    continue
                if not self.cells[y][x]:
                    continue
                # Ragged edge: cells near the rim survive about half the time.
                distance = math.hypot(dx, dy)
                if distance > radius or (distance > radius - 1 and random.random() < 0.45):
                    continue
                self.cells[y][x] = False
                self.damaged.append((x, y))

    def flatten_below(self, y_line):
        """Erase every cell below a line - a suicide bomb takes its own cover."""
        for cy in range(self.rows):
            cell_top = self.top + cy * config.BUNKER_PIXEL
            if cell_top < y_line:
                continue
            for cx in range(self.columns):
                if self.cells[cy][cx]:
                    self.cells[cy][cx] = False
                    self.damaged.append((cx, cy))

    def flatten_above(self, y_line):
        """Erase every cell above a line - used when the fleet marches through."""
        for cy in range(self.rows):
            cell_bottom = self.top + (cy + 1) * config.BUNKER_PIXEL
            if cell_bottom > y_line:
                continue
            for cx in range(self.columns):
                if self.cells[cy][cx]:
                    self.cells[cy][cx] = False
                    self.damaged.append((cx, cy))
