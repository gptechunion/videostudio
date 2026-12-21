import math
import re
import wave
import xml.etree.ElementTree as ET

from studio import STYLE, read
from tools.script_text import check_copy
from tools.headings import ground_titles
from tools.spoken_amounts import THOUSANDS, read_thousands
from tools.validation import MSTTS, NS, XML_LANG, parse_ssml, schema, validate


def make_ssml(text, segments, language, settings, aliases=None, stresses=(), review=None):
    parts = [item["text"].strip() for item in segments]
    if re.sub(r"\s+", "", "".join(parts)) != re.sub(r"\s+", "", text):
        raise ValueError("Разметка изменила утверждённый текст")
    if " ".join(" ".join(parts).split()) != " ".join(text.split()):
        raise ValueError("Разметка изменила границы слов")
    if stresses:
        choices = iter(stresses)

        def mark(match):
            word = match[0]
            if key_for(word) not in STRESS:
                return word
            marked = next(choices)["reading"]
            if plain(marked) != key_for(word):
                raise ValueError("Проверка ударений не совпадает со сценарием")
            pos = marked.index(ACCENT)
            return plain(word)[:pos] + ACCENT + plain(word)[pos:]

        parts = [WORD.sub(mark, part) for part in parts]
        segments = [dict(segment, text=part) for segment, part in zip(segments, parts)]
    root = ET.Element(f"{{{NS}}}speak", {"version": "1.0", XML_LANG: language})
    voice = ET.SubElement(root, "voice", name=settings["name"])
    # Exact silences are the baseline. Only deliberate rhetorical beats extend it.
    for kind, key in (("Leading-exact", "intro_ms"), ("Tailing-exact", "outro_ms"),
                      ("Sentenceboundary-exact", "sentence_ms"), ("Comma-exact", "comma_ms")):
        ET.SubElement(voice, f"{{{MSTTS}}}silence", type=kind, value=f"{settings[key]}ms")
    russian = language.lower().split("-")[0] == "ru"
    if review:
        review.reset()
    if russian and settings.get("expressive", True) and re.fullmatch(r"[+-]?\d+%", settings["rate"]):
        _narrate(voice, segments, settings, aliases or {}, review)
    else:
        prosody = ET.SubElement(voice, "prosody", rate=settings["rate"])
        if russian:
            _stressed(prosody, " ".join(" ".join(parts).split()), aliases or {}, review)
        else:
            prosody.text = " ".join(parts)
    result = ET.tostring(root, encoding="unicode")
    if parse_ssml(result) != " ".join((plain(text) if russian else text).split()):
        raise ValueError("Разметка изменила утверждённый текст")
    return result


# Relative rate, pitch and absolute Azure volume. Leave headroom for emphasis.
DELIVERY = {
    "opening": (-2, 2, 96), "question": (-4, 3, 96), "yes_no": (-5, 4, 96),
    "explain": (0, 0, 90), "price": (-5, 0, 92), "answer": (-2, -1, 88),
    "contrast": (-3, 1, 98), "conclusion": (-6, -2, 91), "invite": (-3, 2, 95),
    "total": (-6, -1, 97), "list": (-2, 1, 89),
}


def _delivery(sentence, hint, opening, closing, after_question):
    text = plain(sentence).casefold().strip(' «„"—')
    if re.search(r'\?[!?…»”".]*$', text):
        return "question" if re.match(
            r"(?:(?:а|и|так|ну|но|тогда|вот|за|с|от|на|в|при|по|для|из|до)\s+)*"
            r"(?:зачем|почему|когда|куда|где|откуда|сколько|как\w*|чем|что|кто|чего|кого|каков\w*)\b", text
        ) else "yes_no"
    if re.match(r"(?:а |и )?(?:подпиш|подписывай|поставьте лайк|расскажите в комментариях)", text):
        return "invite"
    if closing and not opening and len(sentence.split()) >= 3:
        return "conclusion"
    if hint == "contrast" or re.search(r",\s+(?:а|но|зато|однако)\b", text):
        return "contrast"
    if re.search(r"[$€₽%£]|\b(?:рубл\w*|доллар\w*|евро|процент\w*|сум(?:а|ов)?)\b", text):
        if re.search(r"\b(?:итого|в чеке|обошлись|на кассе вы платите|сэкономили|в итоге)\b", text):
            return "total"
        return "price"
    if hint in ("conclusion", "invite"):
        return hint
    if opening:
        return "opening"
    if after_question:
        return "answer"
    if re.search(r"(?:^|,\s+)(?:но|однако|зато|на самом деле|а вот|а вы)\b", text):
        return "contrast"
    return "explain"


def _narrate(voice, segments, settings, aliases, review=None):
    # The model can split at commas. Never reset the voice in the middle of a clause.
    parts = [" ".join(segment["text"].split()) for segment in segments]
    text = " ".join(parts)
    hints, offset = {}, 0
    for segment, part in zip(segments, parts):
        hints[offset] = segment.get("delivery")
        offset += len(part) + 1
    sentences = re.split(r'(?<=[.!?…])\s+|(?<=[!?…][»”"])\s+', text)
    previous, offset = None, 0
    for i, sentence in enumerate(sentences):
        question = previous in ("question", "yes_no")
        mode = _delivery(sentence, hints.get(offset), i == 0, i == len(sentences)-1, question)
        if previous == "price" and mode == "price" and len(sentence.split()) <= 7:
            mode = "list"
        if i and settings["sentence_ms"]:
            extra = 105 if mode in ("contrast", "conclusion", "invite", "total") else 0
            if question:
                extra = 350 if i == 1 else 190
            if extra:
                ET.SubElement(voice, "break", time=f"{extra}ms")
        delta, pitch, volume = DELIVERY[mode]
        hook = i == 0 and mode in ("question", "yes_no")
        if hook:
            delta, pitch, volume = -9, 4, 100
        elif mode == previous == "explain" and len(sentence.split()) >= 8:
            delta, pitch, volume = -2, 1, 93
        rate = max(-50, min(100, int(settings["rate"][:-1]) + delta))
        span = ET.SubElement(voice, "prosody", rate=f"{rate:+d}%", pitch=f"{pitch:+d}%", volume=str(volume))
        if len(sentence.split()) >= 4:
            # A wh-question stresses its opening. A yes/no question peaks later.
            contour = {
                "question": "(0%,+1%) (20%,+10%) (55%,-2%) (84%,+4%) (100%,-3%)",
                "yes_no": "(0%,+0%) (42%,-3%) (76%,+13%) (92%,+9%) (100%,+3%)",
                "opening": "(0%,+2%) (35%,+6%) (100%,-2%)",
                "price": "(0%,+1%) (55%,+3%) (85%,+5%) (100%,-2%)",
                "explain": "(0%,+0%) (35%,+3%) (78%,+1%) (100%,-2%)",
                "contrast": "(0%,+1%) (40%,-4%) (63%,+8%) (100%,-3%)",
                "conclusion": "(0%,+3%) (65%,+0%) (100%,-4%)",
            }.get(mode)
            if hook:
                contour = "(0%,+4%) (28%,+16%) (60%,-4%) (79%,+2%) (95%,+19%) (100%,+10%)"
            if contour:
                span.set("contour", contour)
        _stressed(span, sentence, aliases, review)
        if i + 1 < len(sentences):
            span.tail = " "
        offset += len(sentence) + 1
        previous = mode


ACCENT = "́"
# Homographs the voice misreads. Key: the word without stress; value: IPA per stressed spelling, default first.
# «сто́ит» (costs, is worth) is the usual meaning in our scripts; «стои́т» (stands) must be marked by the author.
# DmitryNeural: place the stress marker immediately before the vowel.
STRESS = {
    "замок": {"за́мок": "zˈamək", "замо́к": "zʌmˈɔk"},
    "предложите": {"предложи́те": "prʲɪdlʌʒˈɨtʲɪ", "предло́жите": "prʲɪdlˈɔʒɨtʲɪ"},
    "маржа": {"маржа́": "mərˈʒa", "ма́ржа": "ˈmarʒə"},
    "стоит": {"сто́ит": "ˈstoɪt", "стои́т": "stɐˈjit"},
    "стоят": {"сто́ят": "ˈstojət", "стоя́т": "stɐˈjat"},
    "цены": {"це́ны": "ˈt͡sɛnɨ", "цены́": "t͡sɨˈnɨ"},
}
BRANDS = {
    "mcdonald's": "mɐkˈdonəlʲt͡s", "mcdonalds": "mɐkˈdonəlʲt͡s",
    "макдональдс": "mɐkˈdonəlʲt͡s", "sephora": "sʲɪˈforə",
}
WORD = re.compile(r"[\ẃ]+(?:['’ʼ‘-][\ẃ]+)*")
# DmitryNeural reads кроссо́вки correctly as ordinary text. Forced IPA distorts it.
NATURAL_RU = {"бариста", "капучино", "круассан", "кроссовки", "кроссовок", "кроссовкам", "кроссовками", "кроссовках",
              "кроссовка", "кроссовку", "кроссовкой", "кроссовке", "кроссовком"}
LOANWORDS = {
    "cashback": "кэш бэк", "cash-back": "кэш бэк",
    **{first + sep + second + ending: "кэш бэк" + ending
       for first in ("кеш", "кэш") for sep in ("", "-") for second in ("бек", "бэк")
       for ending in ("", "а", "у", "ом", "е", "и", "ов", "ам", "ами", "ах")},
    "кросс-селлинг": "кросс сэлинг", "кросс-селинг": "кросс сэлинг",
    "кроссселлинг": "кросс сэлинг", "cross-selling": "кросс сэлинг",
    "апселлинг": "ап сэлинг", "апселинг": "ап сэлинг", "upselling": "ап сэлинг",
}
SPEECH_TOKEN = re.compile(THOUSANDS.pattern + r"|" + WORD.pattern, re.I)


def key_for(word):
    return plain(word).casefold().translate(str.maketrans("’ʼ‘", "'" * 3))


def foreign_names(text):
    return sorted({m[0] for m in WORD.finditer(text)
                   if re.fullmatch(r"[a-zA-Z][a-zA-Z'’ʼ‘-]+", m[0])
                   and key_for(m[0]) not in BRANDS and key_for(m[0]) not in LOANWORDS})


def russian_readings(names, result):
    from jsonschema import ValidationError
    required = {key_for(name) for name in names}
    aliases = {}
    for entry in result.get("readings", []):
        name, reading = key_for(entry["name"]), entry["ru"].strip()
        if name not in required:
            continue
        if not re.fullmatch(r"[а-яёА-ЯЁ]+(?:[ -][а-яёА-ЯЁ]+)*", reading):
            raise ValidationError("Укажи чтение кириллицей для " + name)
        if name in aliases and aliases[name] != reading:
            raise ValidationError("Дай одно чтение для " + name)
        aliases[name] = reading
    if missing := required - aliases.keys():
        raise ValidationError("Добавь русское чтение в readings для " + ", ".join(sorted(missing)))
    return aliases


GENITIVE_PRICE = re.compile(
    r"\b(?:нулевой|первоначальной|начальной|полной|обычной|розничной|базовой|рыночной|"
    r"исходной|конечной|итоговой|новой|старой|низкой|высокой|такой|этой|"
    r"от|до|без|из-за|ниже|выше|половин[ауы]|часть|рост|снижени[ея]|повышени[ея]|"
    r"изменени[ея]|сравнение|разниц[аыу]|зависит от)\s+$")


def plain(text):
    """Text as shown on screen and matched against timings: stress marks removed."""
    return text.replace(ACCENT, "")


def stress_checks(text):
    """One decision per occurrence, including repeated homographs in different contexts."""
    checks = []
    for match in WORD.finditer(text):
        key = key_for(match[0])
        if key not in STRESS:
            continue
        variants = list(STRESS[key])
        prefix = plain(text[max(0, match.start()-64):match.start()]).casefold()
        suffix = plain(text[match.end():match.end()+64]).casefold()
        if match[0].casefold() in variants:
            variants = [match[0].casefold()]
        elif key == "маржа":
            variants = ["маржа́"]
        elif key == "замок" and re.search(r"\b(?:дверной|навесной|кодовый|врезной|на двери висит)\s+$", prefix):
            variants = ["замо́к"]
        elif key == "замок" and re.search(r"\b(?:средневековый|рыцарский|на холме стоит(?: старинный)?)\s+$", prefix):
            variants = ["за́мок"]
        elif key == "предложите" and not re.match(r"\s+ли\b", suffix) and (
                re.search(r":\s*$", prefix) or
                re.search(r"\b(?:позвоните|спросите|уточните|подойдите|объясните|покажите)\b[^.!?;]{0,40}\bи\s+$", prefix)):
            variants = ["предложи́те"]
        elif key == "цены" and (GENITIVE_PRICE.search(prefix) or re.match(r"\s+(?:нет|не было)\b", suffix)):
            variants = ["цены́"]
        elif key == "цены" and re.match(r"\s+(?:растут|выросли|упали|снизились|повысились|меняются)\b", suffix):
            variants = ["це́ны"]
        checks.append(dict(word=match[0], before=prefix, after=suffix, options=variants))
    return checks


def reviewed_stresses(checks, result):
    from jsonschema import ValidationError
    selected = result.get("stresses", [])
    if len(selected) != len(checks):
        raise ValidationError(f"Верни в stresses ровно {len(checks)} ударений в порядке stress_checks")
    review = []
    for check, reading in zip(checks, selected):
        if reading.casefold() not in check["options"]:
            raise ValidationError(f"Для {check['word']} выбери один из вариантов {check['options']}")
        review.append(dict(word=check["word"], reading=reading.casefold()))
    return review


def _stressed(parent, text, aliases, review=None):
    """Fill an SSML element with text, reading listed homographs with the stress the author meant."""
    last, pos = None, 0
    tokens = review.tokens(text) if review else ((m, None) for m in SPEECH_TOKEN.finditer(text))
    for match, decision in tokens:
        word = match[0]
        key = key_for(word)
        if key in NATURAL_RU:
            continue
        alias = (read_thousands(word, text[:match.start()]) if not review and match[1]
                 else LOANWORDS.get(key) or aliases.get(key))
        variants = STRESS.get(key)
        if decision and key not in LOANWORDS:
            if decision.get("ipa"):
                variants = {key: decision["ipa"]}
            else:
                alias = decision["reading"]
        if key in BRANDS:
            variants = {key: BRANDS[key]}
        if not variants and not alias:
            continue
        marked = word.casefold()
        if marked == "цены":
            prefix = plain(text[max(0, match.start() - 48):match.start()]).casefold()
            if GENITIVE_PRICE.search(prefix):
                marked = "цены́"
            elif re.match(r"\s+(?:нет|не было)\b", text[match.end():], re.I):
                marked = "цены́"
            elif not re.match(r"\s+(?:растут|выросли|упали|снизились|повысились|меняются|на)\b",
                              text[match.end():], re.I):
                continue  # ambiguous: keep the voice's own prosody

        before = plain(text[pos:match.start()])
        if last is None:
            parent.text = (parent.text or "") + before
        else:
            last.tail = (last.tail or "") + before
        if variants:
            ipa = variants.get(marked) or next(iter(variants.values()))
            last = ET.SubElement(parent, "phoneme", alphabet="ipa", ph=ipa)
        else:
            last = ET.SubElement(parent, "sub", alias=alias)
        last.text = plain(word)
        pos = match.end()
    rest = plain(text[pos:])
    if last is None:
        parent.text = (parent.text or "") + rest
    else:
        last.tail = (last.tail or "") + rest


BREAK = f"{{{NS}}}break"


def _seconds(value):
    match = re.fullmatch(r"\s*(\d+(?:\.\d+)?)\s*(ms|s)\s*", value or "")
    return float(match[1]) / (1000 if match[2] == "ms" else 1) if match else 0.0


def _leading_silence(element, total):
    """Add breaks met before the first spoken text to total[0]; True once speech starts."""
    if element.text and element.text.strip():
        return True
    for child in element:
        if child.tag == BREAK:
            total[0] += _seconds(child.get("time"))
        elif child.tag == f"{{{MSTTS}}}silence" and child.get("type", "").startswith("Leading"):
            total[0] += _seconds(child.get("value"))
        elif _leading_silence(child, total):
            return True
        if child.tail and child.tail.strip():
            return True
    return False


def ensure_intro(raw, intro_ms):
    """Imported SSML keeps its text; a missing opening pause is added so speech never starts at 0 ms."""
    transcript = parse_ssml(raw)
    root = ET.fromstring(raw)
    voice = root.find(f"{{{NS}}}voice")
    total = [0.0]
    _leading_silence(voice, total)
    missing = round(intro_ms - total[0] * 1000)
    if missing <= 0:
        return raw
    pause = ET.Element(BREAK, time=f"{missing}ms")
    pause.tail, voice.text = voice.text, None
    voice.insert(0, pause)
    result = ET.tostring(root, encoding="unicode")
    if parse_ssml(result) != transcript:
        raise ValueError("Начальная пауза изменила текст SSML")
    return result


def lead_in(words, intro_ms):
    """Silence to prepend to an imported WAV whose first word starts in the first half of the intro pause."""
    target = intro_ms / 1000
    return target - words[0]["start"] if words[0]["start"] < target / 2 else 0.0


def pad_wav(src, dest, seconds):
    with wave.open(str(src), "rb") as f:
        params, frames = f.getparams(), f.readframes(f.getnframes())
    count = round(seconds * params.framerate) * params.nchannels * params.sampwidth
    silence = (b"\x80" if params.sampwidth == 1 else b"\x00") * count
    with wave.open(str(dest), "wb") as out:
        out.setparams(params)
        out.writeframes(silence + frames)


def restore_aliases(words, ssml):
    """Map spoken aliases back to the approved spelling for captions and timed prices."""
    words = list(words)
    cursor = 0
    for tag in ET.fromstring(ssml).iter(f"{{{NS}}}sub"):
        original = tag.text or ""
        alias = tag.get("alias", "").casefold().split()
        if not original or not alias:
            continue
        for start in range(cursor, len(words)):
            end = start + len(alias)
            if [w["text"].casefold() for w in words[start:end]] != alias:
                continue
            # Azure can include the SSML attribute terminator and digits in the currency event.
            if end < len(words):
                following = words[end]["text"]
                prefix = '">' + original
                if following.startswith(prefix):
                    rest = following[len(prefix):].strip()
                    if rest:
                        words[end] = {**words[end], "text": rest}
                    else:
                        end += 1
            words[start:end] = [dict(text=original, start=words[start]["start"], end=words[end-1]["end"])]
            cursor = start + 1
            break
    return words


def synthesis_times(words, ssml):
    """Repair a duplicated Leading-exact offset in Azure's first utterance."""
    voice = ET.fromstring(ssml).find(f"{{{NS}}}voice")
    lead = voice.find(f"{{{MSTTS}}}silence[@type='Leading-exact']")
    if lead is None or not words:
        return words
    pause = _seconds(lead.get("value"))
    if pause <= 0 or abs(words[0]["start"] - 2 * pause) > .001:
        return words
    first = re.split(r"(?<=[.!?…])\s+", "".join(voice.itertext()).strip(), 1)[0]
    # A multiword <sub> (e.g. 32 000 сум) can be represented by one measured event.
    target = _norm(first)
    n, actual = 0, ""
    while len(actual) < len(target) and n < len(words):
        actual += _norm(words[n]["text"])
        n += 1
    if not n or n >= len(words) or actual != target:
        return words
    if words[n-1]["end"] <= words[n]["start"]:
        return words
    shifted = [{**w, "start": w["start"] - pause, "end": w["end"] - pause}
               for w in words[:n]] + words[n:]
    # The SDK sometimes reports the same sentence end for several words.
    return [{**w, "end": min(w["end"], following["start"])}
            for w, following in zip(shifted, shifted[1:])] + shifted[-1:]


def analysis(words, info):
    validate(schema("words"), words)
    prev = -1
    for i, word in enumerate(words):
        if not prev <= word["start"] < word["end"] <= info["seconds"] + 0.025:
            raise ValueError(f"Границы слов вне WAV или не по порядку: слово {i} «{word['text']}» "
                             f"{word['start']:.3f}–{word['end']:.3f} с, предыдущее начало {prev:.3f}, WAV {info['seconds']:.3f} с")
        prev = word["start"]
    return {**info, "timingQuality": "measured", "words": words}


def _norm(token):
    return re.sub(r"[^\w]", "", token.casefold().replace("ё", "е"))


def _align(words, text):
    """Approved tokens (with punctuation) and, for every measured word, the index of the token it belongs to."""
    tokens = plain(text).split()
    chars = [(c, i) for i, token in enumerate(tokens) for c in _norm(token)]
    owner, pos = [], 0
    for word in words:
        w = _norm(word["text"])
        if w and [c for c, _ in chars[pos:pos + len(w)]] == list(w):
            pos += len(w)
            owner.append(chars[pos - 1][1])
        elif not w and owner:
            owner.append(owner[-1])
        else:
            return [w["text"] for w in words], list(range(len(words)))
    return tokens, owner


def sentence_starts(words, text):
    """Word indices that open a sentence of the approved text: 0 and every word after . ! ? or …"""
    tokens, owner = _align(words, text)
    return [0] + [i for i in range(1, len(words))
                  if owner[i] != owner[i - 1] and re.search(r"[.!?…]$", tokens[owner[i - 1]])]


def subtitles(words, text, fps, total):
    """On-screen subtitles: the approved text with punctuation, split into short phrases timed by measured words."""
    tokens, owner = _align(words, text)
    chunks, first = [], 0
    for i in range(len(words)):
        token_end = i + 1 == len(words) or owner[i + 1] != owner[i]
        phrase = " ".join(tokens[owner[first]:owner[i] + 1])
        longer = i + 1 < len(words) and len(" ".join(tokens[owner[first]:owner[i + 1] + 1])) > 58
        if token_end and (re.search(r"[.,!?:;…]$", tokens[owner[i]]) or i - first >= 7 or longer
                          or i + 1 == len(words)):
            chunks.append((first, i, phrase))
            first = i + 1
    result = []
    for n, (a, b, phrase) in enumerate(chunks):
        start = round(words[a]["start"] * fps)
        end = round(words[chunks[n + 1][0]]["start"] * fps) if n + 1 < len(chunks) else total
        result.append({"start": start, "end": max(start + 1, end), "text": phrase})
    return result


LABEL = re.compile(r"(?i)^\s*(хук|hook|сетап|setup|story|история|ре-?хук|re-?hook|объяснение|explanation|"
                   r"пейофф|payoff|развязка|итог|вывод|cta|сцена\s*\d+)\s*[:—–-]")


MIN_SCENE = 2.0  # seconds; shorter pieces read as flicker, the reference holds every shot for a full sentence


def check_board(decisions, words, text=None):
    """Scene boundaries follow sentences, as in the reference. Boundaries are snapped and too short pieces merged
    in code; what only the model can fix (a title that spoils numbers) goes back to it as an error."""
    from jsonschema.exceptions import ValidationError
    scenes = decisions["scenes"]
    for i, scene in enumerate(scenes):
        check_copy(scene["title"])
        if re.search(r"\d|[$%€₽]", scene["title"]):
            raise ValidationError(f"scenes[{i}].title «{scene['title']}»: заголовок без чисел и знаков валюты — "
                                  "числа показывает графика в момент, когда их произносят")
        if len(scene["title"].replace("*", "").split()) > 5:
            raise ValidationError(f"scenes[{i}].title «{scene['title']}»: не больше 5 слов")
    if text:
        # A scene opens on a sentence, never on the tail of the previous one («трёх. Уже около…»).
        opens = sentence_starts(words, text)
        for scene in scenes:
            scene["firstWord"] = min(opens, key=lambda s: (abs(s - scene["firstWord"]), -s))
        merged = []
        for scene in scenes:
            if merged and scene["firstWord"] <= merged[-1]["firstWord"]:
                continue  # two boundaries snapped to one sentence: the earlier scene keeps it
            merged.append(scene)
        # A piece shorter than MIN_SCENE joins the previous scene.
        kept = [merged[0]]
        for i, scene in enumerate(merged[1:], 1):
            end = merged[i + 1]["firstWord"] if i + 1 < len(merged) else len(words)
            last_end = words[end - 1]["end"]
            if last_end - words[scene["firstWord"]]["start"] < MIN_SCENE:
                continue
            kept.append(scene)
        scenes[:] = kept
        scenes[0]["firstWord"] = 0
        ground_titles(scenes, words)
    starts = [s["firstWord"] for s in decisions["scenes"]]
    if starts[0] != 0:
        raise ValidationError("первая сцена должна начинаться с firstWord=0")
    for i in range(1, len(starts)):
        if starts[i] <= starts[i - 1]:
            raise ValidationError(f"scenes[{i}].firstWord={starts[i]} должен быть больше предыдущего {starts[i - 1]}")
    if starts[-1] >= len(words):
        raise ValidationError(f"firstWord последней сцены должен быть меньше {len(words)}")
    for i, scene in enumerate(decisions["scenes"]):
        last = starts[i + 1] if i + 1 < len(starts) else len(words)
        scene["cueWord"] = max(starts[i], min(scene["cueWord"], last - 1))
    return decisions


def storyboard(decisions, audio, fps, text=None):
    words = audio["words"]
    scenes = decisions["scenes"]
    starts = [s["firstWord"] for s in scenes]
    if starts[0] != 0 or sorted(set(starts)) != starts or starts[-1] >= len(words):
        raise ValueError("Некорректные индексы начала сцен")
    total = math.ceil(audio["seconds"] * fps)
    plan = {"fps": fps, "durationFrames": total, "audioSeconds": audio["seconds"],
            "timingQuality": "measured", "scenes": [],
            "captions": subtitles(words, text or " ".join(w["text"] for w in words), fps, total)}
    for i, scene in enumerate(scenes):
        first = starts[i]
        last = starts[i + 1] if i + 1 < len(starts) else len(words)
        start = round(words[first]["start"] * fps) if i else 0
        end = round(words[last]["start"] * fps) if last < len(words) else total
        cue = scene["cueWord"]
        if end <= start or not first <= cue < last:
            raise ValueError("Пустая сцена или cueWord вне сцены")
        frame = min(end - 1, round(words[cue]["start"] * fps)) if i else 0
        title = LABEL.sub("", scene["title"]).strip() or scene["title"]
        scene = {**scene, "title": title[:1].upper() + title[1:]}
        title_words = scene["title"].split()
        spoken = words[cue: min(last, cue + len(title_words))]
        def normalized(token):
            return re.sub(r"[^\w]", "", token).casefold()
        exact = ([normalized(t) for t in title_words] == [normalized(w["text"]) for w in spoken])
        if exact:
            events = [{"frame": min(end - 1, round(w["start"] * fps)), "action": "word", "text": title_words[j]}
                      for j, w in enumerate(spoken)]
            events[0]["frame"] = frame
        else:
            events = [{"frame": frame, "action": "title", "text": scene["title"]}]
        plan["scenes"].append({**scene, "id": f"s{i+1}", "startFrame": start, "endFrame": end,
                               "lastWordExclusive": last, "voice": " ".join(w["text"] for w in words[first:last]),
                               "events": events})
    return validate(read(STYLE / "timeline.schema.json"), plan)


def captions(words):
    def stamp(seconds):
        ms = round(seconds * 1000)
        return f"{ms//3600000:02}:{ms//60000%60:02}:{ms//1000%60:02},{ms%1000:03}"
    return "\n\n".join(f"{i}\n{stamp(w['start'])} --> {stamp(w['end'])}\n{w['text']}"
                        for i, w in enumerate(words, 1)) + "\n"
