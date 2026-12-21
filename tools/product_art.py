"""Resolve the visual inventory once, then use the same indices across editing batches."""
import re
import shutil

from studio import ENV, ROOT
from tools.headings import stems, tokens
from tools.motion import products

LIBRARY = ROOT / "style-library" / "products"
NAMES = {
    "cream": "Крем в баночке", "pouch": "Косметичка с миниатюрами",
    "lipstick": "Помада", "beauty-set": "Набор — крем, помада и косметичка",
    "offer": "Ценник акции 1+1=3", "blue-shirt": "Синяя футболка",
    "orange-shirt": "Оранжевая футболка", "lime-shirt": "Салатовая футболка с бантом",
    "shirt-set": "Три футболки вместе — синяя, оранжевая и салатовая",
}
FORMULA = re.compile(r"\b(?:один плюс один равно три|1\s*\+\s*1\s*=\s*3)\b", re.I)
COLORS = {"blue-shirt": "син", "orange-shirt": "оранжев", "lime-shirt": "салатов"}
TOTAL = re.compile(r"\b(?:чек\w*|итого|все три|вместе|без акции|на кассе вы платите|к оплате|в корзину)\b", re.I)


def library_keys(text):
    text = " ".join(tokens(text))
    keys = []
    if re.search(r"\b(?:космети\w*|помад\w*|макияж\w*|уход\w* за кожей|крем для (?:лица|рук|тела|кожи|век|ног))\b", text):
        for key, pattern in (("cream", r"крем(?:а|ом|у|е)?"), ("pouch", r"косметичк\w*"),
                             ("lipstick", r"помад\w*")):
            if re.search(r"\b" + pattern + r"\b", text):
                keys.append(key)
        if len(keys) == 3:
            keys.append("beauty-set")
    if re.search(r"\bфутболк\w*", text):
        shirts = [key for key, color in COLORS.items() if re.search(r"\b"+color+r"\w*", text)]
        keys.extend(shirts)
        if len(shirts) == 3:
            keys.append("shirt-set")
    return keys


def inventory(text, photos):
    if photos:
        return list(photos), []
    keys = library_keys(text)
    if FORMULA.search(text):
        keys.insert(0, "offer")
    return [NAMES[k] for k in keys[:6]], keys[:6]


def prepare_art(text, photos, concept, dest, usage, cancelled):
    names, keys = inventory(text, photos)
    for i, key in enumerate(keys, 1):
        shutil.copyfile(LIBRARY / (key + ".png"), dest / f"photo-{i}.png")
    if ENV.get("VS_IMAGE_DEPLOYMENT") and not photos:
        from providers.azure_images import create_png
        for subject in concept.get("subjects", [])[:6-len(names)]:
            cancelled()
            if (not subject.strip() or not re.search(r"(?<!\w)" + re.escape(subject) + r"(?!\w)", text, re.I)
                    or products(subject) or any(subject.casefold() == name.casefold() or
                    stems(subject) & stems(name) for name in names)):
                continue
            data = create_png(subject, usage)
            names.append(subject)
            (dest / f"photo-{len(names)}.png").write_bytes(data)
    return names


def visual_notes(source, beats):
    phrase = " ".join(tokens(source))
    return [beat["visual"][:350] for beat in beats
            if (part := " ".join(tokens(beat["phrase"]))) and (part in phrase or phrase in part)][:3]


def match_photo(source, names):
    """Only replace a model choice for a specific, unambiguous match."""
    if FORMULA.search(source):
        return next((i for i, name in enumerate(names, 1) if FORMULA.search(name)), 0)
    ignore = {"пода", "акци", "поку", "мага", "цене", "вмес", "фото", "набо", "бесп"}
    def features(text):
        tags = stems(text) - ignore
        if "косм" in tags and not re.search(r"\bкосметичк", text, re.I):
            tags.remove("косм")
        return {w[:3] if w.startswith("син") else w for w in tags}
    wanted = features(source)
    scores = []
    for i, name in enumerate(names, 1):
        tags = features(name)
        if not tags or FORMULA.search(name):
            continue
        overlap = tags & wanted
        if overlap == {"футб"} and sum("футб" in n.casefold() for n in names) > 1:
            continue
        if overlap:
            scores.append(((len(overlap), -len(tags)), i))
    scores.sort(reverse=True)
    if scores and (len(scores) == 1 or scores[0][0] > scores[1][0]):
        return scores[0][1]
    return 0


def direct_products(rows, names, decisions):
    """Repair obvious substitutions before rendering. Preserve charts and intentional revisions."""
    sets = [i for i, name in enumerate(names, 1)
            if re.search(r"\b(?:набор|три футболки|крем и помада|комплект)\b", name, re.I)]
    previous = 0
    changes = []
    for index, row in enumerate(rows):
        item = decisions[row["id"]]
        before = item.copy()
        src = row["source"]
        if len(row["numbers"]) == 1:
            item.update(layout="stat", labels=[])
        if item["layout"] not in ("bars", "receipt", "steps"):
            photo = match_photo(src, names)
            if len(sets) == 1 and TOTAL.search(src) and not photo:
                photo = sets[0]
            if not photo and previous and re.search(r"\bне хватает до подарка\b", src, re.I):
                photo = previous
            if photo:
                item["photo"] = photo
            if item["photo"] and FORMULA.search(names[item["photo"]-1]) and not FORMULA.search(src):
                item["photo"] = 0
            if not index and not row["numbers"] and (item["photo"] or products(src)):
                item.update(layout="hero", labels=[])
        previous = item["photo"]
        if before != item:
            changes.append(dict(id=row["id"], before=before, after=item.copy()))
    return changes
