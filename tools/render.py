import json
import os
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

from studio import CFG, ENV, ROOT, STYLE, TOKENS, save


def binary(name):
    path = shutil.which(name)
    if path:
        return path
    ext = ".exe" if os.name == "nt" else ""
    candidates = list((ROOT / "renderer/node_modules/@remotion").glob(f"compositor-*/{name}{ext}"))
    if len(candidates) != 1:
        raise ValueError(f"Нужен {name} в PATH или локальные зависимости renderer")
    return str(candidates[0])


def normalize_for_stt(src, dest):
    subprocess.run([binary("ffmpeg"), "-v", "error", "-i", str(src), "-ar", "16000", "-ac", "1",
                    "-c:a", "pcm_s16le", str(dest)], check=True, timeout=300)


def render(plan, wav, dest, cancelled):
    with tempfile.TemporaryDirectory(dir=dest) as public:
        shutil.copyfile(wav, Path(public) / "voiceover.wav")
        args = ["node", str(ROOT / "renderer/render.mjs"), str(dest / "plan.json"), public,
                str(dest / "video.mp4"), str(CFG["render"]["concurrency"]), ENV.get("VS_BROWSER_PATH") or ""]
        with (dest / "render.log").open("w", encoding="utf-8") as log:
            proc = subprocess.Popen(args, cwd=ROOT / "renderer", stdout=log, stderr=subprocess.STDOUT,
                                    start_new_session=os.name != "nt")
            deadline = time.monotonic() + CFG["render"]["timeout_seconds"]
            try:
                while proc.poll() is None:
                    cancelled()
                    if time.monotonic() > deadline:
                        raise TimeoutError("Истекло время рендера")
                    time.sleep(.5)
            finally:
                if proc.poll() is None:
                    if os.name == "nt":
                        subprocess.run(["taskkill", "/T", "/F", "/PID", str(proc.pid)], capture_output=True)
                    else:
                        import signal
                        os.killpg(proc.pid, signal.SIGKILL)
                    proc.wait()
        if proc.returncode:
            raise ValueError(f"Ошибка Remotion, см. {dest / 'render.log'}")
    info = subprocess.check_output([binary("ffprobe"), "-v", "error", "-show_streams", "-show_format",
                                    "-of", "json", str(dest / "video.mp4")])
    probe = json.loads(info)
    save(dest / "ffprobe.json", probe)
    video = next(x for x in probe["streams"] if x["codec_type"] == "video")
    from fractions import Fraction
    ok = (video["codec_name"] == "h264" and video["width"] == TOKENS["canvas"]["width"]
          and video["height"] == TOKENS["canvas"]["height"] and Fraction(video["avg_frame_rate"]) == plan["fps"]
          and int(video["nb_frames"]) == plan["durationFrames"]
          and any(x["codec_type"] == "audio" and abs(float(x["duration"])-plan["audioSeconds"]) < .12
                  for x in probe["streams"]))
    checklist = (STYLE / "QA.md").read_text("utf-8").splitlines()
    notes = [line.replace("- [ ]", "- [not checked]") for line in checklist if line.startswith("- [ ]")]
    notes[-1] = "- [" + ("pass" if ok else "fail") + "] MP4: кодек, размер, FPS, число кадров и аудиопоток (ffprobe.json)."
    (dest / "QA.md").write_text("# Контроль качества\n\n" + "\n".join(notes), encoding="utf-8")
    if not ok:
        raise ValueError("MP4 не прошёл проверку ffprobe")
