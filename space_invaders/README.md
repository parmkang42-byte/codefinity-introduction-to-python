# Space Invaders

A Tkinter arcade game — Python standard library only.

This folder is the **antiX / Linux port**. The game rules, art and music are
unchanged from the Windows version; only the sound player, fonts, settings
location and launcher differ (see *Linux port notes* at the bottom).

## Installing on antiX (from your external drive)

1. Copy this whole folder to the drive.
2. On antiX, open a terminal in the folder and run `sh install.sh`.
3. Play with `~/space_invaders/play.sh` (also added to the application menu).

`install.sh` checks for three things and installs only what is missing:
`python3-tk` (Tkinter), `alsa-utils` (the `aplay` sound player) and
`fonts-dejavu-core`. It uses `apt-get` if the machine is online, or the `.deb`
files in a `debs/` folder next to it if you provide one. It then renders the
audio once, which takes a while on an old CPU but never has to happen again.

To prepare `debs/` for an offline install, on a machine with the **same antiX
release and architecture as the target** (a 2006 Core Duo MacBook Pro is 32-bit
i386) run:

    sudo apt-get install --download-only -y python3-tk alsa-utils fonts-dejavu-core
    mkdir debs && cp /var/cache/apt/archives/*.deb debs/

That downloads exactly the packages the machine lacks. Copy `debs/` next to
`install.sh`. (If it says everything is already installed there, nothing needs
bringing along.)

To run without installing: `python3 main.py` from this folder.

| Key | Action |
| --- | --- |
| `←` `→` (or `A` `D`) | Move |
| `Space` (or `↑` / `W`) | Fire — hold it down to keep firing |
| `Enter` | **Nuke** in play · start or restart on a menu · resume when paused |
| `Backspace` | **Suicide bomb** — takes you and the bottom 40% with you |
| `P` | Pause |
| `M` | Mute everything |
| `Esc` | Quit |

The window also pauses itself if you click away to something else, so nothing
kills you while your back is turned.

## The nuke

`Enter` fires a blast from your ship that claims **half the alien ships on
screen, picked at random** — the mystery ship is in the draw alongside the
fleet, and any bombs already falling are swept away with them. You score
exactly what you would have scored by shooting each one, so the cost is the
wait, not the points.

It is a shockwave, not an instant wipe. Three rings roll outward from your
ship and ships go up **in order of distance** as the front reaches them, so
the near rows are already burning while the far ones are still intact. Every
kill throws off sparks that arc and fall. The whole thing plays out over about
half a second.

Because it takes half and not all, it rarely ends a wave on its own — it is
there to buy you room when the fleet is closing in.

**You earn it by shooting.** Ten kills arms the next one, and the bar under the
floor line counts them off. Kills made *by* a nuke — or by a suicide bomb —
deliberately do not count, or a nuke would pay for itself several times over.

It only fires during play, and only on a *fresh* press — mashing `Enter` on the
game-over screen to start again will never burn the new nuke.

## The suicide bomb

`Backspace` detonates your own ship. Everything in the **bottom 40% of the
playfield** goes with it: any invaders that have got that far down, bombs in
flight, and your own bunkers, which are inside the blast. The faint dashed line
across the screen marks the top edge, so you can see what a press would cost.

It costs a life — that is its only limit, and on your last life it ends the
game. It is the answer to a fleet that has closed in and cornered you, not a
cheap wave clear. Like the nuke it needs a fresh press, so holding the key
cannot spend every life at once.

## Scoring

| Target | Points |
| --- | --- |
| Teal octopus (bottom two rows) | 10 |
| Blue crab (middle two rows) | 20 |
| Purple squid (top row) | 30 |
| Mystery ship | 50, 100, 150 or 300 |

An extra life arrives every 3,000 points, up to six. The fleet marches faster
as you thin it out, and each wave starts lower and quicker than the last.
Your shots can knock invader bombs out of the air, and the four bunkers erode
from either side — they are cover, not walls, and the fleet scrapes away
whatever it marches over.

## Difficulty

| | Lives | Shots on screen | Bombing | Fleet speed |
| --- | --- | --- | --- | --- |
| Cadet | 4 | 3 | Light | Slower |
| Pilot | 3 | 2 | Normal | Normal |
| Classic | 3 | 1 | Heavy | Faster |

`Classic` is the 1978 rule: one shot in the air at a time.

Changing the dropdown mid-game does not wipe your run — the new setting takes
effect on the next game, and the bar tells you so.

## The files

| File | What it does |
| --- | --- |
| `main.py` | Launcher |
| `app.py` | The window, the keyboard, and the frame loop |
| `game.py` | All the rules — no Tkinter in it at all |
| `entities.py` | Ships, shots, bunkers |
| `renderer.py` | Turns a `Game` into canvas items |
| `sprites.py` | The pixel art |
| `sound.py` | The audio engine — effects and music playback |
| `synth.py` | Waveform building blocks shared by both |
| `music.py` | The background track |
| `config.py` | Every tunable number |
| `prefs.py` | High score and settings |

`game.py` never imports Tkinter, so the rules can be tested without opening a
window — which is how this one was checked before it was ever played.

## Notes

- High score and settings are saved to
  `~/.config/SpaceInvaders/settings.json` (Windows: `%APPDATA%\SpaceInvaders\
  settings.json`), not next to the code, so the folder can sit on a drive.
- All the audio is synthesised by the game itself — there are no media files to
  ship. It is rendered once into `~/.cache/SpaceInvaders/` and reused. If audio
  is unavailable the game just runs silently.
- The loop measures real elapsed time, so the game runs at the same speed on a
  fast or a busy machine, and dragging the window will not teleport the fleet.

## Tinkering

Almost everything interesting lives in `config.py`. A few to try:

- `PIXEL` — the size of every sprite. `3` gives a half-again bigger game
  (you would want to widen `COLUMN_SPACING` to match).
- `STEP_INTERVAL_MAX` / `STEP_INTERVAL_MIN` — how fast the fleet marches when
  it is full, and when one invader is left.
- `ROWS`, `COLUMNS` — the size of the fleet.
- `NUKE_KILLS_REQUIRED` — kills needed to arm a nuke.
- `NUKE_FRACTION` — the share each nuke takes. `1.0` clears the screen.
- `SUICIDE_ZONE` — share of the screen the suicide bomb takes (`0.40`).
- `WINDOW_SIZES` — the sprite pixel size behind each Size option.
- `NUKE_RIPPLE_TIME`, `SHOCKWAVE_*`, `SPARK_*` — the look of the blast.
- `music.BPM`, `music.PROGRESSION` — the tempo and chords of the track.
- `PALETTES` — the colour ramp each sprite is shaded from.
- `SPACE`, `BUNKER_SHADES` — the sky and the shields.

## Window size

The **Size** dropdown makes the whole game bigger — `Normal`, `Large`, `Huge`.
It takes effect immediately and a game in progress carries straight on, score,
lives and bunker damage included.

Only sizes your monitor can actually show are offered, so the New Game button
can never end up off the bottom of the screen. Your choice is remembered.

Nothing about the game changes with the size. Every position, speed and hit
box is held in fixed *logical* pixels, and only the renderer knows about the
scale — it multiplies coordinates on their way to the canvas and the sprites
are rebuilt at a matching zoom. A 1,500-frame game played at all three sizes
from the same seed ends with the same score, the same survivors and the ship
in the same place, which is the property that keeps `Huge` from being easier
than `Normal`.

## The audio

There is a looping chiptune track under the game — a square bass, a pulse
arpeggio and a noise kit over an A-minor progression, which builds as it goes
round. `Sound` and `Music` have their own tick boxes, and `M` mutes the lot.

It is all generated rather than shipped as files. On Linux each sound is a WAV
file played by a short-lived `paplay`, `pw-play`, `aplay` or `play` process
(first one found), started from a worker thread so the game only ever posts a
message. Effects overlap each other and sit on top of the music, as on Windows.

- **Mixing:** `paplay`/`pw-play` go through PulseAudio/PipeWire, which mix
  freely. Plain `aplay` needs an ALSA device that mixes (dmix); on antiX that is
  normally the default. If sounds cut each other off, install a mixing sound
  server or ask for a different player order in `sound.PLAYERS`.
- **First run:** synthesising 16 bars of music in pure Python is slow on an old
  CPU, and doing it inside the game would stutter it. So it is rendered by a
  separate process into `~/.cache/SpaceInvaders/audio-<hash>/` (`install.sh`
  does this up front, or `python3 sound.py --prerender`). The folder name is a
  hash of `synth.py`, `music.py` and `sound.py`, so changing the tempo or the
  chords re-renders automatically.
- **Looping:** the music file contains the loop six times over (~2¾ minutes), so
  the one audible seam, where one copy hands over to the next, comes only every
  few minutes.
- Levels are still baked into the samples by `synth.normalize()`.

## The art

Sprites are shaded rather than flat. Each one is a small bitmap in
`sprites.py` written with a ramp of characters, documented in
`config.PALETTES`:

```
.  transparent      #  outline / darkest    -  shadow
=  base colour      +  lit                  *  highlight
o  socket / recess  @  glow (eyes, glass, lamps)
```

The light is always at the upper left, which is what gives the invaders their
domed look and the bunkers their lit crown.

Nearly every sprite is left-right symmetric, so most are written as just their
left half and expanded by `_mirror()`. That halves the typing and makes a
lopsided invader impossible. The one catch is that anything touching the right
edge of a half gets doubled in the middle of the finished sprite — put an eye
there and the alien ends up cyclopean.

## Linux port notes

What changed from the Windows version, and nothing else:

| File | Change |
| --- | --- |
| `sound.py` | MCI/`ctypes` replaced by WAV files played through a command-line player; audio rendered once and cached (see *The audio*). |
| `prefs.py` | Settings go to `~/.config/SpaceInvaders/` (or `$XDG_CONFIG_HOME`) when there is no `%APPDATA%`. |
| `config.py`, `app.py`, `renderer.py` | Fonts are `DejaVu Sans` / `DejaVu Sans Mono` on Linux (Segoe UI / Consolas on Windows), chosen once in `config.py`. |
| `app.py` | X11 reports a held key as a stream of release/press pairs. A release is now only believed if no matching press follows within 12 ms, so holding a key moves smoothly and the "fresh press only" nuke and suicide bomb still work. Holding `P` or `M` also no longer flips pause/mute repeatedly. |
| `install.sh` | New. Replaces `run.bat`. |

Everything else (`game.py`, `entities.py`, `sprites.py`, `synth.py`, `music.py`,
`main.py`) is byte-for-byte what you wrote.

**Known quirk, kept as is:** `sound.py` builds four march sounds named `step0`
to `step3`, but the game sends the event `step`, which matches none of them, so
the fleet's march is silent on Windows too. Cycling `step0..step3` in
`SoundBank.play` would bring it back.

**Slow machines:** the loop is driven by real elapsed time, so on a slow CPU the
game speed stays right and only the frame rate drops. `Normal` is the cheapest
size; the stippled flash and pause overlay are the costliest things Tk draws.
