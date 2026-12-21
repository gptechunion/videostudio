"""Plan continuous product shots and typography against actual speech timestamps."""
import re
from decimal import Decimal

from tools.spoken_amounts import screen_amounts

PRODUCTS = {
    "burger": r"(?:бургер|гамбургер|чизбургер)\w*|биг мак\w*",
    "fries": r"карто(?:шк\w*|фел\w*) фри|фри",
    "cola": r"кол(?:а|у|ой|ы|е)",
    "coffee": r"кофе|капучино|латте",
    "croissant": r"круассан\w*",
    "apple": r"яблок\w*",
}
PRODUCT = re.compile(r"\b(?:" + "|".join(f"(?P<{k}>{p})" for k,p in PRODUCTS.items()) + r")\b", re.I)
GROUP = re.compile(r"\b(?:комбо|набор\w*|вместе|покупк\w*|завтрак\w*|заказ\w*|чек\w*|итого)\b", re.I)


def products(source):
    return list(dict.fromkeys(m.lastgroup for m in PRODUCT.finditer(source)))[:3]


def amount_cues(words, values, duration):
    """Anchor each reveal to the number, not to the currency suffix."""
    cues = []
    start = 0
    for i, value in enumerate(values):
        time = duration * i / len(values)
        for j in range(start, len(words)):
            found = False
            for end in range(min(len(words), j+4), j, -1):
                phrase = " ".join(w[0] for w in words[j:end])
                if screen_amounts(phrase).strip(".,!? ") == value:
                    start, time, found = end, words[j][1], True
                    break
            if found:
                break
        cues.append(round(min(duration-.35, max(0, time, cues[-1]+.15 if cues else 0)), 3))
    return cues


def prices(values):
    """Return exact amounts only when every item has the same supported currency."""
    amounts = [re.fullmatch(r"([$€])(\d+(?:[.,]\d+)?)|(\d+(?:[.,]\d+)?)(₽|сум)", "".join(s.split()))
               for s in values]
    if not all(amounts) or len({m[1] or m[4] for m in amounts}) != 1:
        return []
    return [Decimal((m[2] or m[3]).replace(",", ".")) for m in amounts]


def is_total(items, total):
    values = prices([*items, total])
    return bool(values) and sum(values[:-1]) == values[-1]


def add_on_receipt(previous, row):
    """Carry the actual earlier line into a two-item bill, never split one price into two."""
    if (not previous or previous["layout"] not in ("stat", "hero", "focus") or row["layout"] not in ("stat", "hero", "focus")
            or len(previous["numbers"]) != 1 or len(row["numbers"]) != 1
            or not re.search(r"\b(?:добавить|добавляем|добавляете|добавьте|в дополнение)\b", row["source"], re.I)):
        return False
    pair = previous["numbers"] + row["numbers"]
    if not prices(pair):
        return False
    labels = []
    keys = []
    for item in (previous, row):
        hits = list(PRODUCT.finditer(item["source"]))
        if len(hits) != 1:
            return False
        keys.append(hits[0].lastgroup)
        labels.append(hits[0][0].capitalize())
    if keys[0] == keys[1]:
        return False
    row.update(layout="receipt", labels=labels, numbers=pair, detail="", photo=0, carried=True)
    return True


def direct_motion(plan, words):
    fps = plan["fps"]
    scenes = plan["scenes"]
    last_items = []
    assets = set()
    focus_index = 0
    for i, row in enumerate(scenes):
        if row.get("subscribe"):
            continue
        prev = scenes[i-1] if i else None
        carried = add_on_receipt(prev, row)
        src = row["source"]
        start = row["startFrame"] / fps
        duration = (row["endFrame"] - row["startFrame"]) / fps
        spoken = [(w["text"], max(0, w["start"] - start)) for w in words
                  if row["startFrame"] <= round(w["start"]*fps) < row["endFrame"]]
        nums = row["numbers"]
        layout = row["layout"]
        items = products(src)
        if row["photo"]:
            items = []
        elif not items and (GROUP.search(src) or layout == "bars"):
            items = last_items
        last_items = items
        if layout == "focus" and not nums:
            layout = ("hero", "focus", "poster")[focus_index % 3]
            focus_index += 1
        cues = ([0] + amount_cues(spoken, nums[1:], duration) if carried
                else amount_cues(spoken, nums, duration))
        # Only extend a receipt when the next spoken amount actually balances it.
        if (layout == "stat" and prev and prev["layout"] == "receipt"
                and re.search(r"\b(?:итого|вместе|сумм\w*|всего|завтрак\w*)\b", src, re.I)
                and is_total(prev["numbers"], nums[0]) and not row["photo"]):
            layout = "total"
            row["bill"] = dict(labels=prev["labels"], values=prev["numbers"],
                               pictures=prev["motion"]["pictures"])
        if layout == "receipt":
            pictures = [next(iter(products(label)), "") for label in row["labels"]]
            assets.update(filter(None, pictures))
        else:
            pictures = []
        if layout == "stat" and prev and prev["motion"]["kind"] == "total" and re.search(
                r"\b(?:комбо|набор\w*|со скидкой)\b", src, re.I):
            old = prev["numbers"][0]
            # Only cross out a genuinely higher price in the same currency.
            pair = prices([old, nums[0]])
            if pair and pair[0] > pair[1]:
                row["oldPrice"] = old
        # The opening can preview a bundle only if its components are named immediately afterwards.
        entry = 0
        if (len(items) == 1 and layout in ("hero", "focus") and i+1 < len(scenes)
                and re.search(r"\b(?:комбо|набор\w*)\b", src, re.I)):
            upcoming = products(scenes[i+1]["source"])
            if len(upcoming) > 1 and upcoming[0] == items[0]:
                items = upcoming
                entry = max(0, min(duration-.95, next((t for w,t in spoken if GROUP.search(w)), duration*.55)))
        assets.update(items)
        row["motion"] = dict(kind=layout, items=items, cues=cues, pictures=pictures,
                             entry=entry, phase=i % 3)
        if i and layout in ("receipt", "question", "bars", "poster") and duration >= 2:
            row["transition"] = "sweep" if layout != "question" else "iris"
    return assets
