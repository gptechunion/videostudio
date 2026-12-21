"""Last pass over measured shots. Preserve spoken copy, qualifiers and manual edits."""
import re

from tools.headings import stems
from tools.product_art import FORMULA, TOTAL
from tools.spoken_amounts import screen_amounts


def review_shots(plan):
    names = plan.get("photos", [])
    changes = []
    previous = 0
    fields = ("title", "detail", "layout", "photo")
    for index, row in enumerate(plan["scenes"]):
        if row["id"] == plan.get("manualScene"):
            previous = row["photo"]
            continue
        before = {k: row[k] for k in fields}
        text = screen_amounts(row["source"])
        title, detail = row["title"], row["detail"]
        stat = row["layout"] == "stat"
        if (stat and re.search(r"\bпри покупке от\b", text, re.I) and re.search(r"\bв подарок\b", text, re.I)
                and not re.search(r"\b(?:не|кроме|только|почти)\b", text, re.I)):
            title, detail = "Подарок", "При покупке от"
            if previous and re.search(r"\bе[её]\b|\bего\b|\bих\b", text, re.I):
                row["photo"] = previous
        elif stat and re.search(r"[$€₽£]", text) and re.search(r"\b(?:теперь в чеке|итого|сумма чека)\b", text, re.I):
            if not re.search(r"\b(?:не|почти|больше|меньше|от|до|около|скидк\w*)\b", text, re.I):
                title, detail = "Сумма чека", ""
        elif stat and not re.search(r"\b(?:не|почти|от|до|около|более|менее|минимум|максимум|примерно|вместо)\b", text, re.I):
            if re.search(r"\b(?:стоит|за)\s*$", detail, re.I) and row["photo"]:
                label = re.sub(r"^\d+[- ]*", "", names[row["photo"]-1]).strip()
                if re.fullmatch(r"[а-яёА-ЯЁ-]+(?: [а-яёА-ЯЁ-]+)?", label) and stems(label):
                    match = re.search(r"\b" + re.escape(label) + r"\b", text, re.I)
                    if match:
                        title = match[0][0].upper() + match[0][1:]
                if stems(title) & stems(text):
                    detail = ""
            elif re.fullmatch(r"(?:А )?[\w-]+[.!]?", detail, re.I) and stems(detail) & stems(title):
                detail = ""
            elif re.fullmatch(r"(?:на кассе )?вы (?:платите|сэкономили(?: всего)?)", detail, re.I):
                detail = ""
            elif TOTAL.search(text) and re.fullmatch(r"все (две|три|четыре) обошлись бы в", detail, re.I):
                detail = "За " + detail.split()[1] + " вещи"
        if row["photo"] and FORMULA.search(names[row["photo"]-1]) and FORMULA.search(text) and not row["numbers"]:
            if FORMULA.search(title):
                title = "Как работает акция?"
            if FORMULA.search(detail):
                detail = ""
        if not row["numbers"]:
            if re.fullmatch(r"экономия треть\?", title, re.I):
                title = "Скидка в треть?"
            gift = re.search(r"\bв подарок (?:ид[её]т|доста[её]тся) (самая деш[её]вая [а-яё-]+)[.!]?$", text, re.I)
            if gift and not re.search(r"\bне\b", text, re.I):
                title, detail = "В подарок", gift[1].capitalize()
            if re.search(r"\bскидка в треть\b", text, re.I) and re.search(r"\bтолько если\b", text, re.I):
                if re.search(r"\bвсе .+ стоят одинаково\b", text, re.I):
                    title, detail = "Когда скидка в треть?", "Только при равных ценах"
            if text.endswith("?") and row["photo"] and row["layout"] == "focus" and index:
                row.update(layout="question", circle=dict(x=540, y=1180, radius=308, stroke=24))
        row.update(title=title, detail=detail)
        previous = row["photo"]
        if any(row[k] != v for k, v in before.items()):
            changes.append(dict(id=row["id"], before=before, after={k: row[k] for k in fields}))
    return changes
