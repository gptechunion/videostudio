import unittest
import xml.etree.ElementTree as ET

from jsonschema import ValidationError
from studio import CFG
from tools.audio_analysis import (foreign_names, make_ssml, russian_readings,
                                  stress_checks, reviewed_stresses, plain)
from tools.validation import parse_ssml


class PronunciationTest(unittest.TestCase):
    def test_contextual_imperative_stress_is_voice_only(self):
        text = "Секрет прост: предложите клиенту кофе. Что вы предложите завтра?"
        checks = stress_checks(text)
        self.assertEqual(checks[0]["options"], ["предложи́те"])
        for invalid in ([], ["предло́жите", "предло́жите"], ["предложи́те", "предложите"]):
            with self.assertRaises(ValidationError):
                reviewed_stresses(checks, {"stresses": invalid})
        review = reviewed_stresses(checks, {"stresses": ["предложи́те", "предло́жите"]})
        for expressive in (True, False):
            settings = dict(CFG["voices"]["ru-RU"], expressive=expressive)
            xml = make_ssml(text, [{"text": "Секрет прост: предложите клиенту кофе."}, {"text": "Что вы предложите завтра?"}],
                            "ru-RU", settings, stresses=review)
            self.assertEqual(parse_ssml(xml), text)
            tags = ET.fromstring(xml).findall(".//{*}phoneme")
            self.assertEqual([t.get("ph") for t in tags], ["prʲɪdlʌʒˈɨtʲɪ", "prʲɪdlˈɔʒɨtʲɪ"])

    def test_demo_readings_are_bound_to_context(self):
        text = ("Позвоните клиенту и предложите ему новый каталог. "
                "На холме стоит старинный замок. На двери висит замок.")
        checks = stress_checks(text)
        self.assertEqual([checks[i]["options"] for i in (0, 2, 3)],
                         [["предложи́те"], ["за́мок"], ["замо́к"]])
        review = reviewed_stresses(checks, {"stresses": ["предложи́те", "стои́т", "за́мок", "замо́к"]})
        xml = make_ssml(text, [{"text": text}], "ru-RU", CFG["voices"]["ru-RU"], stresses=review)
        self.assertEqual(parse_ssml(xml), text)
        self.assertEqual([t.get("ph") for t in ET.fromstring(xml).findall(".//{*}phoneme")],
                         ["prʲɪdlʌʒˈɨtʲɪ", "stɐˈjit", "zˈamək", "zʌmˈɔk"])
        self.assertEqual(stress_checks("Дверной за́мок")[0]["options"], ["за́мок"])

    def test_stress_review_keeps_explicit_marks(self):
        text = "Предло́жите? Маржа растёт. Эффект нулевой цены. Цены выросли."
        choices = ["предло́жите", "маржа́", "цены́", "це́ны"]
        checks = stress_checks(text)
        self.assertEqual([c["options"] for c in checks], [[word] for word in choices])
        review = reviewed_stresses(checks, {"stresses": choices})
        xml = make_ssml(text, [{"text": text}], "ru-RU", CFG["voices"]["ru-RU"], stresses=review)
        self.assertEqual(parse_ssml(xml), plain(text))

    def test_question_melody_and_pauses(self):
        text = "Сколько стоит этот крем? Вы бы его купили? Давайте проверим."
        xml = make_ssml(text, [{"text": text}], "ru-RU", CFG["voices"]["ru-RU"])
        root = ET.fromstring(xml)
        wh, polar, answer = root.findall(".//{*}prosody")
        self.assertNotEqual(wh.get("contour"), polar.get("contour"))
        self.assertNotEqual(polar.get("pitch"), answer.get("pitch"))
        pauses = root.findall(".//{*}break")
        self.assertEqual(len(pauses), 2)
        self.assertEqual(pauses[0].get("time"), "350ms")
        self.assertGreater(int(wh.get("volume")), int(answer.get("volume")))
        self.assertIn('type="Comma-exact" value="125ms"', xml)
        self.assertEqual(parse_ssml(xml), text)

    def test_no_break_inside_clause_or_decimal(self):
        parts = [{"text": "Крем,"}, {"text": "например, стоит 12.50 евро."},
                 {"text": "Второй стоит пять евро."}, {"text": "Выбор за вами."}]
        text = " ".join(p["text"] for p in parts)
        settings = dict(CFG["voices"]["ru-RU"], rate="+10%", sentence_ms=0)
        xml = make_ssml(text, parts, "ru-RU", settings)
        spans = ET.fromstring(xml).findall(".//{*}prosody")
        self.assertEqual(len(spans), 3)
        self.assertNotEqual(spans[0].get("rate"), spans[1].get("rate"))
        self.assertNotIn("<break", xml)
        self.assertEqual(parse_ssml(xml), text)

    def test_optional_direction_and_manual_rate(self):
        parts = [{"text": "Обычная фраза."}, {"text": "А цена уже изменилась.", "delivery": "contrast"},
                 {"text": "Это ещё не всё."}]
        text = " ".join(p["text"] for p in parts)
        settings = dict(CFG["voices"]["ru-RU"], rate="+7%")
        xml = make_ssml(text, parts, "ru-RU", settings)
        self.assertIsNotNone(ET.fromstring(xml).findall(".//{*}prosody")[1].get("contour"))
        for language in ["ru-RU", "en-US"]:
            xml = make_ssml(text, parts, language, dict(settings, expressive=False))
            spans = ET.fromstring(xml).findall(".//{*}prosody")
            self.assertEqual([x.attrib for x in spans], [{"rate": "+7%"}])

    def test_brand_spelling_variants_and_stress(self):
        text = "McDonald’s, McDonald's, McDonalds и Макдональдс. Маржа растёт."
        self.assertEqual(foreign_names(text), [])
        xml = make_ssml(text, [{"text": text}], "ru-RU", CFG["voices"]["ru-RU"])
        self.assertEqual(parse_ssml(xml), text)
        tags = ET.fromstring(xml).findall(".//{*}phoneme")
        self.assertEqual([t.get("ph") for t in tags], ["mɐkˈdonəlʲt͡s"] * 4 + ["mərˈʒa"])

    def test_russian_alias_is_speech_only(self):
        text = "Acme и ACME. Sephora."
        names = foreign_names(text)
        result = {"readings": [{"name": "Acme", "ru": "Акме"}]}
        aliases = russian_readings(names, result)
        xml = make_ssml(text, [{"text": text}], "ru-RU", CFG["voices"]["ru-RU"], aliases)
        self.assertEqual(parse_ssml(xml), text)
        self.assertEqual(xml.count('alias="Акме"'), 2)
        self.assertIn(">Sephora</phoneme>", xml)

    def test_missing_or_inconsistent_readings_rejected(self):
        for values in ([], ["Acme"], ["<voice>"], ["Акме", "Экми"]):
            with self.assertRaises(ValidationError):
                russian_readings(["Acme"], {"readings": [dict(name="Acme", ru=x) for x in values]})
