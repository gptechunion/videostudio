import unittest
from xml.etree import ElementTree as ET

from studio import CFG
from tools.audio_analysis import make_ssml, restore_aliases
from tools.editorial import NUMBER, chart
from tools.motion import direct_motion, is_total
from tools.validation import parse_ssml


class CoffeePrices(unittest.TestCase):
    def xml(self, text):
        xml = make_ssml(text, [{"text": text}], "ru-RU", CFG["voices"]["ru-RU"])
        self.assertEqual(parse_ssml(xml), " ".join(text.split()))
        return xml

    def test_thousands_and_loan_words(self):
        text = ("За 32 000 сум. Вместо 32 000 сум выходит 48 000 сум. "
                "16 000 сум, 21000 сум, 112 000 сум. Кросс-селлинг и cross-selling.")
        xml = self.xml(text)
        self.assertEqual([node.get("alias") for node in ET.fromstring(xml).findall(".//{*}sub")],
                         ["тридцать две тысячи", "тридцати двух тысяч", "сорок восемь тысяч",
                          "шестнадцать тысяч", "двадцать одна тысяча", "сто двенадцать тысяч",
                          "кросс сэлинг", "кросс сэлинг"])

    def test_boundary_repair(self):
        words = [dict(text=t, start=i, end=i+.7) for i,t in enumerate(
            ["тридцать", "две", "тысячи", '">32 000 сум', "кросс", "сэлинг"])]
        corrected = restore_aliases(words, self.xml("32 000 сум. Кросс-селлинг."))
        self.assertEqual([w["text"] for w in corrected], ["32 000", "сум", "Кросс-селлинг"])
        self.assertEqual((corrected[0]["start"], corrected[0]["end"]), (0, 2.7))
        self.assertEqual(corrected[-1]["start"], 4)

    def test_grouping_and_chart(self):
        for space in (" ", "\u00a0", "\u202f"):
            amount = "32" + space + "000 сум"
            self.assertEqual(NUMBER.findall("Вместо "+amount+" уже 48 000 сум."), [amount, "48 000 сум"])
            self.assertTrue(is_total([amount, "16 000 сум"], "48 000 сум"))
            self.assertEqual(chart([amount, "800 сум"]), [1, .025])
        self.assertFalse(is_total(["32 000 сум", "16 000 ₽"], "48 000 сум"))

    def test_carry_prior_price_only_for_real_addition(self):
        for verb, expected in (("добавить", "receipt"), ("заменить", "stat")):
            rows = [dict(source="Капучино за 32 000 сум", layout="stat", numbers=["32 000 сум"],
                         photo=0, startFrame=0, endFrame=72),
                    dict(source=f"Предлагают {verb} круассан за 16 000 сум", layout="stat",
                         numbers=["16 000 сум"], photo=0, startFrame=72, endFrame=144)]
            direct_motion(dict(scenes=rows, fps=24), [dict(text="16 000", start=5), dict(text="сум", start=5.6)])
            self.assertEqual(rows[1]["motion"]["kind"], expected)
            if expected == "receipt":
                self.assertEqual(rows[1]["labels"], ["Капучино", "Круассан"])
                self.assertEqual(rows[1]["numbers"], ["32 000 сум", "16 000 сум"])
                self.assertEqual(rows[1]["motion"]["cues"], [0, 2])
