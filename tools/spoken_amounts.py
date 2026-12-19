"""Canonical Russian money and percentages for screen copy only, after voice alignment."""
import re


def _forms(values, names):
    return {word: value for value, group in zip(values, names.split(), strict=True)
            for word in group.split("/")}


_VALUES = {
    **_forms(range(20), """ноль/нуля/нуль один/одна/одного/одной два/две/двух три/трех/трёх
        четыре/четырех/четырёх пять/пяти шесть/шести семь/семи восемь/восьми девять/девяти
        десять/десяти одиннадцать/одиннадцати двенадцать/двенадцати тринадцать/тринадцати
        четырнадцать/четырнадцати пятнадцать/пятнадцати шестнадцать/шестнадцати
        семнадцать/семнадцати восемнадцать/восемнадцати девятнадцать/девятнадцати"""),
    **_forms(range(20, 100, 10), """двадцать/двадцати тридцать/тридцати сорок/сорока
        пятьдесят/пятидесяти шестьдесят/шестидесяти семьдесят/семидесяти
        восемьдесят/восьмидесяти девяносто/девяноста"""),
    **_forms(range(100, 1000, 100), """сто/ста двести/двухсот триста/трёхсот/трехсот
        четыреста/четырёхсот/четырехсот пятьсот/пятисот шестьсот/шестисот
        семьсот/семисот восемьсот/восьмисот девятьсот/девятисот"""),
}
_WORD = "(?:" + "|".join(_VALUES) + ")"
_AMOUNT = re.compile(
    rf"\b(?P<number>{_WORD}(?:\s+{_WORD})*)\s+"
    r"(?P<unit>процент(?:а|ов)?|доллар(?:а|ов)?|рубль|рубля|рублей|евро)\b", re.I)
_GAP = re.compile(rf"(?P<lead>\bне хватает\s+(?:(?:всего|ещё|еще|только)\s+)?)"
                  rf"(?P<number>{_WORD}(?:\s+{_WORD})*)(?=[.!?…]*$)", re.I)


def _cardinal(text):
    """Only accept hundreds + tens + units, or hundreds + a number under twenty."""
    values = [_VALUES[w] for w in text.casefold().split()]
    if len(values) == 1:
        return values[0]
    total = values.pop(0) if values[0] >= 100 else 0
    if len(values) == 1 and 0 < values[0] < 100:
        return total + values[0]
    if len(values) == 2 and 20 <= values[0] <= 90 and 0 < values[1] < 10:
        return total + sum(values)
    return None


def screen_amounts(text, previous=()):
    def convert(match):
        # Avoid interpreting the tail of an unsupported large or fractional amount.
        if re.search(r"(?:тысяч\w*|миллион\w*|цел\w*|с половиной|\d)\s+$",
                     text[:match.start()], re.I):
            return match[0]
        n = _cardinal(match["number"])
        if n is None:
            return match[0]
        unit = match["unit"].casefold()
        if unit.startswith("процент"):
            return f"{n}%"
        if unit.startswith("руб"):
            return f"{n} ₽"
        return ("€" if unit == "евро" else "$") + str(n)

    result = _AMOUNT.sub(convert, text)
    # Resolve "не хватает всего трёх" only directly after a single explicit price.
    if len(previous) == 1 and (gap := _GAP.search(result)):
        price = re.fullmatch(r"([$€])\d+(?:[.,]\d+)?", previous[0])
        n = _cardinal(gap["number"])
        if price and n is not None:
            result = result[:gap.start("number")] + price[1] + str(n) + result[gap.end("number"):]
    return result
