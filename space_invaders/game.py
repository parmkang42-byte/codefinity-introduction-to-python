"""The rules of Space Invaders: one Game object owns the whole world.

Nothing in here knows about Tkinter.  The app drives it with update(dt) and
reads the result; sound effects come out through take_events().  Keeping it
this way means the rules can be exercised without opening a window.
"""

import math
import random

import config
from entities import (Bomb, Bullet, Bunker, Explosion, Invader, Player, ScorePopup,
                      Shockwave, Spark, Ufo)


class State:
    TITLE = "title"
    READY = "ready"
    PLAYING = "playing"
    DYING = "dying"
    LEVEL_CLEAR = "level_clear"
    GAME_OVER = "game_over"


class Game:
    def __init__(self, sizes, difficulty=config.DEFAULT_DIFFICULTY):
        self.sizes = sizes                  # name -> (width, height), from the sprite sheet
        self.difficulty = difficulty
        self.settings = config.DIFFICULTIES[difficulty]

        self.state = State.TITLE
        self.timer = 0.0
        self.events = []

        self.score = 0
        self.high_score = 0
        self.level = 1
        self.lives = self.settings["lives"]
        self.next_extra_life = config.EXTRA_LIFE_EVERY
        self.kills_since_nuke = 0   # shot kills banked towards the next nuke

        self.direction = 0
        self.firing = False
        self.fire_cooldown = 0.0

        self.player = None
        self.invaders = []
        self.bunkers = []
        self.bullets = []
        self.bombs = []
        self.explosions = []
        self.popups = []
        self.ufo = None

        self._reset_world()

    # -- set-up -----------------------------------------------------------

    def _reset_world(self):
        self.player = Player(config.CANVAS_W / 2, config.PLAYER_Y, self.sizes("player"))
        self.invaders = []
        self.bunkers = []
        self.bullets = []
        self.bombs = []
        self.explosions = []
        self.popups = []
        self.ufo = None
        self.fleet_direction = 1
        self.step_timer = 0.0
        self.bomb_timer = 1.5
        self.ufo_timer = random.uniform(config.UFO_MIN_GAP, config.UFO_MAX_GAP)
        self.total_invaders = 1
        self.flash = 0.0            # white-out left over from a blast
        self.flash_max = config.NUKE_FLASH_TIME
        self.flash_top = config.HUD_H
        self.flash_color = config.ACCENT
        self.sparks = []
        self.shockwaves = []
        self.pending_nuke = []      # [seconds_left, target] queued by the blast

    def new_game(self, difficulty=None):
        if difficulty:
            self.difficulty = difficulty
            self.settings = config.DIFFICULTIES[difficulty]
        self.score = 0
        self.level = 1
        self.lives = self.settings["lives"]
        self.next_extra_life = config.EXTRA_LIFE_EVERY
        self.kills_since_nuke = 0
        self._start_level(1)

    def _start_level(self, level):
        self.level = level
        self._reset_world()

        drop = min((level - 1) * config.FLEET_LEVEL_DROP, config.FLEET_LEVEL_DROP_MAX)
        top = config.FLEET_START_Y + drop
        for row in range(config.ROWS):
            kind = config.ROW_TYPES[row]
            size = self.sizes(f"invader{kind}_0")
            for column in range(config.COLUMNS):
                self.invaders.append(Invader(
                    kind, row, column,
                    config.FLEET_START_X + column * config.COLUMN_SPACING,
                    top + row * config.ROW_SPACING,
                    size,
                ))
        self.total_invaders = len(self.invaders)

        spacing = config.CANVAS_W / config.BUNKER_COUNT
        for i in range(config.BUNKER_COUNT):
            self.bunkers.append(Bunker(spacing * (i + 0.5), config.BUNKER_Y))

        self.step_timer = self._step_interval()
        self.state = State.READY
        self.timer = config.READY_TIME

    # -- input ------------------------------------------------------------

    def set_direction(self, direction):
        self.direction = direction

    def set_firing(self, firing):
        self.firing = firing
        if not firing:
            self.fire_cooldown = 0.0   # tapping fire should never feel laggy

    def take_events(self):
        events, self.events = self.events, []
        return events

    # -- pacing helpers ---------------------------------------------------

    @property
    def alive_invaders(self):
        return [invader for invader in self.invaders if invader.alive]

    def _step_interval(self):
        """The fleet marches faster as its numbers thin out."""
        remaining = len(self.alive_invaders)
        fraction = remaining / self.total_invaders if self.total_invaders else 0
        interval = (config.STEP_INTERVAL_MIN
                    + (config.STEP_INTERVAL_MAX - config.STEP_INTERVAL_MIN) * fraction)
        interval *= config.LEVEL_SPEEDUP ** (self.level - 1)
        interval /= self.settings["fleet_speed"]
        return max(config.STEP_INTERVAL_MIN, interval)

    def _bomb_interval(self):
        remaining = len(self.alive_invaders)
        fraction = remaining / self.total_invaders if self.total_invaders else 0
        gap = random.uniform(0.5, 1.6) / self.settings["bomb_rate"]
        gap /= 1 + 0.12 * (self.level - 1)
        # A thin fleet fires less often overall, but each survivor tries harder.
        return max(0.16, gap * (0.55 + 0.45 * fraction))

    def _award(self, points):
        self.score += points
        if self.score >= self.next_extra_life and self.lives < config.MAX_LIVES:
            self.lives += 1
            self.next_extra_life += config.EXTRA_LIFE_EVERY
            self.events.append("extra_life")
        self.high_score = max(self.high_score, self.score)

    # -- the main step ----------------------------------------------------

    def update(self, dt):
        if self.state in (State.TITLE, State.GAME_OVER):
            return

        if self.state == State.READY:
            self.timer -= dt
            if self.timer <= 0:
                self.state = State.PLAYING
            return

        if self.state == State.DYING:
            self._update_transients(dt)
            self.timer -= dt
            if self.timer <= 0:
                self._after_death()
            return

        if self.state == State.LEVEL_CLEAR:
            self._update_transients(dt)
            self.timer -= dt
            if self.timer <= 0:
                self._start_level(self.level + 1)
            return

        self._update_playing(dt)

    def _update_transients(self, dt):
        if self.flash > 0:
            self.flash = max(0.0, self.flash - dt)

        # Queued nuke kills live here rather than in _update_playing so the
        # blast keeps rolling even if the wave clears part way through it.
        if self.pending_nuke:
            still_waiting = []
            for entry in self.pending_nuke:
                entry[0] -= dt
                if entry[0] <= 0:
                    self._detonate(entry[1])
                else:
                    still_waiting.append(entry)
            self.pending_nuke = still_waiting

        for spark in self.sparks:
            spark.update(dt)
        for wave in self.shockwaves:
            wave.update(dt)
        for explosion in self.explosions:
            explosion.update(dt)
        for popup in self.popups:
            popup.update(dt)
        self.sparks = [s for s in self.sparks if s.alive]
        self.shockwaves = [w for w in self.shockwaves if w.alive]
        self.explosions = [e for e in self.explosions if e.alive]
        self.popups = [p for p in self.popups if p.alive]

    def _update_playing(self, dt):
        self.player.update(dt, self.direction)

        self.fire_cooldown = max(0.0, self.fire_cooldown - dt)
        if self.firing:
            self._try_fire()

        for bullet in self.bullets:
            bullet.update(dt)
        for bomb in self.bombs:
            bomb.update(dt)

        self._update_fleet(dt)
        self._update_bombing(dt)
        self._update_ufo(dt)
        self._update_transients(dt)

        self._collide_bullets()
        self._collide_bombs()

        self.bullets = [b for b in self.bullets if b.alive]
        self.bombs = [b for b in self.bombs if b.alive]

        if not self.alive_invaders:
            self.state = State.LEVEL_CLEAR
            self.timer = config.LEVEL_CLEAR_TIME
            self.events.append("level")

    # -- firing -----------------------------------------------------------

    def _try_fire(self):
        if self.fire_cooldown > 0:
            return
        if len(self.bullets) >= self.settings["max_shots"]:
            return
        size = self.sizes("bullet")
        self.bullets.append(Bullet(self.player.x, self.player.top - size[1] / 2, size))
        self.fire_cooldown = config.FIRE_COOLDOWN
        self.events.append("shoot")

    # -- the nuke ---------------------------------------------------------

    @property
    def nuke_ready(self):
        return self.kills_since_nuke >= config.NUKE_KILLS_REQUIRED

    @property
    def nuke_kills_left(self):
        return max(0, config.NUKE_KILLS_REQUIRED - self.kills_since_nuke)

    def _queue_blast(self, targets, origin_x, origin_y, ripple):
        """Queue ships to go up in order of distance from a blast origin.

        Measuring the spread across the targets themselves rather than from
        the origin matters: everything is far from the ship, so scaling from
        zero would stall the blast before its first kill and read as a misfire.
        """
        ranges = [math.hypot(t.x - origin_x, t.y - origin_y) for t in targets]
        nearest = min(ranges)
        spread = max(1.0, max(ranges) - nearest)
        for target, distance in zip(targets, ranges):
            reach = (distance - nearest) / spread
            self.pending_nuke.append([reach * ripple, target])

    def _start_flash(self, duration, top, color):
        self.flash = duration
        self.flash_max = duration
        self.flash_top = top
        self.flash_color = color

    def fire_nuke(self):
        """Claim a random share of the alien ships. False if it wasn't armed.

        The blast leaves the player's ship, so targets are queued to go up in
        order of distance rather than all in the same frame - that ripple is
        what makes it read as one shockwave rolling up the screen.

        Points are awarded exactly as if each ship had been shot; the cost of
        the nuke is the wait, not the score.
        """
        if self.state != State.PLAYING or not self.nuke_ready:
            return False

        targets = list(self.alive_invaders)
        if self.ufo is not None:
            targets.append(self.ufo)
        if not targets:
            return False

        # Round up, so a nuke with one ship left is never wasted.
        share = min(len(targets), math.ceil(len(targets) * config.NUKE_FRACTION))
        doomed = random.sample(targets, share)

        origin_x, origin_y = self.player.x, self.player.y
        self._queue_blast(doomed, origin_x, origin_y, config.NUKE_RIPPLE_TIME)

        for ring in range(config.SHOCKWAVE_COUNT):
            self.shockwaves.append(
                Shockwave(origin_x, origin_y, ring * config.SHOCKWAVE_STAGGER))

        self.bombs = []             # the blast front sweeps falling fire away too
        self._start_flash(config.NUKE_FLASH_TIME, config.HUD_H, config.ACCENT)
        self.kills_since_nuke = 0
        self.events.append("nuke")
        return True

    # -- the suicide bomb -------------------------------------------------

    def fire_suicide(self):
        """Take the player and everything in the bottom third with them.

        Bunkers in the zone go too - it is a last resort for when the fleet
        has closed in, not a free clear.
        """
        if self.state != State.PLAYING:
            return False

        line = config.SUICIDE_LINE
        caught = [inv for inv in self.alive_invaders if inv.bottom >= line]
        if self.ufo is not None and self.ufo.bottom >= line:
            caught.append(self.ufo)

        origin_x, origin_y = self.player.x, self.player.y
        if caught:
            self._queue_blast(caught, origin_x, origin_y, config.SUICIDE_RIPPLE_TIME)

        # Falling fire inside the zone is swept away; anything above survives.
        self.bombs = [bomb for bomb in self.bombs if bomb.bottom < line]
        for bunker in self.bunkers:
            bunker.flatten_below(line)

        for ring in range(config.SUICIDE_SHOCKWAVES):
            self.shockwaves.append(
                Shockwave(origin_x, origin_y, ring * config.SHOCKWAVE_STAGGER))
        for _ in range(3):
            self._spawn_sparks(origin_x, origin_y, config.SUICIDE_SPARKS)

        self._start_flash(config.SUICIDE_FLASH_TIME, line, config.SUICIDE_FLASH_COLOR)
        self.events.append("suicide")
        self._kill_player(silent=True)   # the bomb already has its own sound
        return True

    def _detonate(self, target):
        """Blow up one ship that the blast front has just reached."""
        if isinstance(target, Ufo):
            if target is not self.ufo:
                return          # it flew off or was shot before the wave arrived
            self._award(target.points)
            self.explosions.append(Explosion(target.x, target.y, "ufo"))
            self.popups.append(
                ScorePopup(target.x, target.y, str(target.points), config.UFO_COLOR))
            self._spawn_sparks(target.x, target.y)
            self.ufo = None
            self.events.append("ufo_die")
            return

        if not target.alive:
            return              # the player got there first
        target.alive = False
        self._award(target.points)
        self.explosions.append(Explosion(target.x, target.y, "invader"))
        self._spawn_sparks(target.x, target.y)
        self.events.append("invader_die")

    def _spawn_sparks(self, x, y, count=None):
        for _ in range(count or config.SPARKS_PER_KILL):
            angle = random.uniform(0, 2 * math.pi)
            speed = random.uniform(*config.SPARK_SPEED)
            self.sparks.append(Spark(
                x, y,
                math.cos(angle) * speed,
                math.sin(angle) * speed,
                random.uniform(*config.SPARK_LIFE),
            ))

    # -- the fleet --------------------------------------------------------

    def _update_fleet(self, dt):
        self.step_timer -= dt
        if self.step_timer > 0:
            return
        self.step_timer += self._step_interval()

        live = self.alive_invaders
        if not live:
            return

        step = config.FLEET_STEP_X * self.fleet_direction
        leftmost = min(invader.left for invader in live)
        rightmost = max(invader.right for invader in live)

        if (leftmost + step < config.SIDE_MARGIN
                or rightmost + step > config.CANVAS_W - config.SIDE_MARGIN):
            # Turning costs the fleet a row of altitude.
            for invader in live:
                invader.y += config.FLEET_STEP_Y
            self.fleet_direction *= -1
        else:
            for invader in live:
                invader.x += step

        for invader in live:
            invader.frame ^= 1
        self.events.append("step")

        # Anything the fleet marches over is scraped away.
        lowest = max(invader.bottom for invader in live)
        for bunker in self.bunkers:
            if lowest > bunker.top:
                bunker.flatten_above(lowest)

        if lowest >= config.INVASION_Y:
            self._game_over()

    # -- invader fire -----------------------------------------------------

    def _update_bombing(self, dt):
        self.bomb_timer -= dt
        if self.bomb_timer > 0:
            return
        self.bomb_timer = self._bomb_interval()

        if len(self.bombs) >= config.MAX_BOMBS_BASE + self.level:
            return

        shooter = self._pick_bomber()
        if shooter is None:
            return
        size = self.sizes("bomb_zigzag_0")
        speed = self.settings["bomb_speed"] + 8 * (self.level - 1)
        self.bombs.append(Bomb(shooter.x, shooter.bottom + size[1] / 2, size, speed))

    def _pick_bomber(self):
        """Only the invader at the front of a column can drop a bomb."""
        front = {}
        for invader in self.alive_invaders:
            current = front.get(invader.column)
            if current is None or invader.y > current.y:
                front[invader.column] = invader
        if not front:
            return None
        return random.choice(list(front.values()))

    # -- mystery ship -----------------------------------------------------

    def _update_ufo(self, dt):
        if self.ufo is not None:
            self.ufo.update(dt)
            if not self.ufo.alive:
                self.ufo = None
            return

        self.ufo_timer -= dt
        if self.ufo_timer > 0:
            return
        self.ufo_timer = random.uniform(config.UFO_MIN_GAP, config.UFO_MAX_GAP)

        # The original holds the mystery ship back once the fleet is nearly gone.
        if len(self.alive_invaders) <= 8:
            return

        size = self.sizes("ufo")
        direction = random.choice((-1, 1))
        start = -size[0] if direction > 0 else config.CANVAS_W + size[0]
        self.ufo = Ufo(start, config.UFO_Y, size, direction)
        self.events.append("ufo")

    # -- collisions -------------------------------------------------------

    def _collide_bullets(self):
        for bullet in self.bullets:
            if not bullet.alive:
                continue

            # Shooting a bomb out of the air is always allowed - it feels good.
            for bomb in self.bombs:
                if bomb.alive and bullet.hits(bomb):
                    bomb.alive = False
                    bullet.alive = False
                    self.explosions.append(Explosion(bomb.x, bomb.y, "invader"))
                    break
            if not bullet.alive:
                continue

            if self.ufo is not None and bullet.hits(self.ufo):
                bullet.alive = False
                self.kills_since_nuke += 1
                self._award(self.ufo.points)
                self.explosions.append(Explosion(self.ufo.x, self.ufo.y, "ufo"))
                self.popups.append(
                    ScorePopup(self.ufo.x, self.ufo.y, str(self.ufo.points), config.UFO_COLOR))
                self.ufo = None
                self.events.append("ufo_die")
                continue

            hit = False
            for invader in self.invaders:
                if invader.alive and bullet.hits(invader):
                    invader.alive = False
                    bullet.alive = False
                    self.kills_since_nuke += 1
                    self._award(invader.points)
                    self.explosions.append(Explosion(invader.x, invader.y, "invader"))
                    self.events.append("invader_die")
                    hit = True
                    break
            if hit:
                continue

            self._hit_bunkers(bullet, from_below=True, radius=config.BLAST_RADIUS_BULLET)

    def _collide_bombs(self):
        for bomb in self.bombs:
            if not bomb.alive:
                continue

            if (self.player.invulnerable <= 0
                    and self.state == State.PLAYING
                    and bomb.hits(self.player)):
                bomb.alive = False
                self._kill_player()
                return

            self._hit_bunkers(bomb, from_below=False, radius=config.BLAST_RADIUS_BOMB)

    def _hit_bunkers(self, shot, from_below, radius):
        for bunker in self.bunkers:
            cell = bunker.find_hit(shot.rect(), from_below)
            if cell is not None:
                bunker.blast(cell, radius)
                shot.alive = False
                self.events.append("bunker_hit")
                return

    # -- losing -----------------------------------------------------------

    def _kill_player(self, silent=False):
        self.explosions.append(Explosion(self.player.x, self.player.y, "player"))
        self.bombs = []
        self.bullets = []
        self.state = State.DYING
        self.timer = config.DYING_TIME
        if not silent:
            self.events.append("player_die")

    def _after_death(self):
        self.lives -= 1
        if self.lives <= 0:
            self._game_over()
            return
        self.player = Player(config.CANVAS_W / 2, config.PLAYER_Y, self.sizes("player"))
        self.player.invulnerable = config.RESPAWN_INVULN
        self.fire_cooldown = 0.0
        self.state = State.PLAYING

    def _game_over(self):
        self.lives = 0
        self.state = State.GAME_OVER
        self.high_score = max(self.high_score, self.score)

    # -- for the renderer -------------------------------------------------

    def drawables(self):
        """Everything with a sprite, roughly back to front."""
        items = list(self.explosions)
        items.extend(self.alive_invaders)
        if self.ufo is not None:
            items.append(self.ufo)
        items.extend(b for b in self.bullets if b.alive)
        items.extend(b for b in self.bombs if b.alive)
        showing_ship = (State.PLAYING, State.READY, State.LEVEL_CLEAR)
        if self.state in showing_ship and self.player.visible:
            items.append(self.player)
        return items
