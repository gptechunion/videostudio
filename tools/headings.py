"""Short scene headings and accents grounded in the current narration."""
import re

from jsonschema.exceptions import ValidationError

from tools.script_text import check_copy


def tokens(text):
    return re.findall(r"[^\W\d_]+", text.casefold().replace("ё", "е").replace("\u0301", ""))


STOP = {"почему", "когда", "чтобы", "только", "очень", "этот", "если", "который", "сколько", "можно",
        "нужно", "теперь", "всего", "почти", "этого", "ваша", "ваши", "ваш", "было", "более", "один"}


def stems(text):
    return {w[:4] for w in tokens(text) if w not in STOP and (len(w) >= 4 or w == "чек")}


# Keep counts like «Две кофейни». Amounts and percentages belong in the graphic.
AMOUNT = re.compile(r"\b(?:доллар\w*|рубл\w*|процент\w*|евро|двенадцать|одиннадцать|тринадцать|"
                    r"четырнадцать|пятнадцать|шестнадцать|семнадцать|восемнадцать|девятнадцать|"
                    r"двадцать|тридцать|сорок|пятьдесят|шестьдесят|семьдесят|восемьдесят|девяносто)\b", re.I)
GENERIC = {"предложение", "условие", "итог", "результат", "пример", "объяснение", "вывод", "вопрос", "хук",
           "осталось всего", "всего", "почти", "больше"}


def subject(voice):
    """Use a specific subject only when the words of this scene support it."""
    for pattern, heading in (
        (r"\bэффект\w* нулевой цены\b", "Эффект нулевой цены"),
        (r"\bдо подарка\b", "До подарка"),
        (r"\bв подарок\b", "Подарок за покупку" if re.search(r"\bпокупк", voice) else "Подарок"),
        (r"\bчек\b", "Ваш чек" if "ваш чек" in voice else "Чек"),
        (r"\bбольше выручки\b", "Больше выручки"),
        (r"\bвыручк", "Выручка"),
        (r"\bкорзин[аеуы]\b", "Корзина"),
        (r"\bещё один продукт\b", "Ещё один продукт"),
        (r"\bдополнительные продажи\b", "Дополнительные продажи"),
    ):
        if re.search(pattern, voice):
            return heading
    return None


def prepare_headings(decisions, words, opens):
    """Repair unambiguous headings before validating. Leave other numbers for the model."""
    scenes = decisions["scenes"]
    for scene in scenes:
        scene["firstWord"] = min(opens, key=lambda s: (abs(s - scene["firstWord"]), -s))
    for i in range(len(scenes) - 1, -1, -1):
        scene = scenes[i]
        start = scene["firstWord"]
        end = scenes[i + 1]["firstWord"] if i + 1 < len(scenes) else len(words)
        voice = " ".join(w["text"] for w in words[start:end]).casefold()
        title = scene["title"].replace("*", "").strip()
        check_copy(title)
        if (end < len(words) and title.casefold() in GENERIC and not subject(voice)
                and 0 < words[end]["start"] - words[start]["start"] < 2):
            # A short lead-in ("И тут появляется предложение") belongs with the offer.
            scenes[i + 1]["firstWord"] = start
            scenes.pop(i)
        elif re.search(r"[\d$%€₽]", title) and subject(voice):
            scene["title"] = subject(voice)
    return decisions


def ground_titles(scenes, words):
    previous = ""
    for i, scene in enumerate(scenes):
        end = scenes[i + 1]["firstWord"] if i + 1 < len(scenes) else len(words)
        voice = " ".join(w["text"] for w in words[scene["firstWord"]:end]).casefold()
        title = scene["title"].replace("*", "").strip()
        check_copy(title)
        old = previous.replace("*", "")
        added = title[len(old):] if old and title.startswith(old) else title
        mismatch = previous and title != old and stems(added) and not stems(added) & stems(voice)
        weak = title.casefold().strip(".!?") in GENERIC or not tokens(title)
        amount = AMOUNT.search(title) and re.search(r"[\d$%₽€]|доллар|процент|рубл", voice)
        if weak or mismatch or amount or (previous and title == old and not stems(title) & stems(voice)):
            replacement = subject(voice)
            if replacement:
                scene["title"] = replacement
            elif weak or amount:
                raise ValidationError(f"Сцена {i+1}: назови конкретную тему из речи без суммы и служебных слов")
            elif mismatch:
                scene["title"] = previous
        previous = scene["title"]


def accent_title(title, voice):
    """Preserve a valid one- or two-word selection. Repair broken Markdown locally."""
    title = " ".join(title.replace("\u0301", "").split())
    marked = re.findall(r"\*([^*]+)\*", title)
    if (title.count("*") == 2 * len(marked) and 1 <= sum(len(m.split()) for m in marked) <= 2
            and all(stems(m) & stems(voice) for m in marked)
            and all(m.strip() == m for m in marked)
            and not re.search(r"\w\*+\w", title)):
        return title
    words = title.replace("*", "").split()
    if len(words) < 2:
        return " ".join(words)
    said = stems(voice)
    candidates = [i for i, word in enumerate(words) if stems(word) & said]
    if candidates:
        i = next((i for i in candidates if "пода" in stems(words[i]) and
                  re.match(r"подар(?:ок|к)", words[i], re.I)), candidates[-1])
        words[i] = re.sub(r"[\w-]+", r"*\g<0>*", words[i], count=1)
    return " ".join(words)
