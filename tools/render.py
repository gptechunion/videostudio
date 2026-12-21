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


class FrameReviewError(ValueError):
    def __init__(self, issues, repairs):
        super().__init__("Проверьте motion.jpg. " + ", ".join(issues[:4]))
        self.repairs = repairs


def render(plan, wav, dest, cancelled):
    try:
        _render_once(plan, wav, dest, cancelled)
    except FrameReviewError as exc:
        if not plan.get("narrated") or not exc.repairs:
            raise
        cancelled()
        # One bounded retry, with the same voice, timing, pictures and approved copy.
        for scene in plan["scenes"]:
            if scene["id"] not in exc.repairs:
                continue
            scene["compactTitle"] = True
            if scene["layout"] == "question":
                scene.update(layout="hero", transition="sweep")
                scene.pop("circle", None)
                scene["motion"]["kind"] = "hero"
        save(dest / "frame-repair.json", {"scenes": sorted(exc.repairs), "reason": str(exc)})
        save(dest / "plan.json", plan)
        (dest / "video.mp4").unlink()
        _render_once(plan, wav, dest, cancelled)


def _render_once(plan, wav, dest, cancelled):
    with tempfile.TemporaryDirectory(dir=dest) as public:
        if wav is not None:
            shutil.copyfile(wav, Path(public) / ("score.wav" if plan.get("profile")=="editorial" else "voiceover.wav"))
        for image in dest.glob("photo-*.png"):
            shutil.copyfile(image, Path(public)/image.name)
        args = ["node", str(ROOT / "renderer/render.mjs"), str(dest / "plan.json"), public,
                str(dest / "video.mp4"), str(CFG["render"]["concurrency"]), ENV.get("VS_BROWSER_PATH") or shutil.which("chromium") or shutil.which("google-chrome") or ""]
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
          and (not any(x["codec_type"]=="audio" for x in probe["streams"]) if wav is None else
               any(x["codec_type"] == "audio" and abs(float(x["duration"])-plan["audioSeconds"]) < .12
                  for x in probe["streams"])))
    if ok:
        contact_sheet(plan,dest,cancelled)
    checklist = (STYLE / "QA.md").read_text("utf-8").splitlines()
    notes = [line.replace("- [ ]", "- [not checked]") for line in checklist if line.startswith("- [ ]")]
    notes[-1] = "- [" + ("pass" if ok else "fail") + "] MP4: кодек, размер, FPS, число кадров и аудиопоток (ffprobe.json)."
    (dest / "QA.md").write_text("# Контроль качества\n\n" + "\n".join(notes), encoding="utf-8")
    if not ok:
        raise ValueError("MP4 не прошёл проверку ffprobe")


def check_circle(image, spec):
    """Inspect the actual decoded pixels. A handle breaks the clean outer annulus."""
    import numpy as np
    x, y, r, stroke = (spec[k] for k in ("x", "y", "radius", "stroke"))
    reach = r + 44
    if not reach < x < image.width - reach or not reach < y < image.height - reach:
        raise ValueError("Контур круга выходит за границы кадра")
    region = image.crop((x-reach, y-reach, x+reach, y+reach)).convert("L")
    gray = np.asarray(region)
    ys, xs = np.ogrid[-reach:reach, -reach:reach]
    distance = np.hypot(xs + .5, ys + .5)
    edge = gray[(distance >= r-stroke+5) & (distance < r-5)]
    outside = gray[(distance > r+6) & (distance < reach)]
    if not edge.size or (edge > 78).sum() > 24:
        raise ValueError("Разрыв или смещение контура круга")
    if (outside < 70).sum() > 24:
        raise ValueError("Лишняя деталь снаружи круга")


def check_title_zone(image, *, white=False, outro=False, dark=False):
    """Measure ink in the dedicated title band of a centered narrated frame."""
    import numpy as np
    top, bottom = (850, 1188) if outro else (230, 600)
    pixels = np.asarray(image.crop((0, top, image.width, bottom)).convert("L"))
    if white and np.count_nonzero(pixels < 65) > 24:
        raise ValueError("На розовом фоне допустим только белый текст")
    _, x = np.where(pixels > 225 if white or dark else pixels < 55)
    if x.size < 50:
        raise ValueError("Не виден заголовок")
    margin = min(int(x.min()), image.width - 1 - int(x.max()))
    shift = abs(int(x.min()) + int(x.max()) + 1 - image.width) / 2
    if margin < 71 or shift > 26:
        raise ValueError(f"Проверьте поля заголовка и центрирование ({margin}px, {shift}px)")
    return {"margin": margin, "centerOffset": shift}


def contact_sheet(plan, dest, cancelled):
    """Seek to the settled entrance, reading phase and exit before the next transition."""
    import io
    from PIL import Image

    scenes = plan["scenes"]
    columns = min(4, len(scenes))
    rows = (len(scenes)+columns-1)//columns
    grid = Image.new("RGB", (columns*274-4,rows*484-4), "#242527")
    strip = Image.new("RGB", (3*164-4, len(scenes)*288-4), "#242527")
    report = []
    issues = []
    repairs = set()
    ffmpeg = binary("ffmpeg")
    fps = plan["fps"]
    for i, scene in enumerate(scenes):
        start, end = scene["startFrame"], scene["endFrame"]
        frames = [start + round(.85*fps), start + int(.68*(end-start)), end - max(1,round(.5*fps))]
        if end - start < 2 * fps:
            frames = [start + int((end - start) * p) for p in (.3, .55, .75)]
        motion = scene.get("motion", {})
        # Check data after the final spoken amount, outside the wipe into the next shot.
        if motion.get("cues") and motion["kind"] in ("receipt", "total", "bars", "stat"):
            settled = start + round((motion["cues"][-1] + .32) * fps)
            frames[1] = max(frames[1], min(settled, end - round(.24 * fps)))
            frames[2] = max(frames[1], frames[2])
        for j, frame in enumerate(frames):
            cancelled()
            cmd = [ffmpeg, "-v", "error", "-ss", str(max(0, (frame-.2)/fps)), "-i", str(dest/"video.mp4"),
                   "-frames:v", "1", "-f", "image2pipe", "-c:v", "png", "pipe:1"]
            with Image.open(io.BytesIO(subprocess.check_output(cmd,timeout=60))) as image:
                image.load()
                entry = {"id":scene["id"], "frame":frame, "phase":["enter","read","hold"][j]}
                if plan.get("narrated") and j == 1:
                    try:
                        template = plan.get("design", {}).get("template", "namo")
                        pink = template == "namo" and scene.get("accent") == "#ff368b"
                        entry["heading"] = check_title_zone(
                            image, white=pink and scene["layout"] == "question",
                            dark=template in ("premium", "tech", "news"),
                            outro=scene.get("subscribe", False))
                        if pink and scene["layout"] in ("question", "stat") and scene.get("motion", {}).get("kind") != "total":
                            if scene["layout"] == "question":
                                bounds = (92, 245, 988, 800)
                            elif motion.get("items") or scene.get("photo"):
                                bounds = (205, 865, 875, 1025)
                            else:
                                bounds = (205, 1050, 875, 1270)
                            histogram = image.crop(bounds).convert("L").histogram()
                            if sum(histogram[:65]) > 24 or sum(histogram[225:]) < 50:
                                raise ValueError("На розовом фоне нужен белый текст")
                            entry["pinkText"] = "white"
                    except ValueError as exc:
                        issues.append(f"{scene['id']} ({frame}) {exc}")
                        if not scene.get("subscribe") and ("центрирование" in str(exc) or scene["layout"] == "question"):
                            repairs.add(scene["id"])
                if scene.get("layout") == "question":
                    try:
                        check_circle(image, scene["circle"])
                        entry["circle"] = "ok"
                    except ValueError as exc:
                        entry["circle"] = str(exc)
                        repairs.add(scene["id"])
                        issues.append(f"{scene['id']} ({frame}) {exc}")
                if j == 1:
                    if i == 0:
                        image.convert("RGB").save(dest/"cover.jpg", quality=96)
                    image.thumbnail((270,480))
                    grid.paste(image, ((i%columns)*274,(i//columns)*484))
                image.thumbnail((160,284))
                strip.paste(image, (j*164,i*288))
                lo, hi = image.convert("L").getextrema()
                entry["contrastRange"] = hi-lo
                if hi-lo < 12:
                    issues.append(f"{scene['id']} ({frame}) однотонный кадр")
                report.append(entry)
    grid.save(dest/"grid.jpg", quality=94)
    strip.save(dest/"motion.jpg", quality=91)
    save(dest/"frames.json", report)
    if issues:
        raise FrameReviewError(issues, repairs)
