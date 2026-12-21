"""Text-first cuts. The model chooses emphasis, never chart values or file paths."""

import math
import re
import shutil
from pathlib import Path

from jsonschema import ValidationError
from PIL import Image, ImageOps

from pipeline import Production
from studio import read, save
from tools.audio_analysis import plain
from tools.direction import direct
from tools.render import render
from tools.score import score
from tools.script_text import check_copy

NUMBER = re.compile(
    r"[+−-]?[$€₽£]?(?:\d{1,3}(?:[ \u00a0\u202f]\d{3})+(?!\d)|\d+)(?:[.,]\d+)?"
    r"(?:[ \u00a0\u202f]?(?:(?:км|мин|час|кг|руб|сум|млн|млрд|градусов|мс|м|г|л|с)\b|[%₽€$]))?",
    re.IGNORECASE,
)
ICONS = {
    "gift": r"\b(?:подар(?:ок|к\w*)|бесплатн\w*)\b",
    "coffee": "коф|чай|капучино",
    "burger": "бургер|биг мак|комбо",
    "phone": "телефон|смартфон|экран",
    "clock": "врем|минут|час|сон|спать",
    "bolt": "свет|ток|энерг|заряд",
    "wallet": "цен|плат|эконом|бюджет|деньг|руб",
    "rocket": "космос|ракет|лун|планет",
    "heart": "серд|здоров",
    "cart": "магазин|покуп",
    "users": "люд|клиент|команд",
    "lock": "парол|безопас",
    "laptop": "компьютер|программ",
    "eye": "глаз|зрени|видим",
    "chart": "рост|рынок",
}


def copy_photos(paths, root):
    if len(paths) > 6:
        raise ValueError("До 6 фотографий на проект")
    for i, path in enumerate(paths, 1):
        if Path(path).stat().st_size > 5 * 1024**2:
            raise ValueError("Одна фотография может занимать до 5 МБ")
        try:
            with Image.open(path, formats=["PNG", "JPEG", "WEBP"]) as image:
                if image.width * image.height > 16000000 or getattr(image, "is_animated", False):
                    raise ValueError("Выберите статичное фото до 16 Мп")
                image.thumbnail((1800, 1800))
                clean = ImageOps.exif_transpose(image).convert("RGBA")
                clean.info.clear()
                clean.save(root / f"photo-{i}.png")
        except (OSError, Image.DecompressionBombError) as exc:
            raise ValueError("Не удалось прочитать PNG, JPEG или WebP") from exc


def beats(text):
    # Preserve all words, split long lines on whitespace and prefer sentence boundaries.
    parts = []
    if len(text) > 4096:
        raise ValueError("Сократите сценарий до 4096 знаков или разделите на выпуски")
    for sentence in re.split(r"(?<=[.!?…])\s+|\n+", text.strip()):
        words = sentence.split()
        if any(len(w) > 36 for w in words):
            raise ValueError("Разбейте длинные слова или ссылки (до 36 знаков)")
        while words:
            take = len(words)
            if len(" ".join(words)) > 108:
                take = 1
                while take < len(words) and len(" ".join(words[: take + 1])) <= 94:
                    take += 1
                take = next(
                    (j for j in range(take, 3, -1) if words[j - 1][-1] in ",;:"), take
                )
            parts.append(" ".join(words[:take]))
            words = words[take:]
    if not 1 <= len(parts) <= 32:
        raise ValueError(
            "Для короткого ролика нужно от 1 до 32 фрагментов. Разделите текст на выпуски."
        )
    return [{"id": f"s{i:02}", "source": p} for i, p in enumerate(parts, 1)]


def local_text(part):
    src = part["source"]
    if len(src) <= 43:
        return {"title": src, "detail": ""}
    words = src.split()
    split = next(
        (i for i in range(2, min(len(words), 9)) if words[i - 1][-1] in ",:;—"), 5
    )
    while split > 1 and len(" ".join(words[:split])) > 42:
        split -= 1
    while split > 1 and words[split - 1].casefold() in {
        "в", "на", "у", "за", "с", "из", "и", "не", "от", "до", "по", "к", "для", "вы", "мы", "что",
    }:
        split -= 1
    return {"title": " ".join(words[:split]), "detail": " ".join(words[split:])}


def chart(numbers):
    units = {re.sub(r"[\d.,\s+]", "", n).lower() for n in numbers}
    if len(units) != 1 or any(n.startswith(("-", "−")) for n in numbers):
        return []
    values = [
        float(re.search(r"\d+(?:[.,]\d+)?", "".join(n.split()))[0].replace(",", ".")) for n in numbers
    ]
    return [v / max(values) for v in values] if values and max(values) else []


def automatic(row, i, photos):
    src, nums = row["source"], row["numbers"]
    icon = next(
        (k for k, exp in ICONS.items() if re.search(exp, src, re.IGNORECASE)), "target"
    )
    labels = []
    if "?" in src:
        layout = "question"
    elif len(nums) == 1:
        layout = "stat"
    elif 2 <= len(nums) <= 3 and ";" in src:
        parts = src.split(":", 1)[-1].split(";")
        labels = [NUMBER.sub("", p).strip(" ,.:—–-") for p in parts]
        if (
            len(labels) == len(nums)
            and all(0 < len(x) <= 22 for x in labels)
            and all(len(NUMBER.findall(p)) == 1 for p in parts)
        ):
            prices = re.search(r"[$€₽£]|руб|сум", src)
            compare = re.match(r"сравн", src, re.IGNORECASE)
            layout = "bars" if (compare or not prices) and chart(nums) else "receipt"
        else:
            layout, labels = "focus", []
    elif (
        not nums
        and len(src.split(" → ")) in (2, 3)
        and all(0 < len(x) <= 22 for x in src.split(" → "))
    ):
        layout, labels = (
            "steps",
            [x.strip() for x in src.split(":", 1)[-1].split(" → ")],
        )
    else:
        layout = "focus" if i % 2 else "hero"
    return {
        "layout": layout,
        "labels": labels,
        "icon": icon,
        "photo": 1 + i % photos if photos else 0,
    }


def verify(result, rows, stage, photos):
    decisions = result["scenes"]
    if [x["id"] for x in decisions] != [r["id"] for r in rows]:
        raise ValidationError("Сохрани все id в исходном порядке")
    for item, row in zip(decisions, rows):
        nums = NUMBER.findall(row["source"])
        if stage == "board":
            check_copy(item["title"], item["detail"])
            if (
                not item["title"].strip()
                or NUMBER.findall(item["title"]) + NUMBER.findall(item["detail"]) != nums
            ):
                raise ValidationError(
                    f"{row['id']} Нужен заголовок и все исходные числа с единицами по порядку {nums}"
                )
        else:
            layout, labels = item["layout"], item["labels"]
            check_copy(*labels)
            if item["photo"] > photos or any(
                NUMBER.search(x) or not x.strip() for x in labels
            ):
                raise ValidationError("Проверь номер фото и подписи без цифр")
            if layout in ("bars", "receipt") and not (
                2 <= len(nums) == len(labels) <= 3
            ):
                raise ValidationError("Нужны 2–3 значения и столько же подписей")
            if layout == "bars" and not chart(nums):
                raise ValidationError(
                    "Для диаграммы нужны сопоставимые положительные величины"
                )
            if layout == "stat" and (len(nums) != 1 or len(labels) > 1):
                raise ValidationError("Для stat требуется одно число")
            if layout == "steps" and len(labels) < 2:
                raise ValidationError("Для steps нужны 2–3 шага")
    return decisions


class Editorial(Production):
    def concept(self, dest):
        if self.brief["planner"] == "foundry":
            script = read(self.file("script", "script.json"))
            beats(script["text"])
            save(
                dest / "visual_concept.json",
                self.model(
                    "concept",
                    profile="motion_concept",
                    script=script,
                    photos=self.brief["photos"],
                    language=self.brief["language"],
                ),
            )
            return
        save(
            dest / "visual_concept.json",
            {
                "approach": "local",
                "beats": beats(read(self.file("script", "script.json"))["text"]),
            },
        )

    def propose(self, stage, rows, dest, **context):
        photos = context.pop("photos", self.brief["photos"])
        output = []
        for i in range(0, len(rows), 6):
            batch = rows[i : i + 6]
            output.extend(
                self.model(
                    stage,
                    profile="motion_" + stage,
                    prior=output[-2:],
                    language=self.brief["language"],
                    check=lambda result, batch=batch: verify(
                        result, batch, stage, len(photos)
                    ),
                    scenes=batch,
                    photos=photos,
                    trace=dest / f"part-{i // 6 + 1}",
                    **context,
                )
            )
        return output

    def board(self, dest):
        parts = beats(plain(read(self.file("script", "script.json"))["text"]))
        if self.brief["planner"] == "foundry":
            decisions = self.propose(
                "board",
                parts,
                dest,
                concept=read(self.file("concept", "visual_concept.json")),
                direction=self.brief.get("direction"),
            )
        else:
            decisions = [local_text(p) for p in parts]
        rows = [
            {**p, **d, "numbers": NUMBER.findall(p["source"])}
            for p, d in zip(parts, decisions)
        ]
        save(dest / "storyboard.json", {"scenes": rows})

    def edit(self, dest):
        rows = read(self.file("board", "storyboard.json"))["scenes"]
        photos = len(self.brief["photos"])
        revision = self.brief.get("scene_revision")
        previous = {}
        if revision and revision["board"] == self.inputs["board"].name:
            previous = read(self.root / "versions" / revision["edit"] / "blocks.json")
            previous.pop(revision["scene"])
        fresh = [r for r in rows if r["id"] not in previous]
        if self.brief["planner"] == "foundry":
            result = self.propose(
                "edit",
                fresh,
                dest,
                direction=self.brief.get("edit_direction")
                or self.brief.get("direction"),
                revision=revision and revision["note"],
            )
            previous.update({v["id"]: v for v in result})
        else:
            for i, row in enumerate(rows):
                if row in fresh:
                    previous[row["id"]] = automatic(row, i, photos)
        save(dest / "blocks.json", previous)
        scenes = [{**r, **previous[r["id"]]} for r in rows]
        if self.brief["planner"] == "local":
            for scene in scenes:
                if (
                    scene["layout"] in ("steps", "bars", "receipt")
                    and ":" in scene["source"]
                ):
                    head = scene["source"].split(":", 1)[0].strip()
                    if head and not NUMBER.search(head):
                        scene.update(title=head, detail="")
        cta = self.brief.get("cta")
        if cta and cta.casefold().rstrip("!.") not in rows[-1]["source"].casefold():
            scenes.append(
                {
                    "id": "cta",
                    "title": cta,
                    "detail": "",
                    "layout": "cta",
                    "icon": "check",
                    "labels": [],
                    "numbers": [],
                    "photo": int(bool(photos)),
                }
            )
        start, fps = 0, self.brief["fps"]
        stat_index = 0
        for row in scenes:
            if row["layout"] == "stat":
                row["variant"] = stat_index % 3
                stat_index += 1
                if self.brief["planner"] == "local":
                    # The animated value completes the headline if it ends a short sentence.
                    before, after = row["source"].split(row["numbers"][0], 1)
                    offer = re.fullmatch(
                        r"\s*(?:вы\s+)?получ(?:ите|аете)\s+(.+?)\s+в подарок[.!]?", after, re.I
                    )
                    if offer and before.strip().casefold() == "при покупке от":
                        item = offer[1]
                        row.update(title="Подарок", detail=item[:1].upper() + item[1:],
                                   labels=["Покупка от"], threshold=True)
                    elif before.strip() and not after.strip(" .!"):
                        row.update(**local_text({"source": before.strip()}))
            if (
                row["layout"] == "receipt"
                and photos == len(row["labels"])
                and self.brief["planner"] == "local"
            ):
                row["thumbnails"] = True
            if photos >= 2 and row["layout"] in ("hero", "cta") and row["photo"]:
                # Use the selected subject in front. Other photos enter behind it.
                row["collage"] = [n for n in range(1, photos + 1) if n != row["photo"]][
                    :2
                ] + [row["photo"]]
            row["ratios"] = chart(row["numbers"]) if row["layout"] == "bars" else []
            size = len(row["title"]) + len(row["detail"]) + sum(map(len, row["labels"]))
            duration = max(3.25, 0.9 + size / 15, 2 + len(row["labels"]) * 0.65)
            length = math.ceil(duration * fps)
            row.update(startFrame=start, endFrame=start + length)
            start += length
        if start > fps * 180:
            raise ValueError(
                "Видео длиннее трёх минут. Разделите сценарий на два выпуска."
            )
        save(
            dest / "plan.json",
            {
                "profile": "editorial",
                "scenes": scenes,
                "fps": fps,
                "durationFrames": start,
                "soundtrack": self.brief["soundtrack"],
                "audioSeconds": start / fps,
            },
        )

    def render(self, dest):
        plan = read(self.file("edit", "plan.json"))
        direct(plan, self.root.name, self.brief.get("take", 0), self.brief.get("theme"))
        save(dest / "plan.json", plan)
        for i in range(1, len(self.brief["photos"]) + 1):
            shutil.copyfile(self.root / f"photo-{i}.png", dest / f"photo-{i}.png")
        wav = None
        if plan["soundtrack"] == "music":
            wav = dest / "score.wav"
            score(plan, wav, self.cancelled)
        render(plan, wav, dest, self.cancelled)
