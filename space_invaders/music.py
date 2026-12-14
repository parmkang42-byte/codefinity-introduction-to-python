"""The background track: a driving chiptune loop, synthesised at start-up.

Three voices over an A-minor progression - a square bass on eighths, a pulse
arpeggio on sixteenths, and a noise kit.  It is built to loop: the last bar
lands back on the tonic and the track starts and ends at a zero crossing, so
the hand-over between the two playback channels does not click.

Generating it takes a second or two, which is why the audio thread does it in
the background rather than the game blocking on it.
"""

import synth

BPM = 140
BEAT = 60.0 / BPM
SIXTEENTH = BEAT / 4

# Four bars of four beats, played through four times with a rising intensity.
PROGRESSION = [
    ("A2", ["A3", "C4", "E4"]),
    ("F2", ["F3", "A3", "C4"]),
    ("C3", ["C4", "E4", "G4"]),
    ("G2", ["G3", "B3", "D4"]),
]
CYCLES = 4

BASS_GAIN = 0.55
ARP_GAIN = 0.30
DRUM_GAIN = 0.40
MUSIC_PEAK = 0.26          # sits under the effects, which peak near 0.6


class _Cache:
    """Notes repeat constantly, so each distinct one is only rendered once."""

    def __init__(self):
        self.store = {}

    def get(self, key, build):
        if key not in self.store:
            self.store[key] = build()
        return self.store[key]


def _kick():
    return synth.lowpass(synth.tone(0.14, 150, 45, "sine", 1.0, release_share=0.7), 0.45)


def _snare():
    body = synth.tone(0.16, 220, 130, "triangle", 0.45, release_share=0.8)
    crack = synth.lowpass(synth.tone(0.16, 0, 0, "noise", 0.85, release_share=0.85), 0.55)
    return synth.mix(body, crack)


def _hat(open_hat=False):
    length = 0.09 if open_hat else 0.045
    return synth.lowpass(
        synth.tone(length, 0, 0, "noise", 0.5, release_share=0.9), 0.85)


def build():
    """Render the whole loop and return it as a list of float samples."""
    cache = _Cache()
    total_beats = len(PROGRESSION) * 4 * CYCLES
    master = [0.0] * int(synth.RATE * total_beats * BEAT + synth.RATE * 0.05)

    kick, snare = _kick(), _snare()
    hat_tight, hat_open = _hat(False), _hat(True)

    beat_index = 0
    for cycle in range(CYCLES):
        # Later passes get busier, so the loop does not feel static.
        arp_on = cycle >= 1
        open_hats = cycle >= 2
        octave_bass = cycle >= 3

        for root, chord in PROGRESSION:
            for beat in range(4):
                at = (beat_index + beat) * BEAT

                # --- bass: eighth notes, with an octave lift on the last pass
                for half in range(2):
                    note = root
                    if octave_bass and half == 1:
                        note = root[:-1] + str(int(root[-1]) + 1)
                    voice = cache.get(
                        ("bass", note),
                        lambda n=note: synth.tone(
                            BEAT * 0.46, synth.freq(n), shape="square",
                            amp=1.0, duty=0.5, release_share=0.45),
                    )
                    synth.add_into(master, voice,
                                   int((at + half * BEAT / 2) * synth.RATE), BASS_GAIN)

                # --- arpeggio: sixteenths climbing the chord
                if arp_on:
                    for step in range(4):
                        note = chord[(beat * 4 + step) % len(chord)]
                        voice = cache.get(
                            ("arp", note),
                            lambda n=note: synth.tone(
                                SIXTEENTH * 0.85, synth.freq(n), shape="square",
                                amp=1.0, duty=0.25, release_share=0.55),
                        )
                        synth.add_into(master, voice,
                                       int((at + step * SIXTEENTH) * synth.RATE), ARP_GAIN)

                # --- kit
                if beat in (0, 2):
                    synth.add_into(master, kick, int(at * synth.RATE), DRUM_GAIN)
                else:
                    synth.add_into(master, snare, int(at * synth.RATE), DRUM_GAIN * 0.8)
                for half in range(2):
                    hat = hat_open if (open_hats and half == 1) else hat_tight
                    synth.add_into(master, hat,
                                   int((at + half * BEAT / 2) * synth.RATE),
                                   DRUM_GAIN * 0.5)

            beat_index += 4

    master = synth.normalize(master, MUSIC_PEAK)

    # Taper the very ends to zero so the loop hand-over cannot click.
    edge = int(synth.RATE * 0.006)
    for i in range(edge):
        fade = i / edge
        master[i] *= fade
        master[-1 - i] *= fade
    return master


def duration_seconds():
    return len(PROGRESSION) * 4 * CYCLES * BEAT
