"""Waveform building blocks shared by the sound effects and the music.

Everything is a plain list of floats between -1 and 1 until write_wav turns it
into a 16-bit mono file.  The MCI playback driver has no volume control, so
levels are set here instead - normalise() is what keeps one effect from being
four times louder than the next.
"""

import array
import math
import random
import wave

RATE = 22050


def envelope(index, count, attack=0.004, release_share=0.35):
    """Short attack, tapering release, so nothing clicks at the edges."""
    attack_samples = max(1, int(RATE * attack))
    release_samples = max(1, int(count * release_share))
    if index < attack_samples:
        return index / attack_samples
    remaining = count - index
    if remaining < release_samples:
        return remaining / release_samples
    return 1.0


def tone(duration, f0, f1=None, shape="square", amp=1.0, duty=0.5,
         attack=0.004, release_share=0.35):
    """One oscillator sweeping from f0 to f1 over `duration` seconds."""
    if f1 is None:
        f1 = f0
    count = max(1, int(RATE * duration))
    out = []
    phase = 0.0
    for i in range(count):
        progress = i / count
        frequency = f0 + (f1 - f0) * progress
        phase += frequency / RATE
        cycle = phase % 1.0
        if shape == "square":
            value = amp if cycle < duty else -amp
        elif shape == "saw":
            value = amp * (2 * cycle - 1)
        elif shape == "triangle":
            value = amp * (4 * abs(cycle - 0.5) - 1)
        elif shape == "noise":
            value = amp * random.uniform(-1.0, 1.0)
        else:
            value = amp * math.sin(2 * math.pi * cycle)
        out.append(value * envelope(i, count, attack, release_share))
    return out


def lowpass(samples, alpha):
    """One-pole filter. Lower alpha = duller; takes the fizz off raw noise."""
    out = []
    previous = 0.0
    for sample in samples:
        previous += alpha * (sample - previous)
        out.append(previous)
    return out


def mix(*tracks):
    length = max(len(track) for track in tracks)
    out = [0.0] * length
    for track in tracks:
        for i, value in enumerate(track):
            out[i] += value
    return out


def add_into(master, samples, offset, gain=1.0):
    """Mix `samples` into `master` at a sample offset, clipped to the end."""
    limit = min(len(samples), len(master) - offset)
    for i in range(limit):
        master[offset + i] += samples[i] * gain


def normalize(samples, peak=0.6):
    loudest = max((abs(s) for s in samples), default=0.0)
    if loudest <= 0:
        return samples
    scale = peak / loudest
    return [s * scale for s in samples]


def silence(duration):
    return [0.0] * max(1, int(RATE * duration))


def write_wav(path, samples, rate=RATE):
    """Write 16-bit mono. array.tobytes is far quicker than per-sample packing."""
    data = array.array("h", (int(max(-1.0, min(1.0, s)) * 32000) for s in samples))
    with wave.open(path, "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(rate)
        handle.writeframes(data.tobytes())


# --------------------------------------------------------------------------
# Pitch
# --------------------------------------------------------------------------

_SEMITONES = {"C": -9, "C#": -8, "D": -7, "D#": -6, "E": -5, "F": -4,
              "F#": -3, "G": -2, "G#": -1, "A": 0, "A#": 1, "B": 2}


def freq(name):
    """'A4' -> 440.0, 'C#3' -> 138.59, and so on."""
    octave = int(name[-1])
    step = _SEMITONES[name[:-1]]
    return 440.0 * (2 ** (step / 12 + (octave - 4)))
