"""Editor blocks: semantic checks with model-readable errors, word-to-frame timing and scene continuity."""
import json
import re

from jsonschema.exceptions import ValidationError
from studio import CFG
from tools.script_text import check_copy
from tools.headings import accent_title, stems

CHILD_TYPES = {"row": {"stat", "icon", "dots", "text", "meter", "list"},
               "cards": {"stat", "dots", "meter", "text", "bars", "icon"},
               "choice": {"icon"}}
TYPES = {"stat", "text", "dots", "meter", "tiles", "cards", "bars", "equation", "receipt", "list", "cycle", "icon",
         "row", "shape", "choice"}
NESTED = ("items", "terms", "result", "total", "delta", "blocks", "rows")
ARGS = {"M": 2, "L": 2, "T": 2, "H": 1, "V": 1, "C": 6, "S": 4, "Q": 4, "A": 7, "Z": 0}


def _spec():
    from tools.validation import schema
    spec = schema("edit")["$defs"]
    return spec, set(spec["block"]["properties"]), set(spec["item"]["properties"]), set(spec["icon"]["enum"])


def _plain_sign(text):
    """«≈ $», «~$»: approximation is the voice's job; the screen shows a clean number."""
    return re.sub(r"[≈~]\s*", "", text)


def _on_screen(node, field=None):
    """Studio rule (spoken highlight): what the scene talks about is on screen from its start and lights up on its
    words (`focus`); only a result (total, result, delta) and the second option of a `choice` enter on a cue."""
    if node.get("focus") and "at" in node and field not in ("total", "result", "delta", "choice"):
        node.pop("at")
    # A late cue on a whole block whose parts are spoken about belongs to its result (delta, total, result):
    # the parts stay on screen from the start, only the result enters on the cue.
    if "at" in node and node.get("type") != "choice" and any(
            isinstance(i, dict) and i.get("focus") for i in node.get("items", [])):
        cue = node.pop("at")
        target = next((node[k] for k in ("delta", "total", "result") if isinstance(node.get(k), dict)), None)
        if target is not None:
            target.setdefault("at", cue)
    for name in ("prefix", "suffix"):
        if isinstance(node.get(name), str):
            node[name] = _plain_sign(node[name])
    for name in NESTED:
        value = node.get(name)
        inner = "choice" if node.get("type") == "choice" and name == "items" else name
        for child in (value if isinstance(value, list) else [value] if isinstance(value, dict) else []):
            _on_screen(child, inner)


def prune(value, _inside=None):
    """Repair what models get wrong in form, not in meaning: empty placeholders, misnamed types,
    words in number prefixes, scene numbers in keys and fields the block does not have."""
    if isinstance(value, dict):
        spec, block_props, item_props, icons = _spec()
        cleaned = {k: prune(v, k) for k, v in value.items()}
        kind = cleaned.get("type")
        # "burger_icon" means an icon block with the burger icon; a bare icon name too.
        if isinstance(kind, str) and kind.endswith("_icon") and "icon" not in cleaned:
            cleaned["type"], cleaned["icon"] = "icon", kind[:-5]
        elif isinstance(kind, str) and kind in icons and kind not in TYPES and "icon" not in cleaned:
            cleaned["type"], cleaned["icon"] = "icon", kind
        # "combo_cycle" and similar names carry the real block type as their last word.
        elif isinstance(kind, str) and kind not in TYPES and kind.rsplit("_", 1)[-1] in TYPES:
            cleaned["type"] = kind.rsplit("_", 1)[-1]
        # A key names the object, not the scene: "price_s5" and "price_s6" are the same price.
        if isinstance(cleaned.get("key"), str):
            cleaned["key"] = re.sub(r"[_-]s\d+$", "", cleaned["key"]) or cleaned["key"]
        # "около $" → "$": hedging words belong to the voice, the screen shows the number.
        for field in ("prefix", "suffix"):
            if isinstance(cleaned.get(field), str):
                cleaned[field] = _plain_sign(cleaned[field])
            if isinstance(cleaned.get(field), str) and re.search(r"[^\W\d_]{3,}", cleaned[field]) and \
                    re.search(r"[$€₽£%+−-]", cleaned[field]):
                cleaned[field] = re.sub(r"[^\W\d_]{3,}", "", cleaned[field]).strip()
        # Fields a block or an item does not have (e.g. "active" on a block) are dropped, not argued about.
        if _inside in ("blocks", "rows"):
            cleaned = {k: v for k, v in cleaned.items() if k in block_props | {"type"}}
        elif _inside in ("items", "terms", "result", "total", "delta"):
            cleaned = {k: v for k, v in cleaned.items() if k in item_props}
        return {k: v for k, v in cleaned.items() if v not in (None, "", [], {})}
    if isinstance(value, list):
        return [prune(v, _inside) for v in value]
    return value


def _same(a, b):
    clean = lambda s: re.sub(r"[^\w ]", "", s.replace("*", "")).casefold().split()
    return isinstance(a, str) and isinstance(b, str) and clean(a) == clean(b)


def polish(result, scenes):
    """Remove captions that only repeat the scene title: the heading already shows it."""
    titles = {s["id"]: s["title"] for s in scenes}
    for scene in result.get("scenes", []):
        title = titles.get(scene.get("id"))
        blocks = scene.get("blocks")
        if not title or not isinstance(blocks, list):
            continue
        kept = [b for b in blocks if not (isinstance(b, dict) and b.get("type") == "text" and _same(b.get("text"), title))]
        # A scene left empty keeps its text, so the check asks the model for graphics with a clear reason.
        scene["blocks"] = kept or blocks
        for block in scene["blocks"]:
            for node in _walk(block) if isinstance(block, dict) else []:
                for field in ("label", "caption", "title"):
                    if _same(node.get(field), title):
                        del node[field]
    return result


def fit(result):
    """Group extra simple blocks of a crowded scene into one row instead of rejecting the whole answer."""
    for scene in result.get("scenes", []):
        blocks = scene.get("blocks", [])
        if not isinstance(blocks, list):
            continue
        # A row holding a block it cannot nest is unwrapped when its parts still fit the scene.
        for i in range(len(blocks) - 1, -1, -1):
            row = blocks[i]
            if (isinstance(row, dict) and row.get("type") == "row" and isinstance(row.get("blocks"), list)
                    and any(isinstance(c, dict) and c.get("type") not in CHILD_TYPES["row"] for c in row["blocks"])
                    and len(blocks) - 1 + len(row["blocks"]) <= 3):
                blocks[i:i + 1] = row["blocks"]
        while isinstance(blocks, list) and len(blocks) > 3:
            simple = [i for i, b in enumerate(blocks) if isinstance(b, dict) and b.get("type") in ("stat", "icon")]
            run = next((simple[j:j + 2] for j in range(len(simple) - 1) if simple[j + 1] == simple[j] + 1), None)
            if not run:
                break
            group = blocks[run[0]:run[1] + 1]
            row = {"type": "row", "blocks": group}
            cues = [b["at"] for b in group if isinstance(b.get("at"), int)]
            if len(cues) == len(group):
                row["at"] = min(cues)
            blocks[run[0]:run[1] + 1] = [row]
            if len(blocks) <= 3:
                break
        scene["blocks"] = blocks
    return result


def _fail(where, message):
    raise ValidationError(f"{where}: {message}")


def _shape_inside(path, where):
    for command, body in re.findall(r"([MLHVCSQTAZ])([^MLHVCSQTAZ]*)", path):
        nums = [float(n) for n in re.findall(r"-?\d*\.?\d+(?:[eE][-+]?\d+)?", body)]
        size = ARGS[command]
        if size and len(nums) % size:
            _fail(where, f"команда {command} с неполным числом координат")
        for k in range(0, len(nums), size or 1):
            group = nums[k:k + size]
            if command == "H":
                points = [(group[0], 0)]
            elif command == "V":
                points = [(0, group[0])]
            elif command == "A":
                points = [(group[5], group[6])]
            else:
                points = list(zip(group[0::2], group[1::2]))
            for x, y in points:
                if not (0 <= x <= 400 and 0 <= y <= 300):
                    _fail(where, f"точка ({x:g}, {y:g}) вне области 0..400 × 0..300, уменьшите фигуру")


def check_block(block, where, parent=None):
    kind = block["type"]
    if parent and kind not in CHILD_TYPES[parent]:
        _fail(where, f"блок {kind} нельзя вложить в {parent}; допустимо: {', '.join(sorted(CHILD_TYPES[parent]))}")
    need = {"stat": ["value"], "text": ["text"], "dots": ["count"], "meter": ["value"], "tiles": ["items"],
            "cards": ["items"], "bars": ["items"], "equation": ["terms", "result"], "receipt": ["items"],
            "list": ["items"], "cycle": ["icon"], "icon": ["icon"], "row": ["blocks"], "shape": ["paths"],
            "choice": ["items"]}[kind]
    for field in need:
        if field not in block:
            _fail(where, f"для {kind} обязательно поле {field}")
    items = block.get("items", [])
    limits = {"tiles": 3, "cards": 3, "bars": 4, "list": 5, "receipt": 5}
    if kind in limits and len(items) > limits[kind]:
        _fail(where, f"в {kind} не больше {limits[kind]} элементов")
    if kind == "choice" and len(items) != 2:
        _fail(where, "choice — ровно два варианта: первый виден крупно с начала, второй появляется на своём слове")
    for i, item in enumerate(items):
        spot = f"{where}.items[{i}]"
        if kind == "choice":
            if "label" not in item or not (item.get("icon") or item.get("rows")):
                _fail(spot, "варианту нужны label и icon (один предмет) или rows из icon (набор)")
            for j, row in enumerate(item.get("rows", [])):
                check_block(row, f"{spot}.rows[{j}]", "choice")
        if kind == "tiles" and "icon" not in item:
            _fail(spot, "плашке нужна icon")
        if kind == "cards":
            if not item.get("rows"):
                _fail(spot, "карточке нужны rows с содержимым (stat, icon, text…); пустые рамки не показывай")
            for j, row in enumerate(item.get("rows", [])):
                check_block(row, f"{spot}.rows[{j}]", "cards")
        # A receipt may hold "?" for a price the script has not named yet (rule 4); a bar needs a length.
        known = isinstance(item.get("value"), (int, float)) or (kind == "receipt" and item.get("value") == "?")
        if kind in ("bars", "receipt") and not ("label" in item and known):
            _fail(spot, "нужны label и числовое value" + (" (или «?»)" if kind == "receipt" else ""))
        if kind == "list" and "text" not in item:
            _fail(spot, "пункту списка нужен text")
    if kind in ("meter",) and not isinstance(block["value"], (int, float)):
        _fail(where, "value должно быть числом")
    for node in _walk(block):
        check_copy(*(node.get(field) for field in ("title", "text", "label", "caption", "suffix", "prefix")))
        for field in ("label", "title", "caption"):
            if re.search(r"[$€₽£]\s*\d|\d\s*[$€₽£%]", str(node.get(field, ""))):
                _fail(where, f"число в подписи «{node[field]}»: вынеси его в stat (value, prefix), подпись — только слова")
            if re.fullmatch(r"(товар|позиция|пункт|элемент|item|объект)\s*\d*", str(node.get(field, "")).strip(), re.I):
                _fail(where, f"«{node[field]}» — заглушка; подпиши реальным названием из речи или убери подпись")
    if kind == "stat" and isinstance(block["value"], str) and len(block["value"]) > 6:
        _fail(where, "stat показывает число или «?»; фразу выражай заголовком или блоком text")
    if kind == "receipt" and all(item.get("value") == 0 for item in items):
        _fail(where, "чек из нулей ничего не показывает; добавь его, когда известны цены")
    if kind == "dots" and block.get("accent", 0) > block["count"]:
        _fail(where, "accent больше count")
    if kind == "equation":
        for i, term in enumerate(block["terms"] + [block["result"]]):
            if "value" not in term:
                _fail(f"{where}.terms[{i}]", "нужно value")
    if kind == "row":
        for j, child in enumerate(block["blocks"]):
            check_block(child, f"{where}.blocks[{j}]", "row")
    if kind == "shape":
        for j, p in enumerate(block["paths"]):
            _shape_inside(p["d"], f"{where}.paths[{j}]")
        if all(p["fill"] == "none" and p["stroke"] in ("none", "white") for p in block["paths"]):
            _fail(where, "фигура невидима: задайте fill или stroke")


# Voice text spells numbers as words («потратить только шесть»): they count as numbers too.
MONEY = (r"доллар|сум\b|сума\b|рубл|евро|процент|%|\d|\b(?:два|две|три|четыр\w*|пят\w*|шест\w*|сем\w*|восем\w*|"
         r"девят\w*|десят\w*|одиннадцат\w*|двенадцат\w*|двадцат\w*|тридцат\w*|сорок\w*|сто|сотн\w*|тысяч\w*|"
         r"миллион\w*|половин\w*)\b")
NUMERIC = {"stat", "equation", "receipt", "bars", "meter", "dots"}


def check(result, scenes, final=None):
    """final: id of the video's last scene, when the video speaks numbers; its payoff must be a number too."""
    ids = sorted(s["id"] for s in scenes)
    if sorted(s["id"] for s in result["scenes"]) != ids:
        raise ValidationError(f"верни сцены ровно с id: {', '.join(ids)}")
    for scene in result["scenes"]:
        if scene["id"] == final and isinstance(scene.get("blocks"), list) and not any(
                isinstance(b, dict) and n.get("type") in NUMERIC for b in scene["blocks"] for n in _walk(b)):
            _fail(final, "финал ролика показывает итог числом, как в эталоне: receipt с total, equation или stat "
                         "с главным результатом, прозвучавшим раньше; иконка или надпись не годятся")
    for scene in result["scenes"]:
        kinds = [b["type"] for b in scene["blocks"]]
        if set(kinds) <= {"text", "shape"} and "shape" in kinds:
            _fail(scene["id"], "линия или рамка без объектов ничего не сообщает; покажи то, о чём говорит голос: "
                               "cards или tiles с ценами, stat, bars, icon. Заготовку под будущие объекты не рисуй — "
                               "покажи сами объекты, а неизвестное значение пометь «?»")
        if set(kinds) == {"text"}:
            _fail(scene["id"], "сцене нужен графический блок (stat, dots, bars, cards, tiles, equation, receipt, "
                               "list, cycle, icon, row); заголовок и субтитры уже показаны, не дублируй их text")
        if kinds.count("text") > 1:
            _fail(scene["id"], "не больше одного блока text в сцене")
        # Money or a share spoken in the scene must be on screen as a number, not as icons or a caption.
        voice = next((s.get("voice", "") for s in scenes if s["id"] == scene["id"]), "")
        if re.search(MONEY, voice, re.I) and \
                not any(n.get("type") in NUMERIC for b in scene["blocks"] for n in _walk(b)):
            _fail(scene["id"], "в речи звучит сумма или доля — покажи её числом (stat, equation, receipt, bars)")
        if kinds.count("shape") > 1:
            _fail(scene["id"], "не больше одного shape в сцене; предметы показывай иконками (icon, tiles)")
        for i, block in enumerate(scene["blocks"]):
            check_block(block, f"{scene['id']}.blocks[{i}]")
    return result


def _walk(node):
    yield node
    for field in NESTED:
        value = node.get(field)
        for child in (value if isinstance(value, list) else [value] if isinstance(value, dict) else []):
            yield from _walk(child)


def _time(node, scene, words, fps, inherited):
    frame = inherited
    if "at" in node:
        idx = max(scene["firstWord"], min(node["at"], scene["lastWordExclusive"] - 1))
        frame = round(words[idx]["start"] * fps) - scene["startFrame"]
        frame = max(0, min(scene["endFrame"] - scene["startFrame"] - 1, frame))
    node["frame"] = max(frame, inherited)
    if node.get("focus"):
        last = scene["endFrame"] - scene["startFrame"] - 1
        node["focusFrames"] = sorted(
            max(0, min(last, round(words[max(scene["firstWord"], min(i, scene["lastWordExclusive"] - 1))]["start"] * fps)
                       - scene["startFrame"])) for i in node["focus"])
    for field in NESTED:
        value = node.get(field)
        for child in (value if isinstance(value, list) else [value] if isinstance(value, dict) else []):
            _time(child, scene, words, fps, node["frame"])


def _infer_focus(block, scene, words):
    """Recover missing word cues for named objects, leaving explicit direction alone."""
    for node in _walk(block):
        if node.get("focus") or "at" in node:
            continue
        label = node.get("title") if node.get("rows") else node.get("label")
        if not label or len(label.split()) != 1:
            continue
        key = stems(label)
        if key:
            for i in range(scene["firstWord"], scene["lastWordExclusive"]):
                if stems(words[i]["text"]) == key:
                    node["focus"] = [i]
                    break


def finalize(plan, art, words):
    """Attach blocks to storyboard scenes, convert word cues to frames and link keyed objects across scenes."""
    # Keep a short preposition with the following noun, including its measured onset.
    captions = plan.get("captions", [])
    by_frame = {round(w["start"] * plan["fps"]): i for i, w in enumerate(words)}
    for left, right in zip(captions, captions[1:]):
        body, _, tail = left["text"].rpartition(" ")
        i = by_frame.get(right["start"])
        if (body and tail.casefold() in {"с", "в", "на", "от", "из", "за", "к", "для", "по"} and i
                and words[i - 1]["text"].casefold() == tail.casefold()):
            boundary = round(words[i - 1]["start"] * plan["fps"])
            if left["start"] < boundary < right["start"]:
                left.update(text=body, end=boundary)
                right.update(text=tail + " " + right["text"], start=boundary)
    previous, previous_shapes, seen, last = {}, {}, {}, []
    for scene in plan["scenes"]:
        scene["title"] = accent_title(scene["title"], scene["voice"])
        if scene.get("events") and scene["events"][0]["action"] == "title":
            scene["events"][0]["text"] = scene["title"]
        used = set()  # objects of the previous scene that live on in this one
        blocks = _side_by_side(art[scene["id"]])
        # A stacked icon and number share one caption. Keep it with the number.
        for a, b in zip(blocks, blocks[1:]):
            if {a["type"], b["type"]} == {"icon", "stat"} and _same(a.get("label"), b.get("label")):
                (a if a["type"] == "icon" else b).pop("label")
        for block in blocks:
            if block.get("type") == "bars" and block.get("delta"):
                delta = block["delta"]
                if delta.get("suffix") == "%" and re.search(
                        rf"\bпочти (?:на )?{re.escape(str(delta.get('value')))}\s*%", scene["voice"], re.I):
                    delta["qualifier"] = "Почти"
            _on_screen(block)
            _infer_focus(block, scene, words)
            _time(block, scene, words, plan["fps"], 0)
        _light(blocks, scene, plan["fps"])
        # The graphic zone is never empty: the first visible object (a leaf, not an empty row or card frame)
        # is on screen from the cut, later ones follow their cues.
        leaves = [n for b in blocks for n in _walk(b) if not any(n.get(f) for f in NESTED if f != "rows")
                  or n.get("type") in ("receipt", "equation", "bars", "tiles", "list")]
        first = min((n.get("frame", 0) for n in leaves), default=0)
        if first > 0:
            for b in blocks:
                for node in _walk(b):
                    if node.get("frame", 0) <= first:
                        node["frame"] = 0
        current = {}
        for block in blocks:
            for node in _walk(block):
                key = node.get("key")
                if not key:
                    continue
                before = previous.get(key)
                if before is not None and before.get("type") == node.get("type") and not node.get("persist"):
                    # Unkeyed parts (the stat inside a card) belong to the same object and keep their values too.
                    for old, new in zip(_walk(before), _walk(node)):
                        if old.get("type") == new.get("type"):
                            _carry(old, new)
                            used.add(id(old))
                current[key] = node
        # Models often drop or rename keys; the same block with the same captions is still the same object on screen.
        for block in blocks:
            if block.get("persist"):
                continue
            before = previous_shapes.get(_shape(block))
            if before is not None:
                for old, new in zip(_walk(before), _walk(block)):
                    if old.get("type") == new.get("type"):
                        _carry(old, new)
                        used.add(id(old))
        # A choice whose second option is named in the last moments of a scene plays its step aside, check and
        # highlight at the start of the next scene, where the same choice continues (the voice runs over the cut).
        for block in blocks:
            if block.get("type") != "choice" or len(block.get("items", [])) != 2:
                continue
            before = next((b for b in last if b.get("type") == "choice" and b.get("key") == block.get("key")
                           and len(b.get("items", [])) == 2), None)
            if before is None:
                continue
            length = before.get("_length", 0)
            late = before["items"][1].get("frame", 0) >= length - round(plan["fps"] * 0.5)
            if late:
                before["items"][1]["frame"] = 10 ** 6  # not shown before the cut
                second = block["items"][1]
                second.pop("persist", None)
                second["frame"] = round(plan["fps"] * 0.15)
        # What does not continue leaves at the end of its scene instead of vanishing on the cut.
        for block in last:
            # Only the object itself continuing keeps it; a reused part (the burger icon inside new cards)
            # does not hold the old container on screen.
            if id(block) not in used:
                block["exit"] = True
        # An object that returns after a gap re-enters, but shows its known value instead of counting from zero.
        for block in blocks:
            for node in _walk(block):
                key = node.get("key") or _shape(node)
                old = seen.get(key)
                if old is not None and not node.get("persist") and old.get("type") == node.get("type"):
                    for a, b in zip(_walk(old), _walk(node)):
                        if a.get("value") == b.get("value") and isinstance(b.get("value"), (int, float)):
                            b["from"] = b["value"]
        for block in blocks:
            for node in _walk(block):
                seen[node.get("key") or _shape(node)] = node
        previous = current
        previous_shapes = {_shape(b): b for b in blocks}
        for block in blocks:
            block["_length"] = scene["endFrame"] - scene["startFrame"]
        scene["blocks"] = blocks
        scene.pop("paths", None)
        last = blocks
    for scene in plan["scenes"]:
        for block in scene["blocks"]:
            block.pop("_length", None)
            if CFG["render"].get("exact_amounts", True):
                for node in _walk(block):
                    units = node.get("prefix", "") + node.get("suffix", "")
                    if isinstance(node.get("value"), (float, int)) and re.search(r"[$€₽£%]|руб|сум|доллар|евро", units, re.I):
                        node["exact"] = True
    return plan


def _light(blocks, scene, fps):
    """Spoken-about highlight, as in the reference: everything is on screen, and the element the voice names turns
    orange until the voice moves on to the next one (or for about two seconds), then returns to its colour."""
    nodes = [n for b in blocks for n in _walk(b) if n.get("focusFrames")]
    starts = sorted({f for n in nodes for f in n["focusFrames"]})
    end = scene["endFrame"] - scene["startFrame"]
    for node in nodes:
        node["lit"] = [[f, min([s for s in starts if s > f] + [end, f + round(fps * 2.2)])] for f in node["focusFrames"]]
        node.pop("focusFrames")


def _side_by_side(blocks):
    """Two one-card `cards` blocks are one comparison: put them in one row (up to 3 cards), as in the reference,
    instead of stacking two tall cards that shrink the whole scene."""
    merged = []
    for block in blocks:
        last = merged[-1] if merged else None
        if block.get("type") == "cards" and last and last.get("type") == "cards" \
                and len(last["items"]) + len(block["items"]) <= 3:
            # Each card keeps the cue of the block it came from.
            last["items"] += [dict(item, at=item.get("at", block["at"])) if "at" in block else item
                              for item in block["items"]]
            continue
        if block.get("type") == "cards":
            block = dict(block, items=[dict(item, at=item.get("at", block["at"])) if "at" in block else item
                                       for item in block["items"]])
            block.pop("at", None)
        merged.append(block)
    return merged


def _carry(before, node):
    node["persist"] = True
    if "active" in before or "active" in node:
        node["fromActive"] = bool(before.get("active"))
    if isinstance(before.get("value"), (int, float)) and isinstance(node.get("value"), (int, float)):
        node["from"] = before["value"]
    if "count" in before and "count" in node:
        node["fromCount"] = before["count"]


def _shape(block):
    """Identity of a block for linking without keys: its type and the captions of all its parts."""
    names = [n.get(f, "") for n in _walk(block) for f in ("type", "label", "title", "caption", "icon")]
    return json.dumps(names, ensure_ascii=False)
