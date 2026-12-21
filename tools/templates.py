"""Local page presets. Projects embed a private snapshot, never a live reference."""
import base64
from io import BytesIO
import re
from uuid import uuid4

from filelock import FileLock
from PIL import Image, ImageOps
from studio import ROOT, read, save

CATALOG = read(ROOT / "renderer/src/templates.json")
VOICES = ("", "ru-RU-DmitryNeural", "ru-RU-SvetlanaNeural")


def pages(root):
    path = root / "pages.json"
    return read(path) if path.exists() else {}


def logo_png(value):
    if not value:
        return ""
    if not isinstance(value, str) or len(value) > 3000000:
        raise ValueError("Выберите логотип до 2 МБ.")
    try:
        with Image.open(BytesIO(base64.b64decode(value, validate=True)), formats=["PNG","JPEG","WEBP"]) as im:
            if im.width * im.height > 16000000 or im.is_animated:
                raise ValueError
            im.thumbnail((192,192), Image.Resampling.LANCZOS)
            buf = BytesIO()
            ImageOps.exif_transpose(im).convert("RGBA").save(buf, format="PNG")
            return base64.b64encode(buf.getvalue()).decode("ascii")
    except (OSError, ValueError, Image.DecompressionBombError) as exc:
        raise ValueError("Нужен статичный логотип PNG, JPEG или WebP до 16 Мп.") from exc


def update_page(root, data):
    root.mkdir(parents=True, exist_ok=True)
    with FileLock(str(root / ".pages.lock"), timeout=5):
        records = pages(root)
        key = data.get("id", "")
        if not isinstance(key, str) or key and key not in records:
            raise ValueError("Страница не найдена. Обновите список.")
        if data.get("delete") is True:
            if not key:
                raise ValueError("Выберите страницу.")
            del records[key]
        else:
            name, cta = data.get("name"), data.get("cta", "Подпишитесь")
            if any(not isinstance(v, str) or not v.strip() or len(v)>32 or re.search(r"[\x00-\x1f<>*]", v)
                   for v in (name, cta)):
                raise ValueError("Укажите название и финальную фразу длиной до 32 знаков.")
            if any(p["name"].casefold() == name.strip().casefold() and k != key for k,p in records.items()):
                raise ValueError("Такое название уже есть.")
            template, voice, gap = data.get("template"), data.get("voice", ""), data.get("gap",20)
            if not isinstance(template,str) or template not in CATALOG or voice not in VOICES or gap not in (17,20,25):
                raise ValueError("Проверьте оформление и параметры звука.")
            key = key or uuid4().hex
            records[key] = dict(id=key, name=name.strip(), template=template, voice=voice,
                                gap=gap, cta=cta.strip(), logo=logo_png(data.get("logo","")))
        save(root / "pages.json", records)
        return dict(id=key, pages=list(records.values()))


def snapshot(root, page_id, template):
    page = pages(root).get(page_id) if page_id else {}
    if page is None:
        raise ValueError("Страница удалена. Обновите страницу студии.")
    template = template or page.get("template", "namo")
    if template not in CATALOG:
        raise ValueError("Неизвестный шаблон.")
    return dict(page, template=template)
