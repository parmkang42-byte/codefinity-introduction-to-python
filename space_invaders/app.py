"""The Tkinter window: input, the frame loop, and the controls around the canvas.

The loop measures real elapsed time and hands it to Game.update(), so the
speed of the game does not drift with how busy the machine is.  dt is clamped
so that dragging the window - which stalls Tk's event loop - cannot teleport
the fleet halfway down the screen.
"""

import time
import tkinter as tk

import config
import prefs
from game import Game, State
from renderer import Renderer
from sound import SoundBank
from sprites import SpriteSheet

LEFT_KEYS = {"left", "a"}
RIGHT_KEYS = {"right", "d"}
FIRE_KEYS = {"space", "up", "w"}
ENTER_KEYS = {"return", "kp_enter"}
START_KEYS = ENTER_KEYS | {"space"}

# X11 reports a held key as a stream of KeyRelease/KeyPress pairs (Windows sends
# presses only).  A release is therefore only believed once no matching press
# has followed within this many milliseconds.
RELEASE_DEBOUNCE_MS = 12


class SpaceInvadersApp(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Space Invaders")
        self.configure(bg=config.BG)
        self.resizable(False, False)

        self.prefs = prefs.load()
        self.held = set()
        self.paused = False
        self.enter_armed = True     # False while Enter is still physically down
        self.suicide_armed = True   # ...and the same for Backspace
        self.pending_difficulty = None
        self._release_timers = {}   # key -> after() id of a not-yet-believed release
        self._loop_id = None
        self._last_state = None

        self.sizes_that_fit = self._sizes_that_fit()
        if self.prefs["window"] not in self.sizes_that_fit:
            self.prefs["window"] = self.sizes_that_fit[0]
        self.scale = self._scale_for(self.prefs["window"])

        self.canvas = tk.Canvas(
            self,
            width=config.CANVAS_W * self.scale,
            height=config.CANVAS_H * self.scale,
            bg=config.SPACE,
            highlightthickness=0,
            takefocus=1,
        )
        self.canvas.grid(row=0, column=0, sticky="nsew")

        # The sprite sheet needs a live Tk root, so it is built here and not
        # at import time.
        self.sprites = SpriteSheet(self.scale)
        self.sound = SoundBank(enabled=self.prefs["sound"],
                               music_enabled=self.prefs["music"])

        self.game = Game(self.sprites.size, self.prefs["difficulty"])
        self.game.high_score = self.prefs["high_score"]
        self.renderer = Renderer(self.canvas, self.sprites, self.scale)

        self._build_controls()
        self._bind_keys()

        self.canvas.focus_set()
        self._centre_window()
        self.protocol("WM_DELETE_WINDOW", self.quit_game)

        self.last_tick = time.perf_counter()
        self._tick()

    # -- window size ------------------------------------------------------

    @staticmethod
    def _scale_for(label):
        return config.WINDOW_SIZES[label] / config.PIXEL

    def _sizes_that_fit(self):
        """Only offer sizes the monitor can actually show.

        The control bar and title bar are worth roughly 90px, and a size that
        runs off the bottom of the screen would hide the New Game button.
        """
        limit_w = self.winfo_screenwidth() - 40
        limit_h = self.winfo_screenheight() - 90
        usable = [name for name in config.WINDOW_SIZE_ORDER
                  if config.CANVAS_W * self._scale_for(name) <= limit_w
                  and config.CANVAS_H * self._scale_for(name) <= limit_h]
        return usable or [config.WINDOW_SIZE_ORDER[0]]

    def _on_size_change(self):
        """Rebuild the view at a new scale, without disturbing the game.

        Every position in the Game is in logical pixels, so nothing about the
        run has to change here - only the sprites, the canvas and the renderer
        are rebuilt around it.
        """
        label = self.size_var.get()
        if label not in self.sizes_that_fit:
            self.size_var.set(self.prefs["window"])
            return

        self.scale = self._scale_for(label)
        self.sprites = SpriteSheet(self.scale)
        self.game.sizes = self.sprites.size
        self.canvas.config(width=config.CANVAS_W * self.scale,
                           height=config.CANVAS_H * self.scale)
        self.canvas.delete("all")
        self.renderer = Renderer(self.canvas, self.sprites, self.scale)
        self.renderer.draw(self.game, self.paused)

        self.prefs["window"] = label
        prefs.save(self.prefs)
        self._centre_window()
        self.canvas.focus_set()

    # -- layout -----------------------------------------------------------

    def _build_controls(self):
        bar = tk.Frame(self, bg=config.BG, pady=8, padx=16)
        bar.grid(row=1, column=0, sticky="ew")

        tk.Label(
            bar, text="Difficulty", font=(config.FONT_UI, 10),
            bg=config.BG, fg=config.DIM_TEXT,
        ).pack(side="left", padx=(0, 6))

        self.difficulty_var = tk.StringVar(value=self.game.difficulty)
        self.difficulty_var.trace_add("write", lambda *_: self._on_difficulty())
        menu = tk.OptionMenu(bar, self.difficulty_var, *config.DIFFICULTY_ORDER)
        menu.config(
            font=(config.FONT_UI, 10), bg=config.PANEL_BG, fg=config.TEXT_COLOR,
            activebackground=config.BUTTON_ACTIVE, activeforeground=config.TEXT_COLOR,
            highlightthickness=0, relief="flat", width=9, takefocus=0,
        )
        menu["menu"].config(bg=config.PANEL_BG, fg=config.TEXT_COLOR, font=(config.FONT_UI, 10))
        menu.pack(side="left", padx=(0, 12))

        self.sound_var = tk.BooleanVar(value=self.prefs["sound"])
        self.sound_var.trace_add("write", lambda *_: self._on_sound_toggle())
        tk.Checkbutton(
            bar, text="Sound", variable=self.sound_var, font=(config.FONT_UI, 10),
            bg=config.BG, fg=config.TEXT_COLOR, selectcolor=config.PANEL_BG,
            activebackground=config.BG, activeforeground=config.TEXT_COLOR,
            highlightthickness=0, borderwidth=0, takefocus=0,
        ).pack(side="left")

        tk.Label(
            bar, text="Size", font=(config.FONT_UI, 10),
            bg=config.BG, fg=config.DIM_TEXT,
        ).pack(side="left", padx=(8, 6))

        self.size_var = tk.StringVar(value=self.prefs["window"])
        self.size_var.trace_add("write", lambda *_: self._on_size_change())
        size_menu = tk.OptionMenu(bar, self.size_var, *self.sizes_that_fit)
        size_menu.config(
            font=(config.FONT_UI, 10), bg=config.PANEL_BG, fg=config.TEXT_COLOR,
            activebackground=config.BUTTON_ACTIVE, activeforeground=config.TEXT_COLOR,
            highlightthickness=0, relief="flat", width=7, takefocus=0,
        )
        size_menu["menu"].config(bg=config.PANEL_BG, fg=config.TEXT_COLOR,
                                 font=(config.FONT_UI, 10))
        size_menu.pack(side="left", padx=(0, 12))

        self.music_var = tk.BooleanVar(value=self.prefs["music"])
        self.music_var.trace_add("write", lambda *_: self._on_music_toggle())
        tk.Checkbutton(
            bar, text="Music", variable=self.music_var, font=(config.FONT_UI, 10),
            bg=config.BG, fg=config.TEXT_COLOR, selectcolor=config.PANEL_BG,
            activebackground=config.BG, activeforeground=config.TEXT_COLOR,
            highlightthickness=0, borderwidth=0, takefocus=0,
        ).pack(side="left", padx=(8, 0))

        tk.Button(
            bar, text="New Game", font=(config.FONT_UI, 10, "bold"),
            bg=config.BUTTON_BG, fg=config.TEXT_COLOR,
            activebackground=config.BUTTON_ACTIVE, activeforeground=config.TEXT_COLOR,
            relief="flat", padx=14, takefocus=0, command=self.start_new_game,
        ).pack(side="right")

        self.hint = tk.Label(
            bar, text="", font=(config.FONT_UI, 9),
            bg=config.BG, fg=config.DIM_TEXT,
        )
        self.hint.pack(side="right", padx=12)

    def _centre_window(self):
        self.update_idletasks()
        width, height = self.winfo_width(), self.winfo_height()
        x = (self.winfo_screenwidth() - width) // 2
        y = max(0, (self.winfo_screenheight() - height) // 2 - 20)
        self.geometry(f"+{x}+{y}")

    # -- input ------------------------------------------------------------

    def _bind_keys(self):
        self.bind("<KeyPress>", self._on_key_press)
        self.bind("<KeyRelease>", self._on_key_release)
        self.canvas.bind("<Button-1>", lambda _event: self.canvas.focus_set())
        # Losing the window mid-wave should not cost a life.
        self.bind("<Deactivate>", lambda _event: self._auto_pause())

    def _on_key_press(self, event):
        key = event.keysym.lower()
        timer = self._release_timers.pop(key, None)
        if timer is not None:
            self.after_cancel(timer)        # auto-repeat, not a real release
        fresh = key not in self.held        # holding P or M must not flip it repeatedly
        self.held.add(key)

        if key == "escape":
            self.quit_game()
        elif key == "p":
            if fresh:
                self.toggle_pause()
        elif key == "m":
            if fresh:
                self.sound_var.set(not self.sound_var.get())
        elif key in ENTER_KEYS:
            self._on_enter()
        elif key == "backspace":
            # Same fresh-press rule as the nuke: a held key repeats with no
            # release between, and this one costs a life every time it fires.
            if self.suicide_armed and not self.paused:
                self.game.fire_suicide()
            self.suicide_armed = False
        elif key in START_KEYS and self.game.state in (State.TITLE, State.GAME_OVER):
            self.start_new_game()

        self._apply_input()

    def _on_enter(self):
        """Enter means start, resume or nuke, depending on where we are."""
        if self.paused:
            self.toggle_pause()          # coming back from an auto-pause
        elif self.game.state in (State.TITLE, State.GAME_OVER):
            self.start_new_game()
        elif self.enter_armed:
            self.game.fire_nuke()
        # Windows repeats a held key as fresh presses with no release in
        # between, so disarm until we genuinely see the key come up.  Without
        # this, holding Enter to restart would nuke the moment play began.
        self.enter_armed = False

    def _on_key_release(self, event):
        key = event.keysym.lower()
        if key not in self._release_timers:
            self._release_timers[key] = self.after(
                RELEASE_DEBOUNCE_MS, lambda k=key: self._finish_release(k))

    def _finish_release(self, key):
        self._release_timers.pop(key, None)
        self.held.discard(key)
        if key in ENTER_KEYS:
            self.enter_armed = True
        elif key == "backspace":
            self.suicide_armed = True
        self._apply_input()

    def _apply_input(self):
        direction = 0
        if self.held & LEFT_KEYS:
            direction -= 1
        if self.held & RIGHT_KEYS:
            direction += 1
        self.game.set_direction(direction)
        self.game.set_firing(bool(self.held & FIRE_KEYS))

    # -- controls ---------------------------------------------------------

    def _on_difficulty(self):
        choice = self.difficulty_var.get()
        if self.game.state in (State.TITLE, State.GAME_OVER):
            self.game.difficulty = choice
            self.game.settings = config.DIFFICULTIES[choice]
            self.game.lives = self.game.settings["lives"]
            self.pending_difficulty = None
            self.hint.config(text="")
            self.renderer.draw(self.game, self.paused)
        else:
            # Never wipe a run in progress just because the menu was nudged.
            self.pending_difficulty = choice
            self.hint.config(text=f"{choice} starts on the next game")
        self.prefs["difficulty"] = choice
        prefs.save(self.prefs)
        self.canvas.focus_set()

    def _on_sound_toggle(self):
        enabled = self.sound_var.get()
        self.sound.enabled = enabled     # also stops or restarts the music
        self.prefs["sound"] = enabled
        prefs.save(self.prefs)
        self.canvas.focus_set()

    def _on_music_toggle(self):
        wanted = self.music_var.get()
        self.sound.set_music(wanted)
        self.prefs["music"] = wanted
        prefs.save(self.prefs)
        self.canvas.focus_set()

    def start_new_game(self):
        self.paused = False
        self.held.clear()
        self._apply_input()
        difficulty = self.pending_difficulty or self.difficulty_var.get()
        self.pending_difficulty = None
        self.hint.config(text="")
        self.game.new_game(difficulty)
        self.last_tick = time.perf_counter()
        self.canvas.focus_set()

    def toggle_pause(self):
        if self.game.state in (State.TITLE, State.GAME_OVER):
            return
        self.paused = not self.paused
        if self.paused:
            self.sound.silence()
        else:
            self.last_tick = time.perf_counter()

    def _auto_pause(self):
        # A key held as the window goes away never delivers its KeyRelease, so
        # forget the lot - otherwise the ship drifts on the way back.
        self.held.clear()
        for timer in self._release_timers.values():
            self.after_cancel(timer)
        self._release_timers.clear()
        self._apply_input()
        if not self.paused and self.game.state not in (State.TITLE, State.GAME_OVER):
            self.toggle_pause()

    def quit_game(self):
        if self._loop_id is not None:
            self.after_cancel(self._loop_id)
            self._loop_id = None
        self._save()
        self.sound.close()
        self.destroy()

    def _save(self):
        self.prefs["high_score"] = max(self.prefs["high_score"], self.game.high_score)
        self.prefs["difficulty"] = self.difficulty_var.get()
        self.prefs["sound"] = self.sound_var.get()
        self.prefs["music"] = self.music_var.get()
        self.prefs["window"] = self.size_var.get()
        prefs.save(self.prefs)

    # -- the frame loop ---------------------------------------------------

    def _tick(self):
        now = time.perf_counter()
        dt = min(now - self.last_tick, config.MAX_DT)
        self.last_tick = now

        if not self.paused:
            self.game.update(dt)
            for event in self.game.take_events():
                self.sound.play(event)
            self.sound.flush()

        self.renderer.draw(self.game, self.paused)

        if self.game.state != self._last_state:
            if self.game.state == State.GAME_OVER:
                self._save()
            self._last_state = self.game.state

        self._loop_id = self.after(config.FRAME_MS, self._tick)
