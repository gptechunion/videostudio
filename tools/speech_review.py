"""Per-occurrence Russian readings, verified independently before reuse."""
import hashlib
import re
from filelock import FileLock

from studio import read, save
from tools.audio_analysis import ACCENT, BRANDS, LOANWORDS, NATURAL_RU, STRESS, WORD, key_for, plain
from tools.ru_numbers import NUMBER, cardinal, split_amount


TOKEN = re.compile(rf"(?:{NUMBER.pattern})|(?:{WORD.pattern})", re.I)
VOWEL = "аеёиоуыэюя"
CYRILLIC = re.compile(r"[а-яё́]+(?:[ -][а-яё́]+)*")
IPA = re.compile(r"[aɑɐʌəɛeiɪɨoɔuʊpbtdkgɡfvszʂʐɕʑt͡sdʒʃʲːˈˌmnrlɫxjʔɾ ]{1,100}")
LATIN = re.compile(r"[a-z]+(?:['-][a-z]+)*")
HOMOGRAPHS = {"замок", "замка", "замки", "мука", "муки", "плачу", "платите", "заплатите",
              "атлас", "дорога", "дороги", "белки", "орган", "уже", "все", "потом", "среда"}


def context_key(key, text, pos):
    # No author sentences in the shared dictionary.
    left = re.split(r"[.!?…]", text[:pos])[-1].split()[-5:]
    right = re.split(r"[.!?…]", text[pos+len(key):])[0].split()[:5]
    context = " ".join(left + ["_"] + right).casefold()
    return key + "@" + hashlib.sha256(context.encode()).hexdigest()[:24]


def normalized(reading):
    return reading.strip().lower().replace("ё́", "ё")


def valid_reading(key, reading):
    if not CYRILLIC.fullmatch(reading) or len(reading) > min(80, 4*len(key)+5):
        return False
    if not LATIN.fullmatch(key) and plain(reading).replace("ё", "е") != key.replace("ё", "е"):
        return False
    for part in re.split("[ -]", reading):
        count = sum(c in VOWEL for c in part)
        if not count or re.search(rf"(?<![{VOWEL}])́", part):
            return False
        marks = part.count(ACCENT) + part.count("ё")
        if marks > 1 or (count > 1 and not marks):
            return False
    return True


def valid_ipa(reading, ipa):
    if not IPA.fullmatch(ipa) or " " in ipa or " " in reading:
        return False
    vowels = "aɑɐʌəɛeiɪɨoɔuʊ"
    if sum(c in vowels for c in ipa) != sum(c in VOWEL for c in reading):
        return False
    marked = reading.replace("ё", "ё́")
    if ACCENT not in marked:
        return len([c for c in marked if c in VOWEL]) == 1
    return (ipa.count("ˈ") == 1 and
            sum(c in vowels for c in ipa.split("ˈ")[0]) ==
            sum(c in VOWEL for c in marked.split(ACCENT)[0])-1)


def dictionary(root):
    return root.parent / "pronunciation.ru.json"


def remember(root, entries):
    if not entries:
        return
    path = dictionary(root)
    with FileLock(str(path)+".lock", timeout=15):
        data = read(path) if path.exists() else {}
        for key, item in entries.items():
            # A later, conflicting suggestion must never silently replace a reading.
            data.setdefault(key, item)
        save(path, data)


class SpeechReview:
    def __init__(self, text, root):
        self.text = " ".join(text.split())
        self.plan, self.pending, self.words, self.numbers = {}, {}, {}, {}
        self.unconfirmed = []
        self.contexts = {}
        self.excerpts = {}
        path = dictionary(root)
        known = read(path) if path.exists() else {}
        for i, m in enumerate(TOKEN.finditer(self.text)):
            key = key_for(m[0])
            if NUMBER.fullmatch(m[0]):
                before = self.text[max(0, m.start()-64):m.start()]
                after = self.text[m.end():m.end()+48]
                if not split_amount(m[0])[1] and (not re.match(r"\s+[а-яё]", after, re.I)
                        or re.match(r"\s+(?:год\w*|г\.|тыс\w*|млн|млрд|миллион\w*|миллиард\w*)\b", after, re.I)
                        or re.search(r"[\d.,:/–-]$", before)):
                    continue
                self.numbers[i] = dict(id=i, value=m[0], before=before, after=after)
                continue
            if key in NATURAL_RU or key in STRESS or key in LOANWORDS or key in BRANDS or len(key)<2:
                continue
            if not (LATIN.fullmatch(key) or CYRILLIC.fullmatch(key)):
                continue
            if CYRILLIC.fullmatch(key) and sum(c in VOWEL for c in key) < 2 and ACCENT not in m[0]:
                continue
            context = context_key(key, self.text, m.start())
            self.contexts[i] = context
            cached = known.get(context) or (known.get(key) if key not in HOMOGRAPHS else None)
            if (cached and ACCENT not in m[0] and valid_reading(key, cached["reading"])
                    and valid_ipa(cached["reading"], cached["ipa"])):
                self.plan[i] = dict(cached, source="dictionary", word=m[0])
            else:
                self.words[i] = m[0]
                self.excerpts[i] = dict(before=self.text[max(0,m.start()-44):m.start()],
                                        after=self.text[m.end():m.end()+44])

    def inputs(self):
        return dict(tokens=[dict(id=i, word=w) for i,w in self.words.items()],
                    quantities=list(self.numbers.values()))

    def suggestions(self, rows):
        # A model may count positions in the raw sentence, including cached terms.
        # Only recover an id by spelling when the occurrence is unambiguous.
        accepted, conflicts = {}, set()
        for item in rows:
            i, word = item["id"], item["word"].casefold()
            key = key_for(word)
            if key in NATURAL_RU or key in LOANWORDS or key in BRANDS or key in STRESS:
                continue
            if self.words.get(i, "").casefold() != word:
                matches = [j for j, w in self.words.items() if w.casefold() == word]
                if len(matches) != 1:
                    self.unconfirmed.append(item["word"])
                    continue
                i = matches[0]
            if i in accepted and accepted[i]["reading"] != item["reading"]:
                conflicts.add(i)
            accepted[i] = item
        return {i:v for i,v in accepted.items() if i not in conflicts}

    def resolve(self, result, aliases, model, *, automatic_currency=True):
        hints = {v["id"]: v for v in result.get("grammar", [])}
        for i, item in self.numbers.items():
            reading = cardinal(item["value"], item["before"], hints.get(i), item["after"])
            if reading:
                self.plan[i] = dict(word=item["value"], reading=reading, source="number")
        if automatic_currency:
            self._currency_phrasing(hints)
        suggestions = self.suggestions(result.get("vocabulary", []))
        candidates = {}
        for i, word in self.words.items():
            key = key_for(word)
            if ACCENT in word:
                candidates[i] = dict(reading=normalized(word), scope="context")
            elif i in suggestions and suggestions[i]["word"].casefold() == word.casefold():
                candidates[i] = suggestions[i]
            elif key in aliases:
                candidates[i] = dict(reading=aliases[key], scope="stable")
        if not candidates:
            return
        # The second pass sees the original words but not the first model's guesses.
        checks = model("sound", profile="pronunciation", text=self.text,
                       terms=[dict(id=i, word=self.words[i], **self.excerpts[i]) for i in candidates])
        for item in checks["terms"]:
            i = item["id"]
            if i not in candidates or i in self.plan:
                continue
            word = self.words[i]
            key, reading, ipa = key_for(word), normalized(item["reading"]), item["ipa"]
            proposed = normalized(candidates[i]["reading"])
            if item["word"].casefold() != word.casefold() or item["scope"] == "skip":
                continue
            if proposed != reading and not (LATIN.fullmatch(key) and ACCENT not in proposed and plain(reading) == proposed):
                continue
            if not valid_reading(key, reading) or not valid_ipa(reading, ipa):
                continue
            entry = dict(reading=reading, ipa=ipa)
            self.plan[i] = dict(entry, word=word, source="verified")
            if ACCENT not in word:
                stable = (item["scope"] == candidates[i]["scope"] == "stable" and key not in HOMOGRAPHS
                          and len({normalized(v["reading"]) for j,v in candidates.items()
                                   if key_for(self.words[j]) == key}) == 1)
                self.pending[key if stable else self.contexts[i]] = entry
        self.unconfirmed.extend(self.words[i] for i in candidates if i not in self.plan)

    def _currency_phrasing(self, hints):
        """Allow elision only in a nearby run of prices in the same currency."""
        currency, last, anchor = None, -1, -1
        for i, number in self.numbers.items():
            _, unit = split_amount(number["value"])
            current = unit[:3]
            if current not in ("сум", "руб", "дол", "евр"):
                continue
            item = self.plan.get(i)
            if not item:
                currency = None
                continue
            choice = hints.get(i, {}).get("currency", "auto")
            # Reintroduce the unit on switches, after a digression or a long list.
            nearby = current == currency and i - last <= 18 and i - anchor <= 40
            ambiguous = re.match(r"\s+(?:из|за|в|на|по)\s+\d", number["after"], re.I)
            if nearby and not ambiguous and choice != "keep" and (choice == "omit" or i - last <= 12):
                item["reading"] = item["reading"].rsplit(" ", 1)[0]
                item["currency"] = "omitted"
            else:
                anchor = i
            currency, last = current, i

    def say_sum_once(self):
        """Keep the full price in captions and shorten only the spoken alias."""
        seen = False
        for i in sorted(self.numbers):
            item = self.plan.get(i)
            if item and item.get("source") == "number" and item["reading"].endswith(" сум"):
                if seen:
                    item["reading"] = item["reading"].removesuffix(" сум")
                seen = True

    def tokens(self, text):
        for m in TOKEN.finditer(text):
            i = self.position
            self.position += 1
            item = self.plan.get(i)
            if item and key_for(item["word"]) != key_for(m[0]):
                raise ValueError("Разметка произношения не соответствует словам сценария")
            yield m, item

    def reset(self):
        self.position = 0
