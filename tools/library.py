"""Keep a readable local copy of each approved video without touching the render."""
import hashlib
import re
import shutil
import tempfile
from pathlib import Path

from filelock import FileLock

from studio import read, save


def filename(text):
    text = re.sub(r"^\s*(?:#+\s*|Тема:\s*)", "", text, flags=re.I)
    text = re.split(r"[?!\n]|\.\s", text, maxsplit=1)[0]
    text = re.sub(r'[<>:"/\\|?*\x00-\x1f]', " ", text)
    text = " ".join(text.split()).strip(" .")
    if len(text) > 72:
        text = text[:73].rsplit(" ", 1)[0][:72].rstrip(" ,.—-")
    if not text or re.match(r"^(?:CON|AUX|NUL|PRN|COM\d|LPT\d)(?:\.|$)", text, re.I):
        return "Видео"
    return text[0].upper() + text[1:]


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def collect(root, state, workspace, name=None):
    if state["status"] != "complete" or any(
        state["approved"].get(stage) != state["done"][stage]["version"]
        for stage in state["brief"]["review"]
    ):
        raise ValueError("Сначала завершите сборку и проверку видео.")
    movie = Path(state["artifacts"]["video.mp4"])
    if not movie.resolve().is_relative_to(root.resolve()):
        raise ValueError("Видео находится вне папки проекта.")
    studio = state["brief"].get("profile") == "studio"
    folder = workspace / ("Готовые видео" if studio else "Архив")
    folder.mkdir(parents=True, exist_ok=True)
    record = root / "library.json"
    with FileLock(str(root.parent / ".library.lock"), timeout=15):
        old = read(record) if record.exists() else {}
        base = filename(name or old.get("title") or state["brief"].get("title")
                        or state["brief"].get("topic") or "Моя озвучка")
        if old and name and base != old["title"]:
            raise ValueError("У проекта уже есть название в папке студии.")
        target = folder / (base + ".mp4")
        index = 1
        while target.exists() or target.is_symlink():
            if (not target.is_symlink() and target.is_file() and old.get("title") == target.stem
                    and digest(target) == old.get("hash")):
                if old.get("version") == state["done"]["render"]["version"]:
                    return target
                break
            index += 1
            target = folder / f"{base} ({index}).mp4"
        with tempfile.NamedTemporaryFile(dir=folder, delete=False) as out:
            tmp = Path(out.name)
        try:
            shutil.copyfile(movie, tmp)
            checksum = digest(tmp)
            tmp.replace(target)
        finally:
            tmp.unlink(missing_ok=True)
        save(record, dict(title=target.stem, hash=checksum, version=state["done"]["render"]["version"]))
        return target
