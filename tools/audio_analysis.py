import math
import re
import wave
import xml.etree.ElementTree as ET

from studio import STYLE, read
from tools.validation import MSTTS, NS, XML_LANG, parse_ssml, schema, validate


def make_ssml(text, segments, language, settings):
    parts = [item["text"].strip() for item in segments]
    if re.sub(r"\s+", "", "".join(parts)) != re.sub(r"\s+", "", text):
        raise ValueError("Разметка изменила утверждённый текст")
    if " ".join(" ".join(parts).split()) != " ".join(text.split()):
        raise ValueError("Разметка изменила границы слов")
    root = ET.Element(f"{{{NS}}}speak", {"version": "1.0", XML_LANG: language})
    voice = ET.SubElement(root, "voice", name=settings["name"])
    # Exact silences replace Azure's default pauses; extra <break> tags would add on top of them.
    for kind, key in (("Leading-exact", "intro_ms"), ("Tailing-exact", "outro_ms"),
                      ("Sentenceboundary-exact", "sentence_ms"), ("Comma-exact", "comma_ms")):
        ET.SubElement(voice, f"{{{MSTTS}}}silence", type=kind, value=f"{settings[key]}ms")
    prosody = ET.SubElement(voice, "prosody", rate=settings["rate"])
    _stressed(prosody, " ".join(parts))
    result = ET.tostring(root, encoding="unicode")
    parse_ssml(result)
    return result


ACCENT = "́"
# Homographs the voice misreads. Key: the word without stress; value: IPA per stressed spelling, default first.
# «сто́ит» (costs, is worth) is the usual meaning in our scripts; «стои́т» (stands) must be marked by the author.
STRESS = {
    "стоит": {"сто́ит": "ˈstoɪt", "стои́т": "stɐˈit"},
    "стоят": {"сто́ят": "ˈstojət", "стоя́т": "stɐˈjat"},
}
WORD = re.compile(r"[\ẃ]+")


def plain(text):
    """Text as shown on screen and matched against timings: stress marks removed."""
    return text.replace(ACCENT, "")


def _stressed(parent, text):
    """Fill an SSML element with text, reading listed homographs with the stress the author meant."""
    last, pos = None, 0
    for match in WORD.finditer(text):
        word = match[0]
        variants = STRESS.get(plain(word).casefold())
        if not variants:
            continue
        marked = word.casefold()
        ipa = variants.get(marked) or next(iter(variants.values()))
        before = plain(text[pos:match.start()])
        if last is None:
            parent.text = (parent.text or "") + before
        else:
            last.tail = (last.tail or "") + before
        last = ET.SubElement(parent, "phoneme", alphabet="ipa", ph=ipa)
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


STOP = {"почему", "когда", "чтобы", "только", "очень", "этот", "если", "который", "сколько", "можно", "нужно"}


def _stems(text):
    # Four letters survive Russian endings: «форма» / «форму», «привязки» / «привязка».
    return {w[:4] for w in re.findall(r"[а-яёa-z]{4,}", text.casefold().replace("ё", "е")) if w not in STOP}


def _grounded(scenes, words):
    """A new heading names what this scene says, not what comes next: at least one of its words is spoken here.
    «Эффект привязки» over «почему на это ведутся многие» is a spoiler; over «дело в эффекте привязки» it is right."""
    previous = None
    for i, scene in enumerate(scenes):
        title = scene["title"].replace("*", "")
        plain_previous = (previous or "").replace("*", "")
        added = title[len(plain_previous):] if previous and title.startswith(plain_previous) else title
        if previous is not None and title != plain_previous and _stems(added):
            end = scenes[i + 1]["firstWord"] if i + 1 < len(scenes) else len(words)
            voice = " ".join(w["text"] for w in words[scene["firstWord"]:end])
            if not _stems(added) & _stems(voice):
                # The model often names the next idea one scene early; the viewer would read it before hearing it.
                # Holding the previous heading is always truthful, so repair instead of failing the run.
                scene["title"] = previous
        previous = scene["title"]


MIN_SCENE = 2.0  # seconds; shorter pieces read as flicker, the reference holds every shot for a full sentence


def check_board(decisions, words, text=None):
    """Scene boundaries follow sentences, as in the reference. Boundaries are snapped and too short pieces merged
    in code; what only the model can fix (a title that spoils numbers) goes back to it as an error."""
    from jsonschema.exceptions import ValidationError
    scenes = decisions["scenes"]
    for i, scene in enumerate(scenes):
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
        _grounded(scenes, words)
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
