import unittest
import xml.etree.ElementTree as ET

from jsonschema import ValidationError
from studio import CFG
from tools.audio_analysis import foreign_names, make_ssml, russian_readings
from tools.validation import parse_ssml


class PronunciationTest(unittest.TestCase):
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
