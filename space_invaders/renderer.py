"""Draws a Game onto a Tkinter Canvas.

Canvas items are expensive to create and cheap to move, so this keeps one item
per live object and only creates or deletes when the world actually changes.
Bunkers are the one special case: each is a single image whose pixels are
knocked out as it erodes, rather than hundreds of little rectangles.

The Game works entirely in logical pixels.  This is the only place that knows
about the display scale: every coordinate is multiplied by it on the way to
the canvas, and the sprite sheet is built at a matching zoom.  That is what
lets the window grow without touching a single rule.
"""

import random
import tkinter as tk

import config
from game import State


class Renderer:
    def __init__(self, canvas, sprites, scale=1.0):
        self.canvas = canvas
        self.sprites = sprites
        self.s = scale
        self.bunker_zoom = max(1, round(config.BUNKER_PIXEL * scale))

        self.font_small = self._font(11)
        self.font_hud = self._font(15)
        self.font_mid = self._font(16)
        self.font_big = self._font(30)

        self._items = {}          # entity -> canvas item id
        self._names = {}          # entity -> sprite name currently shown
        self._popups = {}         # ScorePopup -> canvas item id
        self._bunker_images = {}  # Bunker -> PhotoImage
        self._bunker_items = {}   # Bunker -> canvas item id
        self._life_items = []
        self._overlay_key = None
        self._flash_item = None
        self._spark_items = {}    # Spark -> (canvas item, colour last set)
        self._wave_items = {}     # Shockwave -> canvas item

        self._draw_background()
        self._build_hud()

    def _font(self, size, weight="bold"):
        return (config.FONT_MONO, max(7, round(size * self.s)), weight)

    # -- static scenery ---------------------------------------------------

    def _draw_background(self):
        s = self.s
        self.canvas.create_rectangle(
            0, 0, config.CANVAS_W * s, config.CANVAS_H * s,
            fill=config.SPACE, width=0,
        )
        rng = random.Random(7)   # fixed seed: the same sky every session
        for _ in range(110):
            x = rng.randint(2, config.CANVAS_W - 2) * s
            y = rng.randint(config.HUD_H + 4, config.FLOOR_Y - 4) * s
            size = rng.choice((1, 1, 1, 2)) * s
            self.canvas.create_rectangle(
                x, y, x + size, y + size,
                fill=rng.choice(config.STAR_COLORS), width=0,
            )
        # Faint marker for the top of the suicide-bomb zone, so the player can
        # judge what a Backspace would actually take with them.
        self.canvas.create_line(
            0, config.SUICIDE_LINE * s, config.CANVAS_W * s, config.SUICIDE_LINE * s,
            fill=config.ZONE_LINE_COLOR, width=1, dash=(3, 9),
        )
        self.canvas.create_line(
            0, config.FLOOR_Y * s, config.CANVAS_W * s, config.FLOOR_Y * s,
            fill=config.FLOOR_COLOR, width=max(1, round(2 * s)),
        )

    def _build_hud(self):
        s = self.s
        mid = config.CANVAS_W * s / 2
        right = (config.CANVAS_W - 24) * s
        under = (config.FLOOR_Y + 20) * s

        # Blast rings are circles centred on the ship, so they run past the
        # floor and into the score strips.  These two panels are tagged "hud",
        # which is raised above the effects, and are created before the text
        # so they sit behind it - together that keeps the strips clean.
        for top, bottom in ((0, config.HUD_H), (config.FLOOR_Y + 1, config.CANVAS_H)):
            self.canvas.create_rectangle(
                0, top * s, config.CANVAS_W * s, bottom * s,
                fill=config.SPACE, width=0, tags="hud",
            )

        self.canvas.create_text(
            24 * s, 14 * s, text="SCORE", anchor="nw",
            font=self.font_small, fill=config.DIM_TEXT, tags="hud",
        )
        self.score_text = self.canvas.create_text(
            24 * s, 28 * s, text="0", anchor="nw",
            font=self.font_hud, fill=config.TEXT_COLOR, tags="hud",
        )
        self.canvas.create_text(
            mid, 14 * s, text="HI-SCORE", anchor="n",
            font=self.font_small, fill=config.DIM_TEXT, tags="hud",
        )
        self.high_text = self.canvas.create_text(
            mid, 28 * s, text="0", anchor="n",
            font=self.font_hud, fill=config.ACCENT, tags="hud",
        )
        self.canvas.create_text(
            right, 14 * s, text="WAVE", anchor="ne",
            font=self.font_small, fill=config.DIM_TEXT, tags="hud",
        )
        self.level_text = self.canvas.create_text(
            right, 28 * s, text="1", anchor="ne",
            font=self.font_hud, fill=config.TEXT_COLOR, tags="hud",
        )
        # Remaining lives sit under the floor line, as on the original cabinet.
        self.lives_text = self.canvas.create_text(
            24 * s, under, text="", anchor="w",
            font=self.font_hud, fill=config.TEXT_COLOR, tags="hud",
        )
        self.mode_text = self.canvas.create_text(
            right, under, text="", anchor="e",
            font=self.font_small, fill=config.DIM_TEXT, tags="hud",
        )
        self.nuke_text = self.canvas.create_text(
            mid, under, text="", anchor="center",
            font=self.font_small, fill=config.ACCENT, tags="hud",
        )

    # -- per-frame --------------------------------------------------------

    def draw(self, game, paused=False):
        created = self._sync_bunkers(game.bunkers)
        created |= self._sync_sprites(game)
        created |= self._sync_popups(game)
        created |= self._sync_flash(game)
        created |= self._sync_shockwaves(game)
        created |= self._sync_sparks(game)
        self._draw_hud(game)
        if self._draw_overlay(game, paused) or created:
            self.canvas.tag_raise("flash")
            self.canvas.tag_raise("fx")
            self.canvas.tag_raise("hud")
            self.canvas.tag_raise("overlay")

    def _sync_shockwaves(self, game):
        """Expanding blast rings from a nuke."""
        s = self.s
        wanted = set(game.shockwaves)
        created = False
        for wave in list(self._wave_items):
            if wave not in wanted:
                self.canvas.delete(self._wave_items.pop(wave))

        for wave in game.shockwaves:
            if not wave.started:
                continue          # still queued behind the ring in front of it
            radius = wave.radius
            box = ((wave.x - radius) * s, (wave.y - radius) * s,
                   (wave.x + radius) * s, (wave.y + radius) * s)
            width = max(1, round(wave.width * s))
            item = self._wave_items.get(wave)
            if item is None:
                self._wave_items[wave] = self.canvas.create_oval(
                    *box, outline=wave.color, width=width, fill="", tags="fx",
                )
                created = True
            else:
                self.canvas.coords(item, *box)
                self.canvas.itemconfigure(item, outline=wave.color, width=width)
        return created

    def _sync_sparks(self, game):
        """Burning debris thrown out by each nuke kill."""
        s = self.s
        wanted = set(game.sparks)
        created = False
        for spark in list(self._spark_items):
            if spark not in wanted:
                item, _ = self._spark_items.pop(spark)
                self.canvas.delete(item)

        size = config.SPARK_SIZE * s
        for spark in game.sparks:
            entry = self._spark_items.get(spark)
            box = (spark.x * s, spark.y * s, spark.x * s + size, spark.y * s + size)
            color = spark.color
            if entry is None:
                item = self.canvas.create_rectangle(
                    *box, fill=color, width=0, tags="fx")
                self._spark_items[spark] = (item, color)
                created = True
                continue
            item, shown = entry
            self.canvas.coords(item, *box)
            if shown != color:    # only repaint on an actual colour step
                self.canvas.itemconfigure(item, fill=color)
                self._spark_items[spark] = (item, color)
        return created

    def _sync_flash(self, game):
        """The white-out from a blast, thinning as it fades."""
        if game.flash <= 0:
            if self._flash_item is not None:
                self.canvas.delete(self._flash_item)
                self._flash_item = None
            return False

        s = self.s
        box = (0, game.flash_top * s, config.CANVAS_W * s, (config.FLOOR_Y - 2) * s)
        created = False
        if self._flash_item is None:
            self._flash_item = self.canvas.create_rectangle(
                *box, fill=game.flash_color, width=0, tags="flash",
            )
            created = True
        else:
            # A suicide bomb only lights its own share of the screen.
            self.canvas.coords(self._flash_item, *box)
            self.canvas.itemconfigure(self._flash_item, fill=game.flash_color)

        # Tk has no alpha, so the fade is done by thinning the stipple.
        # gray75 reads as an almost solid wash and buries the explosions
        # underneath it, so the ramp tops out at half coverage.
        fraction = game.flash / game.flash_max
        stipple = "gray50" if fraction > 0.66 else "gray25" if fraction > 0.33 else "gray12"
        self.canvas.itemconfigure(self._flash_item, stipple=stipple)
        return created

    def _sync_sprites(self, game):
        s = self.s
        wanted = {entity: entity.sprite_name() for entity in game.drawables()}
        created = False

        for entity in list(self._items):
            if entity not in wanted:
                self.canvas.delete(self._items.pop(entity))
                self._names.pop(entity, None)

        for entity, name in wanted.items():
            item = self._items.get(entity)
            if item is None:
                self._items[entity] = self.canvas.create_image(
                    entity.x * s, entity.y * s, image=self.sprites.image(name),
                )
                self._names[entity] = name
                created = True
                continue
            self.canvas.coords(item, entity.x * s, entity.y * s)
            if self._names.get(entity) != name:
                self.canvas.itemconfigure(item, image=self.sprites.image(name))
                self._names[entity] = name

        return created

    def _sync_popups(self, game):
        s = self.s
        wanted = set(game.popups)
        created = False
        for popup in list(self._popups):
            if popup not in wanted:
                self.canvas.delete(self._popups.pop(popup))
        for popup in game.popups:
            item = self._popups.get(popup)
            if item is None:
                self._popups[popup] = self.canvas.create_text(
                    popup.x * s, popup.y * s, text=popup.text,
                    font=self.font_mid, fill=popup.color,
                )
                created = True
            else:
                self.canvas.coords(item, popup.x * s, popup.y * s)
        return created

    # -- bunkers ----------------------------------------------------------

    def _sync_bunkers(self, bunkers):
        s = self.s
        current = set(bunkers)
        created = False
        for bunker in list(self._bunker_items):
            if bunker not in current:
                self.canvas.delete(self._bunker_items.pop(bunker))
                self._bunker_images.pop(bunker, None)

        for bunker in bunkers:
            if bunker not in self._bunker_items:
                image = self._build_bunker_image(bunker)
                self._bunker_images[bunker] = image
                self._bunker_items[bunker] = self.canvas.create_image(
                    bunker.x * s, bunker.y * s, image=image,
                )
                created = True
            elif bunker.damaged:
                self._erode(bunker)
        return created

    def _build_bunker_image(self, bunker):
        """One image per bunker, painted at cell resolution then zoomed.

        Shaded from a lit crown down to a dark base, matching the top-left
        light the sprites are drawn with.
        """
        shades = config.BUNKER_SHADES
        base = tk.PhotoImage(width=bunker.columns, height=bunker.rows)
        base.put(
            " ".join(
                "{" + " ".join(
                    [shades[y * len(shades) // bunker.rows]] * bunker.columns
                ) + "}"
                for y in range(bunker.rows)
            ),
            to=(0, 0),
        )
        for y, row in enumerate(bunker.cells):
            for x, solid in enumerate(row):
                if not solid:
                    base.transparency_set(x, y, True)
        bunker.damaged.clear()
        return base.zoom(self.bunker_zoom)

    def _erode(self, bunker):
        image = self._bunker_images[bunker]
        zoom = self.bunker_zoom
        for cx, cy in bunker.damaged:
            for dy in range(zoom):
                for dx in range(zoom):
                    image.transparency_set(cx * zoom + dx, cy * zoom + dy, True)
        bunker.damaged.clear()

    # -- text -------------------------------------------------------------

    def _draw_hud(self, game):
        s = self.s
        self.canvas.itemconfigure(self.score_text, text=f"{game.score}")
        self.canvas.itemconfigure(self.high_text, text=f"{game.high_score}")
        self.canvas.itemconfigure(self.level_text, text=f"{game.level}")
        self.canvas.itemconfigure(self.mode_text, text=game.difficulty.upper())

        if game.nuke_ready:
            self.canvas.itemconfigure(
                self.nuke_text, text="NUKE ARMED - ENTER", fill=config.ACCENT)
        else:
            banked = config.NUKE_KILLS_REQUIRED - game.nuke_kills_left
            self.canvas.itemconfigure(
                self.nuke_text,
                text=f"nuke  {banked}/{config.NUKE_KILLS_REQUIRED} kills",
                fill=config.DIM_TEXT,
            )

        lives = max(0, game.lives)
        self.canvas.itemconfigure(self.lives_text, text=f"{lives} ×")
        while len(self._life_items) > lives:
            self.canvas.delete(self._life_items.pop())
        while len(self._life_items) < lives:
            index = len(self._life_items)
            self._life_items.append(self.canvas.create_image(
                (82 + index * 34) * s, (config.FLOOR_Y + 20) * s,
                image=self.sprites.image("player_small"), tags="hud",
            ))

    def _draw_overlay(self, game, paused):
        """Big centred message for the title, pause and end-of-game screens."""
        key = ("paused" if paused else game.state, game.level, game.score)
        if key == self._overlay_key:
            return False
        self._overlay_key = key
        self.canvas.delete("overlay")

        small, mid, big = self.font_small, self.font_mid, self.font_big
        if paused:
            lines = [("PAUSED", big, config.ACCENT),
                     ("press P to resume", mid, config.TEXT_COLOR)]
        elif game.state == State.TITLE:
            lines = [("SPACE INVADERS", big, config.ACCENT),
                     ("← → move     SPACE fire", mid, config.TEXT_COLOR),
                     ("ENTER nukes half the fleet - earned every 10 kills",
                      small, config.ACCENT),
                     ("BACKSPACE takes you and the bottom 40% with you",
                      small, config.BOMB_COLOR),
                     ("P pause     M mute     ESC quit", small, config.DIM_TEXT),
                     ("", small, config.DIM_TEXT),
                     ("press ENTER to launch", mid, config.PLAYER_COLOR)]
        elif game.state == State.READY:
            lines = [(f"WAVE {game.level}", big, config.ACCENT),
                     ("get ready", mid, config.TEXT_COLOR)]
        elif game.state == State.LEVEL_CLEAR:
            lines = [("WAVE CLEARED", big, config.PLAYER_COLOR),
                     (f"{game.score} points", mid, config.TEXT_COLOR)]
        elif game.state == State.GAME_OVER:
            lines = [("GAME OVER", big, config.BOMB_COLOR),
                     (f"final score {game.score}", mid, config.TEXT_COLOR),
                     ("press ENTER to play again", small, config.DIM_TEXT)]
        else:
            return True   # PLAYING: nothing to show, but the old text is gone

        s = self.s
        # A stippled panel dims the playfield without needing real alpha.  It
        # stops just short of the floor, or the stipple eats into the line and
        # leaves it looking dashed.
        self.canvas.create_rectangle(
            0, config.HUD_H * s, config.CANVAS_W * s, (config.FLOOR_Y - 2) * s,
            fill=config.SPACE, stipple="gray50", width=0, tags="overlay",
        )
        y = config.CANVAS_H * s / 2 - 18 * s * len(lines)
        for text, font, color in lines:
            self.canvas.create_text(
                config.CANVAS_W * s / 2, y, text=text, font=font, fill=color,
                tags="overlay", justify="center",
            )
            y += font[1] + 16 * s

        return True
