"""Russian cardinal readings. The agent selects grammar, never the numeric value."""
import re
from num2words import num2words

INTEGER = r"(?:[1-9]\d{0,2}(?: \d{3})+|[1-9]\d*|0)"
UNIT = r"(?:₽|\$|€|%|сум(?:а|ов)?|евро|рубл(?:ь|я|ей|ю|ям|ём|ем|ями|е|ях)|доллар(?:а|ов|у|ам|ом|ами|е|ах)?|процент(?:а|ов|у|ам|ом|ами|е|ах)?)"
DECIMAL = rf"{INTEGER}(?:[.,]\d{{1,3}})?"
NUMBER = re.compile(rf"(?<![\w.,])(?:[$€₽] ?{DECIMAL}|{DECIMAL} ?{UNIT}|{INTEGER})(?!\w|[.,]\d)", re.I)
FORMS = {
    "руб": "рубль рубля рублей рублю рублям рублём рублями рубле рублях",
    "дол": "доллар доллара долларов доллару долларам долларом долларами долларе долларах",
    "про": "процент процента процентов проценту процентам процентом процентами проценте процентах",
}


def split_amount(token):
    digits = re.search(r"[\d ]+", token)[0].strip().replace(" ", "")
    unit = re.sub(r"[\d., ]", "", token).casefold()
    return int(digits), {"₽":"руб", "$":"дол", "%":"про", "€":"евро"}.get(unit, unit)


def case_from_context(before, after=""):
    if re.search(r"\bсо?\s*$", before, re.I) and re.match(r"\s+до\b", after, re.I):
        return "g"
    for case, pattern in (
        ("g", "от|до|вместо|без|около|выше|ниже|более|менее|больше|меньше|свыше|из|порядка|достигла|достиг"),
        ("d", "к|ко|равно|равна|равен|равны"),
        ("i", "между|перед|над"),
        ("p", "при|о|об"),
        ("a", r"за|на|через|про|(?:за|о)?плат(?:ить|ите|им|ят|ишь|ит|ил[аи]?)|(?:по)?трат(?:ить|ите|им|ят|ишь|ит|ил[аи]?)"),
    ):
        if re.search(rf"\b(?:{pattern})\s*$", before, re.I):
            return case
    return None


def fraction(n, digits, case):
    def part(value, stem):
        one = value % 10 == 1 and value % 100 != 11
        suffix = {"n":"ая", "a":"ую"}.get(case, "ой") if one else {"d":"ым", "i":"ыми"}.get(case, "ых")
        return num2words(value, lang="ru", case=case, gender="f", animate=False) + " " + stem + suffix
    stem = {1:"десят", 2:"сот", 3:"тысячн"}[len(digits)]
    return part(n, "цел") + " " + part(int(digits), stem)


def cardinal(token, before, hint=None, after=""):
    n, unit = split_amount(token)
    hint = hint or {}
    if n >= 10**12 or (not unit and hint.get("case", "skip") == "skip"):
        return None
    case = case_from_context(before, after) or hint.get("case", "n")
    if case == "skip":
        case = "n"
    if decimal := re.search(r"[.,](\d+)", token):
        value = fraction(n, decimal[1], case)
        forms = FORMS.get(unit[:3])
        return value + " " + (forms.split()[1] if forms else unit)
    gender = "m" if unit else hint.get("gender", "m")
    value = num2words(n, lang="ru", case=case, gender=gender, animate=False)
    if not unit:
        return value
    if unit.startswith("сум") or unit == "евро":
        return value + " " + unit
    forms = FORMS[unit[:3]].split()
    tail = n % 10 if n % 100 not in range(11, 15) else 0
    if n % 1000 == 0 or case in ("n", "a"):
        index = 0 if tail == 1 else 1 if 2 <= tail <= 4 else 2
    else:
        index = {"g":1, "d":3, "i":5, "p":7}[case] + int(tail != 1)
    return value + " " + forms[index]
