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
    if ok and plan.get("profile") == "editorial":
        contact_sheet(plan,dest,cancelled)
    checklist = (STYLE / "QA.md").read_text("utf-8").splitlines()
    notes = [line.replace("- [ ]", "- [not checked]") for line in checklist if line.startswith("- [ ]")]
    notes[-1] = "- [" + ("pass" if ok else "fail") + "] MP4: кодек, размер, FPS, число кадров и аудиопоток (ffprobe.json)."
    (dest / "QA.md").write_text("# Контроль качества\n\n" + "\n".join(notes), encoding="utf-8")
    if not ok:
        raise ValueError("MP4 не прошёл проверку ffprobe")

def contact_sheet(plan, dest, cancelled):
    """Remotion's bundled ffmpeg lacks select/tile. Seek per scene and assemble with Pillow."""
    import io
    from PIL import Image
    scenes=plan["scenes"]
    columns=min(4,len(scenes))
    rows=(len(scenes)+columns-1)//columns
    grid=Image.new("RGB",(columns*274-4,rows*484-4),"#242527")
    report=[]
    ffmpeg=binary("ffmpeg")
    for i,scene in enumerate(scenes):
        cancelled()
        frame=scene["startFrame"]+int(.68*(scene["endFrame"]-scene["startFrame"]))
        cmd=[ffmpeg,"-v","error","-ss",str(frame/plan["fps"]),"-i",str(dest/"video.mp4"),
             "-frames:v","1","-f","image2pipe","-c:v","png","pipe:1"]
        with Image.open(io.BytesIO(subprocess.check_output(cmd,timeout=60))) as image:
            image.load()
            if i==0:
                image.convert("RGB").save(dest/"cover.jpg",quality=96)
            image.thumbnail((270,480))
            grid.paste(image,((i%columns)*274,(i//columns)*484))
            lo,hi=image.convert("L").getextrema()
            report.append({"id":scene["id"],"frame":frame,"contrastRange":hi-lo})
    grid.save(dest/"grid.jpg",quality=94)
    save(dest/"frames.json",report)
    blank=[r["id"] for r in report if r["contrastRange"]<12]
    if blank:
        raise ValueError("Однотонные контрольные кадры в сценах "+", ".join(blank))
