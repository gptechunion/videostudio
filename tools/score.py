"""120 BPM synth bed with accents timed to cuts. Stereo 48 kHz PCM."""

import wave

import numpy as np


def score(plan, path, cancelled):
    rate = 48000
    count = round(rate * plan["durationFrames"] / plan["fps"])
    mix = np.zeros((count, 2), dtype=np.float32)
    theme = plan.get("direction", {}).get("theme", 0)
    rng = np.random.default_rng(312 + theme)

    def add(at, signal, pan=0.0):
        start = round(at * rate)
        if start >= count:
            return
        block = mix[start : start + len(signal)]
        block += signal[: len(block), None] * np.sqrt([1 - pan, 1 + pan])

    def note(at, pitch, level, length, pan=0.0):
        t = np.arange(round(length * rate)) / rate
        phase = 2 * np.pi * 440 * 2 ** ((pitch - 69) / 12) * t
        tone = np.sin(
            phase + 0.43 * np.sin(phase * 2) * np.exp(-t * 13)
        ) + 0.18 * np.sin(phase * 2)
        envelope = (
            np.minimum(1, t * 200) * np.minimum(1, (length - t) * 18) * np.exp(-t * 2.9)
        )
        add(at, level * tone * envelope, pan)

    chords = [
        (29, [56, 60, 63, 67]),
        (34, [56, 60, 62, 65]),
        (27, [55, 58, 62, 65]),
        (32, [55, 58, 60, 63]),
    ]
    for bar in range(0, count // rate + 1, 2):
        cancelled()
        bass, chord = chords[(bar // 2 + theme) % 4]
        if theme == 1:
            chord = chord[1:] + [chord[0] + 12]
        if theme == 2:
            chord = [chord[0], chord[2], chord[-1] + 12]
        for beat in [(0, 0.75, 1.375), (0, 0.625, 1.5), (0, 1.25)][theme]:
            for i, key in enumerate(chord):
                note(
                    bar + beat + 0.009 * i,
                    key,
                    0.039,
                    0.6 if not beat else 0.29,
                    (i - 1.5) * 0.27,
                )
        for beat, offset in [(0, 0), (0.75, 12), (1.25, 7)]:
            note(bar + beat, bass + offset, 0.16, 0.38)
        for beat in (0, 1.25):
            t = np.arange(14400) / rate
            add(
                bar + beat,
                0.29
                * np.sin(2 * np.pi * (49 * t + 3 * (1 - np.exp(-38 * t))))
                * np.exp(-13 * t),
            )
        for i in range(1, 8):
            t = np.arange(4800) / rate
            add(
                bar + i * 0.25,
                np.diff(rng.normal(size=4801))
                * np.exp(-t * 60)
                * (0.044 if i in (2, 6) else 0.013),
                0.23,
            )
    for i, scene in enumerate(plan["scenes"]):
        start = scene["startFrame"] / plan["fps"]
        if i and scene.get("transition") == "iris":
            note(start - 0.15, 64, 0.09, 0.31)
            note(start, 76, 0.075, 0.26)
        elif i:
            noise = np.convolve(rng.normal(size=19200), np.ones(12) / 12, mode="same")
            add(
                start - 0.2,
                noise * np.hanning(len(noise)) ** 2 * 0.16,
                (-1) ** i * 0.45,
            )
        for j in range(max(1, len(scene["labels"]))):
            note(start + 0.38 + j * 0.39, [72, 75, 79][j], 0.095, 0.41, j * 0.21)
        if scene["layout"] == "cta":
            note(start + 1.48, 84, 0.09, 0.52)
    mix[-rate:] *= np.linspace(1, 0, rate)[:, None]
    with wave.open(str(path), "wb") as wav:
        wav.setparams((2, 2, rate, 0, "NONE", ""))
        wav.writeframes((np.tanh(mix * 1.65) * 29000).astype("<i2").tobytes())
