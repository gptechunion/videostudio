"""A quiet original electric-piano arrangement under the unmodified speech track."""
import subprocess
import io
import wave

import numpy as np

from studio import CFG, save
from tools.render import binary

RATE = 48000


def write_audio(path, samples):
    with wave.open(path if hasattr(path, "write") else str(path), "wb") as stream:
        stream.setparams((2, 2, RATE, 0, "NONE", ""))
        stream.writeframes((np.clip(samples, -1, 1) * 32767).astype("<i2").tobytes())


def bed(count, cancelled):
    stereo = np.zeros((count, 2), dtype=np.float32)
    beat = 60 / 84
    progression = [(41, 53, 57, 60, 64), (40, 52, 55, 59, 62),
                   (38, 50, 53, 57, 60), (43, 50, 55, 59, 64)]
    def note(at, pitch, length, level, pan):
        offset = round(at * RATE)
        if offset >= count:
            return
        size = min(count - offset, round(length * RATE))
        t = np.arange(size) / RATE
        phase = 2 * np.pi * 440 * 2 ** ((pitch - 69) / 12) * t
        env = (1 - np.exp(-65 * t)) * np.exp(-3.8 * t / length) * np.minimum(1, (length-t)*8)
        sound = np.sin(phase + .22 * np.sin(2 * phase) * np.exp(-t*6)) + .1 * np.sin(phase*2.003)
        stereo[offset:offset + size] += (level * sound * env)[:, None] * np.sqrt([1 - pan, 1 + pan])

    for bar, start in enumerate(np.arange(0, count/RATE, beat * 4)):
        cancelled()
        bass, *chord = progression[bar % 4]
        note(start, bass, 3.2, .65, 0)
        for i, pitch in enumerate(chord):
            note(start + .024 * i, pitch, 3.9, .31, (i-1.5)*.32)
        for j, ix in enumerate(([1, 3, 2], [2, 0, 1], [0, 1, 3], [3, 2, 1])[bar % 4]):
            at = start + beat * (1.5, 2.25, 3.5)[j]
            note(at, chord[ix]+12, 1.28, .24, .28)
            note(at + beat*.75, chord[ix]+12, .93, .05, -.38)
    fade = min(count, RATE)
    stereo[:fade] *= np.linspace(0, 1, fade)[:, None]
    stereo[-fade:] *= np.linspace(1, 0, fade)[:, None]
    return stereo


def rms(signal):
    return float(np.sqrt(np.mean(np.square(signal))))


def mix_score(plan, voice, dest, cancelled):
    samples = round(plan["durationFrames"] * RATE / plan["fps"])
    raw = subprocess.check_output([binary("ffmpeg"), "-v", "error", "-i", str(voice),
                                   "-ac", "1", "-ar", str(RATE), "-c:a", "pcm_s16le", "-f", "wav", "-"], timeout=90)
    with wave.open(io.BytesIO(raw), "rb") as stream:
        speech = np.frombuffer(stream.readframes(samples), dtype="<i2").astype(np.float32) / 32768
    if not np.isfinite(speech).all() or rms(speech) < .0001:
        raise ValueError("Дорожка голоса пуста или содержит тишину")
    speech = np.pad(speech[:samples], (0, max(0, samples - len(speech))))
    music = bed(samples, cancelled)
    # Smooth sidechain: anticipate a word and release slowly between phrases.
    windows = np.pad(speech, (0, 960 - len(speech) % 960)).reshape(-1, 960)
    levels = (np.max(np.abs(windows), axis=1) > rms(speech)*.25).astype(float)
    smooth = np.convolve(np.pad(levels, 12, mode="edge"), np.hanning(25)/12, mode="valid")
    music *= np.interp(np.arange(samples)/960, np.arange(len(smooth)), 1 - .52*smooth)[:,None]
    gap = min(30, max(14, float(plan.get("design", {}).get("gap", CFG["render"].get("music_below_voice_db", 20)))))
    if rms(music) < 1e-7:
        raise ValueError("Не удалось создать музыкальную подложку")
    music *= rms(speech) / rms(music) * 10**(-gap/20)
    mix = speech[:,None] + music
    gain = min(1., .96 / np.max(np.abs(mix)))
    write_audio(dest / "music.wav", music * gain)
    write_audio(dest / "score.wav", mix * gain)
    save(dest / "mix.json", {"sampleRate": RATE, "seconds": samples/RATE,
         "musicBelowVoiceDb": round(20*np.log10(rms(speech)/rms(music)), 2),
         "peak": float(np.max(np.abs(mix))*gain)})
