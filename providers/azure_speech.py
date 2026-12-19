import json
import subprocess
import tempfile
import threading
from datetime import timedelta
from pathlib import Path

from studio import required
from tools.validation import wav_info


def config(language):
    import azure.cognitiveservices.speech as sdk
    cfg = sdk.SpeechConfig(subscription=required("VS_SPEECH_KEY"), region=required("VS_SPEECH_REGION"))
    cfg.speech_recognition_language = language
    return sdk, cfg


def synthesize(ssml, output, language, usage):
    sdk, cfg = config(language)
    cfg.set_speech_synthesis_output_format(sdk.SpeechSynthesisOutputFormat.Riff48Khz16BitMonoPcm)
    # The SDK cancels with ServiceTimeout when a slow region streams slower than real time; a file render can wait.
    cfg.set_property(sdk.PropertyId.SpeechSynthesis_RtfTimeoutThreshold, "100")
    cfg.set_property(sdk.PropertyId.SpeechSynthesis_FrameTimeoutInterval, "120000")
    boundaries = []
    def capture(evt):
        if evt.boundary_type == sdk.SpeechSynthesisBoundaryType.Word:
            start = evt.audio_offset / 10_000_000
            duration = evt.duration.total_seconds() if isinstance(evt.duration, timedelta) else evt.duration / 10_000_000
            boundaries.append({"text": evt.text, "start": start, "end": start + duration})

    def run():
        synth = sdk.SpeechSynthesizer(speech_config=cfg, audio_config=None)
        synth.synthesis_word_boundary.connect(capture)
        usage("speech_characters", len(ssml))
        return synth.speak_ssml_async(ssml).get()

    result = run()
    compressed = False
    # A slow region may time out a long synthesis: retry, alternating PCM and a smaller MP3 transfer.
    for attempt in range(3):
        if not (result.reason != sdk.ResultReason.SynthesizingAudioCompleted and result.cancellation_details
                and result.cancellation_details.error_code == sdk.CancellationErrorCode.ServiceTimeout):
            break
        boundaries.clear()
        compressed = attempt % 2 == 0
        cfg.set_speech_synthesis_output_format(sdk.SpeechSynthesisOutputFormat.Audio24Khz48KBitRateMonoMp3
                                               if compressed else sdk.SpeechSynthesisOutputFormat.Riff48Khz16BitMonoPcm)
        result = run()
    if result.reason != sdk.ResultReason.SynthesizingAudioCompleted:
        raise ValueError(f"Azure Speech TTS: {result.reason}, {result.cancellation_details.error_code}")
    if compressed:
        from tools.render import binary
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "voice.mp3"
            source.write_bytes(result.audio_data)
            subprocess.run([binary("ffmpeg"), "-v", "error", "-i", str(source), "-ar", "48000",
                            "-ac", "1", "-c:a", "pcm_s16le", str(output)], check=True, timeout=300)
    else:
        output.write_bytes(result.audio_data)
    if not boundaries:
        raise ValueError("Azure Speech не вернул границы слов")
    return boundaries


def recognize(path, language, usage):
    """Recognize a PCM 16 kHz mono WAV continuously, including multi-utterance files."""
    sdk, cfg = config(language)
    cfg.request_word_level_timestamps()
    cfg.output_format = sdk.OutputFormat.Detailed
    rec = sdk.SpeechRecognizer(speech_config=cfg, audio_config=sdk.audio.AudioConfig(filename=str(path)))
    finished = threading.Event()
    words, errors = [], []

    def received(evt):
        if evt.result.reason == sdk.ResultReason.RecognizedSpeech:
            try:
                best = json.loads(evt.result.json)["NBest"][0]
                for word in best["Words"]:
                    start = word["Offset"] / 10_000_000
                    words.append({"text": word["Word"], "start": start,
                                  "end": start + word["Duration"] / 10_000_000})
            except (ValueError, KeyError, IndexError) as exc:
                errors.append(str(exc))

    def cancelled(evt):
        details = evt.cancellation_details
        if details and details.reason == sdk.CancellationReason.Error:
            errors.append(str(details.code))
        finished.set()

    rec.recognized.connect(received)
    rec.canceled.connect(cancelled)
    rec.session_stopped.connect(lambda _: finished.set())
    seconds = wav_info(path)["seconds"]
    usage("recognition_seconds", seconds)
    rec.start_continuous_recognition_async().get()
    try:
        if not finished.wait(seconds * 2 + 60):
            raise TimeoutError("Azure Speech STT timeout")
    finally:
        rec.stop_continuous_recognition_async().get()
    if errors or not words:
        raise ValueError(f"Azure Speech STT: {errors or 'нет распознанных слов'}")
    return words
