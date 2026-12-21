"""Centered Editorial cuts anchored to Azure word boundaries."""
import math
import re
import shutil
from difflib import SequenceMatcher

from jsonschema import ValidationError
from tools.headings import stems

from studio import ROOT, read, save
from tools.motion import direct_motion
from tools.audio_analysis import captions, plain
from tools.editorial import Editorial, NUMBER, beats, chart, verify
from tools.render import render
from tools.soundtrack import mix_score
from tools.spoken_amounts import screen_amounts
from tools.product_art import direct_products, inventory, prepare_art, visual_notes


def letters(text):
    return re.sub(r"[^\w]", "", plain(text).casefold().replace("ё", "е"))


def spoken_beats(text, audio, fps):
    """Anchor to the next matching spoken word, allowing normalized numbers and split words."""
    parts = beats(plain(text))
    words = audio["words"]
    if audio["seconds"] > 180:
        raise ValueError("Дорожка длиннее трёх минут. Разделите текст на выпуски.")
    # Align characters so that the punctuation, currency and hyphenation of the source can differ.
    source = "".join(letters(p["source"]) for p in parts)
    spoken = "".join(letters(w["text"]) for w in words)
    if not source or not spoken:
        raise ValueError("В сценарии или в голосе нет слов")
    owner = [i for i, w in enumerate(words) for _ in letters(w["text"])]
    matches = SequenceMatcher(None, source, spoken, autojunk=False).get_matching_blocks()
    if sum(m.size for m in matches) < .65 * len(source):
        raise ValueError("Не удалось сопоставить слова с дорожкой. Проверьте произношение и текст.")
    anchors = {m.a + j: owner[m.b + j] for m in matches for j in range(m.size)}
    cuts, pos = [], 0
    total = math.ceil(audio["seconds"] * fps)
    for part in parts:
        end = pos + len(letters(part["source"]))
        idx = next((anchors[j] for j in range(pos, end) if j in anchors), None)
        start = round(words[idx]["start"] * fps) if idx is not None and cuts else 0
        # A short sentence isn't a separate slide. Keep its words with the neighbouring idea.
        # Short price calls need their own product shot, including spoken rubles.
        price_cut = cuts and NUMBER.search(screen_amounts(cuts[-1]["source"]))
        minimum = (1.15 if price_cut else 1.65) * fps
        if cuts and (idx is None or start - cuts[-1]["startFrame"] < minimum or total - start < 1.65 * fps):
            cuts[-1]["source"] += " " + part["source"]
        else:
            cuts.append(dict(id=f"s{len(cuts)+1:02}", source=part["source"], startFrame=start))
        pos = end
    for i in range(len(cuts)-2, -1, -1):
        if (cuts[i+1]["startFrame"]-cuts[i]["startFrame"] < 2*fps
                and not NUMBER.search(screen_amounts(cuts[i]["source"])) and "?" not in cuts[i]["source"]):
            cuts[i+1]["startFrame"] = cuts[i]["startFrame"]
            cuts[i+1]["source"] = cuts[i]["source"] + " " + cuts[i+1]["source"]
            cuts.pop(i)
    for i, row in enumerate(cuts):
        row["id"] = f"s{i+1:02}"
        row["endFrame"] = cuts[i + 1]["startFrame"] if i + 1 < len(cuts) else total
    return cuts


def clean_copy(scene):
    """One copy of each amount. Charts own their labels and a stat owns its number."""
    title, detail = scene["title"], scene["detail"]
    layout = scene["layout"]
    if layout in ("bars", "receipt", "stat"):
        def strip_amounts(s):
            return " ".join(NUMBER.sub("", s).strip(" .,;:—–-").split())
        if layout == "stat":
            # Do not leave holes inside a sentence or silently drop the qualification.
            value = scene["numbers"][0]
            for field in (title, detail):
                if value in field and field.split(value, 1)[1].strip(" .!?"):
                    scene["layout"] = "focus"
                    return
            title, detail = strip_amounts(title), strip_amounts(detail)
            if not title:
                title, detail = detail, ""
        else:
            if NUMBER.search(title):
                scene["layout"] = "focus"
                return
            if NUMBER.search(detail):
                detail = ""
    if letters(title) == letters(detail):
        detail = ""
    if title:
        scene.update(title=title, detail=detail)
    else:
        scene["layout"] = "focus"


def screen_rows(rows):
    """Keep the measured transcript intact. Board and editor share one numeric representation."""
    previous = []
    for row in rows:
        source = screen_amounts(row["source"], previous)
        previous = NUMBER.findall(source)
        yield dict(row, source=source, numbers=previous)


def validate_titles(result, rows):
    if [x["id"] for x in result["scenes"]] != [r["id"] for r in rows]:
        raise ValidationError("Верни ровно эти сцены в порядке " + ", ".join(r["id"] for r in rows))
    for item, row in zip(result["scenes"], rows):
        title, detail = (plain(" ".join(item[k].replace("*","").split())) for k in ("title", "detail"))
        nums = NUMBER.findall(row["source"])
        title, detail = screen_amounts(title), screen_amounts(detail)
        if len(nums) == 1 and "почти" in row["source"].casefold() and "почти" not in (title+" "+detail).casefold():
            raise ValidationError(f"{row['id']} Сохрани оговорку «почти» перед {nums[0]}")
        if len(nums) == 1 and NUMBER.findall(title) == NUMBER.findall(detail) == nums:
            # Some models repeat the same amount in both fields.
            title = re.sub(r"(?:^| )(?:от|до|за|на|из|в|по)$", "", NUMBER.sub("", title).strip(" .,:—-"), flags=re.I)
        if len(nums) == 1 and re.search(r"при покупке от .+ в подарок", row["source"], re.I):
            title, detail = "Подарок", "При покупке от " + nums[0]
        if not title or len(title.split()) > 6 or title.casefold() in {"пример","итог","предложение","хук","сценарий"}:
            raise ValidationError(f"{row['id']} Назови предмет коротко, до шести слов")
        # An exact single price is rendered by the studio. A model may have
        # repeated the comparison price from visual notes in its proposed detail.
        if (len(nums) == 1 and not NUMBER.search(title)
                and re.fullmatch(r"[$€]\d[\d .,]*|\d[\d .,]* (?:сум|₽)", nums[0])
                and re.search(r"\bза\s+" + re.escape(nums[0]) + r"(?!\d)", row["source"], re.I)
                and not re.search(r"\b(?:почти|около|от|до|не|только|если|всего|вместо|примерно)\b",
                                  row["source"], re.I)
                and len(NUMBER.findall(detail)) > 1 and nums[0] in NUMBER.findall(detail)):
            detail = nums[0]
        # A new field is never a unit suffix ("10" + "С приятным чувством").
        actual = NUMBER.findall(title) + NUMBER.findall(detail)
        if actual != nums:
            expected = ", ".join(nums) if nums else "без цифр"
            raise ValidationError(f"{row['id']} Числа в титрах должны совпадать со сценарием. "
                                  f"Ожидается {expected}, получено {', '.join(actual) or 'без цифр'}.")
        item.update(title=title, detail=detail)
    return verify(result, rows, "board", 0)


def fit_layouts(result, quantities, photo_count=0):
    """A qualitative comparison has no bar lengths. Keep the verified title and explanatory text."""
    if not isinstance(result, dict) or not isinstance(result.get("scenes"), list):
        return result
    for item in result["scenes"]:
        if not isinstance(item, dict) or not isinstance(item.get("id"), str):
            continue
        # References outside the attachment list cannot be rendered. Keep the scene's icon.
        if type(item.get("photo")) is int and item["photo"] > photo_count:
            item["photo"] = 0
        nums = quantities.get(item["id"])
        layout = item.get("layout")
        if nums is None or layout not in ("bars", "receipt", "stat"):
            continue
        if layout == "stat" and len(nums) == 1:
            continue
        if layout in ("bars", "receipt") and 2 <= len(nums) <= 3 and (layout != "bars" or chart(nums)):
            continue
        item.update(layout="stat" if len(nums) == 1 else "focus", labels=[])
    return result


def number_list(scenes):
    """Show progress only for a complete, explicitly enumerated list in the narration."""
    ordinals = "первое второе третье четвертое пятое шестое седьмое восьмое девятое десятое".split()
    numbered = []
    for row in scenes:
        prefix, sep, _ = row["source"].partition(":")
        word = prefix.strip().casefold().replace("ё", "е")
        if sep and word.endswith("ое") and word not in ordinals and numbered:
            return
        if sep and word in ordinals:
            if ordinals.index(word) != len(numbered) or row["numbers"]:
                return
            numbered.append(row)
    if len(numbered) >= 3:
        for i, row in enumerate(numbered, 1):
            row["detail"] = f"{i} из {len(numbered)}"


def subscription_outro(plan, words):
    """Use a spoken call when available. Otherwise preserve the conclusion and add a music-only tail."""
    last = plan["scenes"][-1]
    source = last["source"]
    cue = re.search(
        r"(?:^|[.!?…]\s+)(?:(?:если )?(?:за)?хотите (?:узнать|увидеть|получать) [^.!?…\d]{1,64}?[—–,]\s*)?"
        r"(?:(?:и|а ещё|так что|поэтому|пожалуйста|тогда|обязательно)[, ]+\s*)*"
        r"(?:подпишись|подпишитесь|подписывайся|подписывайтесь|"
        r"не забуд(?:ь|ьте)\s+подписаться)\b", source, re.I)
    if last.get("subscribe"):
        return
    if cue and NUMBER.search(source[cue.start():]):
        cue = None
    if cue and cue.start():
        # Very short closing sentences can be joined to the previous scene.
        # Retain the previous shot until the actual request is spoken.
        fps = plan["fps"]
        start = next((round(w["start"] * fps) for w in reversed(words)
                      if letters(w["text"]) in {"подпишись", "подпишитесь", "подписывайся",
                                                "подписывайтесь", "подписаться"}), None)
        if start is None or min(start-last["startFrame"], last["endFrame"]-start) < .85*fps:
            cue = None
    if not cue:
        start = plan["durationFrames"]
        plan["durationFrames"] += 3 * plan["fps"]
        last = dict(id="cta", source="", startFrame=start, endFrame=plan["durationFrames"])
        plan["scenes"].append(last)
    elif cue.start():
        split = cue.start()+1
        last.update(endFrame=start, source=source[:split].strip())
        if re.search(r"подпиш|подписыва", last["detail"], re.I) and not NUMBER.search(last["detail"]):
            last["detail"] = ""
        last = dict(id="cta", source=source[split:].strip(), startFrame=start, endFrame=plan["durationFrames"])
        plan["scenes"].append(last)
    if "fps" in plan:
        # Give the cursor time to complete the click even after a short spoken CTA.
        end = max(last["endFrame"], last["startFrame"] + 3 * plan["fps"])
        plan.update(durationFrames=end, audioSeconds=end / plan["fps"])
        last["endFrame"] = end
    last.pop("circle", None)
    last.update(layout="cta", subscribe=True, title="Подпишитесь", detail="", icon="check",
                labels=[], numbers=[], ratios=[], photo=0, accent="#b6ef43", composition=0,
                entrance="unfold", transition="iris")


class Narrated(Editorial):
    def concept(self, dest):
        from studio import ENV
        script = read(self.file("script", "script.json"))
        beats(script["text"])
        photos, _ = inventory(script["text"], self.brief["photos"])
        save(dest / "visual_concept.json", self.model(
            "concept", profile="motion_concept", script=script, photos=photos,
            request_images=bool(ENV.get("VS_IMAGE_DEPLOYMENT") and not self.brief["photos"]),
            language=self.brief["language"]))

    def board(self, dest):
        audio = read(self.file("voice", "audio_analysis.json"))
        script = read(self.file("script", "script.json"))["text"]
        rows = spoken_beats(script, audio, self.brief["fps"])
        graphic_rows = list(screen_rows(rows))
        concept = read(self.file("concept", "visual_concept.json"))
        photos = prepare_art(script, self.brief["photos"], concept, dest, self.usage, self.cancelled)
        for row, graphic in zip(rows, graphic_rows):
            graphic["visual"] = visual_notes(row["source"], concept["beats"])
        decisions = []
        for i in range(0, len(rows), 6):
            batch = graphic_rows[i:i+6]
            decisions.extend(self.model("board", profile="motion_board", scenes=batch, prior=decisions[-2:],
                check=lambda result: validate_titles(result, batch), trace=dest / f"part-{i//6+1}",
                approach=concept["approach"], photos=photos, language=self.brief["language"],
                constraints="Только переданные scenes с этими id. Без дополнительных сцен. Не копируй реплики в detail. "
                            "В каждой сцене используй ровно её numbers по порядку. Цены из visual и prior не переноси. "
                            "Для одной точной цены без оговорок дай заголовок без цифр, а в detail только цену. "
                            "Не больше 6 слов в detail. Главная мысль в title. Если дано одно число, ставь его в конце detail.",
                direction=self.brief.get("direction"), fps=self.brief["fps"]))
        for row, graphic, decision in zip(rows, graphic_rows, decisions):
            row.update(decision, visual=graphic["visual"], numbers=NUMBER.findall(graphic["source"]))
        save(dest / "storyboard.json", {"scenes": rows, "seconds": audio["seconds"], "photos": photos})
        words = audio["words"]
        for a, b in zip(words, words[1:]):
            if b["start"] > a["start"]:
                a["end"] = min(a["end"], b["start"])
        (dest / "captions.srt").write_text(captions(words), encoding="utf8")

    def edit(self, dest):
        board = read(self.file("board", "storyboard.json"))
        rows = board["scenes"]
        photos = board.get("photos", self.brief["photos"])
        for i in range(len(self.brief["photos"])+1, len(photos)+1):
            shutil.copyfile(self.file("board", f"photo-{i}.png"), dest / f"photo-{i}.png")
        revision = self.brief.get("scene_revision")
        art = {}
        if revision and revision["board"] == self.inputs["board"].name:
            art = read(self.root / "versions" / revision["edit"] / "blocks.json")
            art.pop(revision["scene"])
        else:
            revision = None
        fresh = [s for s in screen_rows(rows) if s["id"] not in art]
        quantities = {r["id"]: r["numbers"] for r in fresh}
        result = self.propose("edit", fresh, dest,
                              photos=photos, prepare=lambda result: fit_layouts(result, quantities, len(photos)),
                              direction=self.brief.get("edit_direction")
                              or self.brief.get("direction"), revision=revision and revision["note"])
        art.update({v["id"]: v for v in result})
        changes = []
        if not revision and not self.brief.get("direction") and not self.brief.get("edit_direction"):
            changes = direct_products(rows, photos, art)
        save(dest / "art-review.json", dict(photos=photos, corrections=changes))
        save(dest / "blocks.json", art)
        for scene in rows:
            scene.pop("visual", None)
            scene.update(art[scene["id"]])
            clean_copy(scene)
            scene["ratios"] = chart(scene["numbers"]) if scene["layout"] == "bars" else []
            if scene["layout"] == "question":
                scene["circle"] = dict(x=540, y=1180, radius=308, stroke=24)
            if scene["layout"] in ("bars", "receipt"):
                scene["detail"] = ""
        save(dest / "plan.json", dict(profile="editorial", narrated=True, soundtrack="music", photos=photos,
             fps=self.brief["fps"], scenes=rows, durationFrames=rows[-1]["endFrame"],
             timingQuality="measured", audioSeconds=board["seconds"]))

    def render(self, dest):
        plan = read(self.file("edit", "plan.json"))
        if "photos" in plan and not any(self.brief.get(key) for key in ("direction", "edit_direction")):
            from tools.shot_review import review_shots
            if self.brief.get("scene_revision"):
                plan["manualScene"] = self.brief["scene_revision"]["scene"]
            save(dest / "shot-review.json", review_shots(plan))
        for i, row in enumerate(plan["scenes"]):
            override = self.brief.get("title_overrides", {}).get(row["id"])
            if override:
                row["title"] = override
            # Keep supporting copy only when it adds information. The complete narration
            # remains in the WAV and SRT, including the words removed from the graphic.
            detail = row["detail"]
            if row["title"].endswith(",") and re.match(r"^(Если|Когда|Чтобы|Хотя|Пока)\b", detail):
                detail = row["detail"] = detail[0].lower() + detail[1:]
            if len(row["numbers"]) == 1 and not row["photo"] and row["layout"] == "focus":
                # "Всего $3 до подарка" keeps its qualifier above the amount.
                value = row["numbers"][0]
                if re.fullmatch(r"(?:всего )?" + re.escape(value) + r" до подарка[.!]?", detail, re.I):
                    row.update(layout="stat", detail="До подарка всего" if detail.lower().startswith("всего") else "До подарка")
                    detail = row["detail"]
            if not row["numbers"] and not re.search(r"подпиш|не |без ", detail, re.I):
                common = stems(detail) & stems(row["title"])
                if (len(common) >= 2 or letters(detail) == letters(row["source"])) and not re.search(
                        r"\b(?:если|только|почти|трет\w*|полтора)\b", detail, re.I):
                    row["detail"] = ""
            if row["layout"] == "stat" and detail.casefold() in (
                "теперь", "итого", "всего", "рядом за", "выбираете за", "стоит", "за"
            ):
                row["detail"] = ""
            if not row["photo"] and row["layout"] == "focus" and row["numbers"] == NUMBER.findall(detail) and len(row["numbers"]) == 1:
                if detail.rstrip(" .!").endswith(row["numbers"][0]):
                    row["layout"] = "stat"
                    row["detail"] = detail.rsplit(row["numbers"][0], 1)[0].strip()
            if "нулевой цены" in row["source"].casefold() and row["icon"] in ("bolt", "question", "target"):
                row["icon"] = "tag"
            if (i and row["icon"] == plan["scenes"][i-1]["icon"]
                    and re.search("зарабатыв", row["source"], re.I)):
                row["icon"] = "coin"
            if (i and row["icon"] == plan["scenes"][i-1]["icon"] == "gift"
                    and re.search("продаж|выручк", row["source"], re.I)):
                row["icon"] = "growth"
            row["accent"] = ["#ff368b", "#b6ef43", "#ff8a00"][(i + self.brief.get("take", 0)) % 3]
        number_list(plan["scenes"])
        plan["voiceSeconds"] = plan["audioSeconds"]
        words = read(self.file("voice", "audio_analysis.json"))["words"]
        subscription_outro(plan, words)
        for product in direct_motion(plan, words):
            shutil.copyfile(ROOT / "renderer" / "src" / f"{product}.png", dest / f"photo-{product}.png")
        last = plan["scenes"][-1]
        if design := self.brief.get("design"):
            plan["design"] = design
            if last.get("subscribe") and design.get("cta"):
                last["title"] = design["cta"]
        if last.get("subscribe"):
            title = self.brief.get("title_overrides", {}).get(last["id"])
            if title:
                last["title"] = title.replace("*", "")
        for i in range(1, len(self.brief["photos"]) + 1):
            shutil.copyfile(self.root / f"photo-{i}.png", dest / f"photo-{i}.png")
        for photo in self.inputs["edit"].glob("photo-*.png"):
            shutil.copyfile(photo, dest / photo.name)
        save(dest / "plan.json", plan)
        mix_score(plan, self.file("voice", "voiceover.wav"), dest, self.cancelled)
        render(plan, dest / "score.wav", dest, self.cancelled)
