import unittest

from tools.audio_analysis import synthesis_times


class SynthesisTimesTest(unittest.TestCase):
    ssml = ('<speak xmlns="http://www.w3.org/2001/10/synthesis" '
            'xmlns:mstts="http://www.w3.org/2001/mstts"><voice>'
            '<mstts:silence type="Leading-exact" value="600ms"/>'
            '<prosody>Равно три? В магазине.</prosody></voice></speak>')

    def test_duplicate_lead_only_affects_first_sentence(self):
        words = [dict(text="Равно", start=1.2, end=2.1),
                 dict(text="три", start=1.48, end=2.1),
                 dict(text="В", start=1.41, end=1.55),
                 dict(text="магазине", start=1.55, end=2.2)]
        result = synthesis_times(words, self.ssml)
        self.assertEqual(result[0]["start"], .6)
        self.assertEqual(result[1]["end"], 1.41)
        self.assertEqual(result[2:], words[2:])
        self.assertEqual(words[0]["start"], 1.2)
        self.assertEqual(synthesis_times(result, self.ssml), result)
        self.assertEqual(synthesis_times(words, self.ssml.replace("три", "два")), words)
