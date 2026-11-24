"""Audio: overlapping sound effects and a looping music bed (Linux/antiX port).

The original drove Windows' MCI through ctypes.  Here every sound is a WAV file
handed to whichever command-line player the machine has (paplay, pw-play, aplay
or sox's play), one short-lived process per sound, so effects overlap each other
and sit on top of the music exactly as before.

Design points, carried over from the original:

*   Starting a sound costs real time, so it all happens on a worker thread and
    the game only ever posts a message.
*   Several effects landing in one frame are ranked by PRIORITY and only the
    loudest few sound.
*   Levels are baked into the samples by synth.normalize(); players have no
    volume control here.

What is new for a slow machine:

*   Synthesising the music in pure Python takes a long while on an old CPU, and
    doing it inside the game would stutter it (the GIL).  So the audio is
    rendered once, by a separate process, into ~/.cache/SpaceInvaders/ and
    reused on every later start.  `python3 sound.py --prerender` (which
    install.sh runs) does this ahead of time.
*   The cache folder is named after a hash of synth.py, music.py and sound.py,
    so editing the tempo or a chord regenerates it automatically.
*   The music file holds the loop MUSIC_REPEATS times over, so the handover
    between two copies of it - the only audible seam - happens every few
    minutes instead of every 27 seconds.

If no player is installed, or anything else fails, the whole module quietly
becomes a no-op; the game never depends on audio working.
"""

import array
import hashlib
import os
import queue
import shutil
import subprocess
import sys
import threading
import time
import wave

import music
import synth

# First one found wins.  paplay/pw-play go through PulseAudio/PipeWire, which
# mix any number of streams; aplay needs a mixing ALSA device (dmix) to overlap.
PLAYERS = (("paplay", []), ("pw-play", []), ("aplay", ["-q"]), ("play", ["-q"]))

MUSIC_REPEATS = 6
MAX_LIVE_EFFECTS = 8          # never pile up more player processes than this
HANDOVER_LEAD = 0.10          # start the next copy this early (player start-up lag)


def _find_player():
    for name, args in PLAYERS:
        path = shutil.which(name)
        if path:
            return [path] + args
    return None


# Higher wins when several effects land in the same frame.
PRIORITY = {
    "suicide": 120,
    "nuke": 110,
    "player_die": 100,
    "extra_life": 90,
    "level": 85,
    "ufo_die": 80,
    "invader_die": 60,
    "shoot": 50,
    "ufo": 40,
    "bunker_hit": 30,
    "step": 10,
}

# How many different effects may start in one frame.  The worker absorbs the
# cost, but past a handful it just turns to mush.
MAX_PER_FRAME = 3


# --------------------------------------------------------------------------
# The effects themselves
# --------------------------------------------------------------------------

def _warble(pitches, length=0.07, amp=0.8):
    out = []
    for pitch in pitches:
        out += synth.tone(length, pitch, shape="sine", amp=amp, release_share=0.25)
    return out


def _rising(notes, length=0.09, shape="square"):
    out = []
    for note in notes:
        out += synth.tone(length, synth.freq(note), shape=shape,
                          amp=0.8, duty=0.4, release_share=0.4)
    return out


def build_effects():
    """name -> samples. Each is normalised, so nothing is wildly out of step."""
    effects = {
        "shoot": synth.normalize(synth.mix(
            synth.tone(0.09, 1400, 380, "square", 0.8, duty=0.32, release_share=0.65),
            synth.tone(0.05, 2300, 900, "sine", 0.35)), 0.42),

        "invader_die": synth.normalize(synth.mix(
            synth.lowpass(synth.tone(0.20, 0, 0, "noise", 0.9, release_share=0.75), 0.35),
            synth.tone(0.20, 430, 90, "square", 0.5, release_share=0.7)), 0.55),

        "player_die": synth.normalize(synth.mix(
            synth.lowpass(synth.tone(0.62, 0, 0, "noise", 0.8, release_share=0.6), 0.22),
            synth.tone(0.62, 380, 55, "saw", 0.6, release_share=0.7),
            synth.tone(0.62, 190, 38, "square", 0.4, release_share=0.7)), 0.62),

        "ufo": synth.normalize(_warble([560, 780, 560, 780, 560, 780]), 0.35),

        "ufo_die": synth.normalize(synth.mix(
            synth.tone(0.32, 1000, 150, "square", 0.8, duty=0.3, release_share=0.6),
            synth.lowpass(synth.tone(0.32, 0, 0, "noise", 0.4, release_share=0.7), 0.4)),
            0.50),

        "bunker_hit": synth.normalize(
            synth.lowpass(synth.tone(0.07, 0, 0, "noise", 0.8, release_share=0.8), 0.18),
            0.30),

        "level": synth.normalize(_rising(["A3", "C4", "E4", "A4"], 0.11), 0.50),

        "extra_life": synth.normalize(_rising(["E4", "A4", "C5", "E5"], 0.09, "triangle"),
                                      0.50),

        # A long, dirty roll-off - it should sound like it cost something.
        "nuke": synth.normalize(synth.mix(
            synth.lowpass(synth.tone(0.90, 0, 0, "noise", 0.9, release_share=0.55), 0.14),
            synth.tone(0.90, 240, 26, "sine", 0.8, release_share=0.6),
            synth.tone(0.90, 95, 18, "saw", 0.45, release_share=0.6)), 0.70),

        # The suicide bomb: a rising whine, then everything lets go at once.
        "suicide": synth.normalize(synth.mix(
            synth.tone(1.05, 300, 1500, "square", 0.35, duty=0.2, release_share=0.15),
            synth.lowpass(synth.tone(1.05, 0, 0, "noise", 1.0, release_share=0.45), 0.11),
            synth.tone(1.05, 180, 20, "sine", 0.9, release_share=0.5),
            synth.tone(1.05, 70, 14, "saw", 0.5, release_share=0.5)), 0.75),
    }

    # The four descending notes the fleet marches to.
    for index, pitch in enumerate((116, 104, 92, 82)):
        effects[f"step{index}"] = synth.normalize(
            synth.tone(0.10, pitch, pitch * 0.94, "square", 0.9, release_share=0.4), 0.40)

    return effects


# --------------------------------------------------------------------------
# Rendering to disk
# --------------------------------------------------------------------------

def audio_folder():
    """Cache folder for this exact version of the synthesis code."""
    root = (os.environ.get("XDG_CACHE_HOME")
            or os.path.join(os.path.expanduser("~"), ".cache"))
    here = os.path.dirname(os.path.abspath(__file__))
    digest = hashlib.sha1()
    for name in ("synth.py", "music.py", "sound.py"):
        try:
            with open(os.path.join(here, name), "rb") as handle:
                digest.update(handle.read())
        except OSError:
            pass
    return os.path.join(root, "SpaceInvaders", "audio-" + digest.hexdigest()[:8])


def _write_wav(path, samples, repeats=1):
    """16-bit mono, written to a temp name first so a crash leaves no stub."""
    data = array.array(
        "h", (int(max(-1.0, min(1.0, v)) * 32000) for v in samples)).tobytes()
    temporary = path + ".tmp"
    with wave.open(temporary, "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(synth.RATE)
        for _ in range(repeats):
            handle.writeframes(data)
    os.replace(temporary, path)


def prerender(folder):
    """Synthesise every sound into `folder`.  READY is written last."""
    os.makedirs(folder, exist_ok=True)
    for name, samples in build_effects().items():
        _write_wav(os.path.join(folder, f"{name}.wav"), samples)
    _write_wav(os.path.join(folder, "music.wav"), music.build(), MUSIC_REPEATS)
    with open(os.path.join(folder, "READY"), "w"):
        pass


def _wav_seconds(path):
    with wave.open(path, "rb") as handle:
        return handle.getnframes() / float(handle.getframerate())


# --------------------------------------------------------------------------
# The engine
# --------------------------------------------------------------------------

class SoundBank:
    """Queues effects on the game thread, plays them on a worker thread."""

    def __init__(self, enabled=True, music_enabled=True):
        self._enabled = enabled
        self._music_enabled = music_enabled
        self._player = _find_player()
        self.available = self._player is not None

        self._pending = {}            # name -> priority, for this frame
        self._commands = queue.Queue()
        self._folder = None
        self._worker = None
        self._fx = []                 # live effect processes (worker only)
        self._music = []              # live music processes (worker only)
        self.music_ready = False

        if self.available:
            self._worker = threading.Thread(target=self._run, name="audio",
                                            daemon=True)
            self._worker.start()

    # -- called from the game thread --------------------------------------

    @property
    def enabled(self):
        return self._enabled

    @enabled.setter
    def enabled(self, value):
        self._enabled = bool(value)
        self._commands.put(("enabled", self._enabled))

    def set_music(self, value):
        self._music_enabled = bool(value)
        self._commands.put(("music", self._music_enabled))

    def play(self, name):
        """Queue an effect for this frame; the loudest few actually sound."""
        if self._enabled and self.available:
            self._pending[name] = PRIORITY.get(name, 0)

    def flush(self):
        if not self._pending:
            return
        ranked = sorted(self._pending, key=self._pending.get, reverse=True)
        self._pending.clear()
        for name in ranked[:MAX_PER_FRAME]:
            self._commands.put(("play", name))

    def silence(self):
        self._pending.clear()
        self._commands.put(("silence", None))

    def close(self):
        self._commands.put(("quit", None))
        # While the first-run render is still going there is nothing to wait
        # for; the daemon thread dies with us and the render process finishes
        # the cache on its own for next time.
        if self._worker is not None and self.music_ready:
            self._worker.join(timeout=3.0)

    # -- the worker thread ------------------------------------------------

    def _prepare(self):
        """Make sure the audio is on disk; render it in another process if not."""
        folder = audio_folder()
        ready = os.path.join(folder, "READY")
        if not os.path.exists(ready):
            # A separate process keeps the heavy Python loops off this
            # process's GIL, and a Core Duo has a second core to run it on.
            subprocess.run(
                [sys.executable, os.path.abspath(__file__), "--prerender", folder],
                check=True, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL, timeout=900)
        if not os.path.exists(ready):
            raise RuntimeError("audio render did not finish")
        self._folder = folder
        self._track_seconds = _wav_seconds(os.path.join(folder, "music.wav"))
        self.music_ready = True

    def _spawn(self, name):
        try:
            return subprocess.Popen(
                self._player + [os.path.join(self._folder, name + ".wav")],
                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL)
        except OSError:
            return None

    @staticmethod
    def _stop(procs):
        for proc in procs:
            if proc.poll() is None:
                proc.terminate()
        procs.clear()

    def _play_effect(self, name):
        self._fx = [p for p in self._fx if p.poll() is None]    # reap finished
        if len(self._fx) >= MAX_LIVE_EFFECTS:
            return
        proc = self._spawn(name)
        if proc is not None:
            self._fx.append(proc)

    def _start_music(self):
        """Begin one copy of the track; returns when to start the next."""
        self._music = [p for p in self._music if p.poll() is None]
        proc = self._spawn("music")
        if proc is None:
            return time.perf_counter() + 5.0      # try again later, don't spin
        self._music.append(proc)
        return time.perf_counter() + self._track_seconds - HANDOVER_LEAD

    def _run(self):
        try:
            self._prepare()
        except Exception:
            self.available = False    # no cache, render failed, read-only home...
            return

        names = {f[:-4] for f in os.listdir(self._folder)
                 if f.endswith(".wav") and f != "music.wav"}
        next_handover = None

        while True:
            try:
                action, value = self._commands.get(timeout=0.01)
            except queue.Empty:
                action, value = None, None

            if action == "quit":
                break
            if action == "play" and self._enabled and value in names:
                self._play_effect(value)
            elif action == "enabled":
                if not value:
                    self._stop(self._fx)
                    self._stop(self._music)
                    next_handover = None
                elif self._music_enabled:
                    next_handover = self._start_music()
            elif action == "music":
                if value and self._enabled:
                    next_handover = self._start_music()
                else:
                    self._stop(self._music)
                    next_handover = None
            elif action == "silence":
                self._stop(self._fx)

            # Start the music as soon as it is wanted.
            if next_handover is None and self._enabled and self._music_enabled:
                next_handover = self._start_music()

            # Hand over to a fresh copy just as this one runs out.
            if next_handover is not None and time.perf_counter() >= next_handover:
                next_handover = self._start_music()

        self._stop(self._fx)
        self._stop(self._music)


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--prerender":
        prerender(sys.argv[2])
    elif len(sys.argv) == 2 and sys.argv[1] == "--prerender":
        prerender(audio_folder())
        print("audio ready in", audio_folder())
    else:
        print("usage: python3 sound.py --prerender [folder]")
