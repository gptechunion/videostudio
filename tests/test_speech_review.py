import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import Mock


from studio import CFG, read
from tools.audio_analysis import make_ssml, restore_aliases, synthesis_times
from tools.ru_numbers import cardinal
from tools.speech_review import SpeechReview, remember, dictionary, valid_ipa
from tools.validation import parse_ssml


class ReviewTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name) / "project"

    def test_readings_stored_after_confirmation_only(self):
        text = "На витрине Nike."
        review = SpeechReview(text, self.root)
        item = dict(id=2, word="Nike", reading="на́йк", scope="stable")
        checker = Mock(return_value=dict(terms=[dict(item, ipa="ˈnajk")]))
        review.resolve(dict(vocabulary=[item]), {}, checker)
        self.assertNotIn("reading", checker.call_args.kwargs["terms"][0])
        self.assertFalse(dictionary(self.root).exists())
        remember(self.root, review.pending)
        new = SpeechReview("Купили Nike.", self.root.parent / "other")
        new.resolve({}, {}, checker)
        self.assertEqual(checker.call_count, 1)
        self.assertEqual(new.plan[1]["source"], "dictionary")
        self.assertNotIn(1, new.words)

    def test_disagreement_and_bad_ipa(self):
        review = SpeechReview("Каталог", self.root)
        item = dict(id=0, word="Каталог", reading="катало́г", scope="stable")
        for variant in (dict(reading="ката́лог", ipa="kɐˈtalək"), dict(ipa="kɐˈtalək"), dict(ipa="<bad>")):
            review.resolve(dict(vocabulary=[item]), {}, Mock(return_value=dict(terms=[dict(item, **variant)])))
            self.assertFalse(review.pending)
            self.assertFalse(review.plan)
        self.assertFalse(valid_ipa("за́мок", "zɐˈmok"))
        self.assertFalse(review.suggestions([dict(item, word="другое")]))
        self.assertEqual(list(review.suggestions([dict(item, id=99)])), [0])
        self.assertFalse(review.suggestions([item, dict(item, reading="ката́лог")]))

    def test_homographs_and_author_priority(self):
        text = "Пшеничная мука. Страшная мука."
        review = SpeechReview(text, self.root)
        items = [dict(id=1, word="мука", reading="мука́", ipa="mukˈa", scope="stable"),
                 dict(id=3, word="мука", reading="му́ка", ipa="mˈukə", scope="stable")]
        review.resolve(dict(vocabulary=items), {}, Mock(return_value=dict(terms=items)))
        remember(self.root, review.pending)
        self.assertNotIn("мука", read(dictionary(self.root)))
        self.assertFalse(SpeechReview("Новая мука.", self.root).plan)
        self.assertFalse(SpeechReview("Пшеничная му́ка.", self.root).plan)
        replay = SpeechReview(text, self.root)
        xml = make_ssml(text, [{"text":text}], "ru-RU", CFG["voices"]["ru-RU"], review=replay)
        self.assertEqual(parse_ssml(xml), text)
        self.assertLess(xml.index("mukˈa"), xml.index("mˈukə"))

    def test_concurrent_writes_and_no_replacement(self):
        with ThreadPoolExecutor(max_workers=4) as pool:
            list(pool.map(lambda n: remember(self.root, {str(n): {"reading": "а"}}), range(8)))
        remember(self.root, {"0": {"reading": "б"}})
        result = read(dictionary(self.root))
        self.assertEqual(len(result), 8)
        self.assertEqual(result["0"]["reading"], "а")

    def test_curated_readings_override_stale_dictionary_and_keep_spelling(self):
        remember(self.root, {"кроссовки": dict(reading="кроссо́вки", ipa="krɐˈsofkʲɪ"),
                             "кешбэк": dict(reading="кешбэ́к", ipa="kʲɪʐˈbɛk")})
        for word, alias in (("кешбек", "кэш бэк"), ("кешбэк", "кэш бэк"),
                            ("Кэшбэк", "кэш бэк"), ("кэшбек", "кэш бэк"),
                            ("кеш-бэк", "кэш бэк"), ("Cashback", "кэш бэк"),
                            ("кешбэком", "кэш бэком")):
            with self.subTest(word=word):
                text = f"Кроссовки и {word}."
                review = SpeechReview(text, self.root)
                review.resolve({"vocabulary": [dict(id=2, word=word, reading="ошибка")]}, {}, Mock())
                self.assertFalse(review.unconfirmed)
                self.assertFalse(review.words)
                self.assertFalse(review.plan)
                xml = make_ssml(text, [{"text": text}], "ru-RU", CFG["voices"]["ru-RU"],
                                aliases={"кроссовки": "ошибка"}, review=review)
                self.assertIn(f'<sub alias="{alias}">{word}</sub>', xml)
                self.assertNotIn("phoneme", xml)
                self.assertNotIn("ошибка", xml)
                self.assertEqual(parse_ssml(xml), text)

    def test_sum_once_only_shortens_the_voice(self):
        text = "Кофе за 32 000 сум. Добавить круассан за 16 000 сум? Чек вырос на 50%."
        review = SpeechReview(text, self.root)
        review.resolve({}, {}, Mock(), automatic_currency=False)
        self.assertEqual(sum(v["reading"].endswith(" сум") for v in review.plan.values()), 2)
        review.say_sum_once()
        xml = make_ssml(text, [{"text": text}], "ru-RU", CFG["voices"]["ru-RU"], review=review)
        self.assertIn('alias="тридцать две тысячи сум"', xml)
        self.assertIn('alias="шестнадцать тысяч">16 000 сум', xml)
        self.assertIn('alias="пятьдесят процентов"', xml)
        self.assertEqual(parse_ssml(xml), text)

    def test_currency_in_context(self):
        text = ("Бариста, капучино и круассан. Кофе за 32 000 сум. Добавить круассан за 16 000 сум? "
                "Было 5 €, стало 6 евро. Скидка 10%. Теперь 10 000 сум.")
        review = SpeechReview(text, self.root)
        self.assertFalse({"Бариста", "капучино", "круассан"}.intersection(review.words.values()))
        review.resolve({}, {}, Mock())
        self.assertEqual([v["reading"] for v in review.plan.values()],
                         ["тридцать две тысячи сум", "шестнадцать тысяч", "пять евро", "шесть",
                          "десять процентов", "десять тысяч сум"])
        xml = make_ssml(text, [{"text":text}], "ru-RU", CFG["voices"]["ru-RU"], review=review)
        self.assertEqual(parse_ssml(xml), text)

    def test_currency_returns_after_topic_change_or_gap(self):
        text = "Было 5 $. Теперь 6 долларов. " + "слово " * 20 + "7 $. Цена 8 $."
        review = SpeechReview(text, self.root)
        hints = [dict(id=i, currency="keep" if n==1 else "omit") for n,i in enumerate(review.numbers)]
        review.resolve(dict(grammar=hints), {}, Mock())
        self.assertEqual([v["reading"] for v in review.plan.values()],
                         ["пять долларов", "шесть долларов", "семь долларов", "восемь"])

    def test_amounts(self):
        for value, before, after, expected in (
            ("32 000 сум", "вместо ", "", "тридцати двух тысяч сум"),
            ("21 500 сум", "вы заплатите ", "", "двадцать одну тысячу пятьсот сум"),
            ("32 000 ₽", "за ", "", "тридцать две тысячи рублей"),
            ("1 200 002 ₽", "", "", "один миллион двести тысяч два рубля"),
            ("12,5%", "с ", " до 15%", "двенадцати целых пяти десятых процента"),
            ("5%", "с ", " до 10%", "пяти процентов"),
            ("2%", "к ", "", "двум процентам"),
            ("$21", "от ", "", "двадцати одного доллара"),
        ):
            self.assertEqual(cardinal(value, before, after=after), expected)
        self.assertIsNone(cardinal("2026", "в "))
        self.assertEqual(cardinal("2", "", dict(case="n", gender="f")), "две")
        self.assertFalse(SpeechReview("В 2026 году.", self.root).numbers)

    def test_timing_and_subtitles_keep_digits(self):
        text = "32 000 сум. Далее."
        review = SpeechReview(text, self.root)
        review.resolve({}, {}, Mock())
        xml = make_ssml(text, [{"text":text}], "ru-RU", CFG["voices"]["ru-RU"], review=review)
        self.assertEqual(parse_ssml(xml), text)
        words = [dict(text=w, start=1.2+i*.2, end=2.2) for i,w in
                 enumerate("тридцать две тысячи сум Далее".split())]
        words[-1].update(start=1.8, end=2.5)
        fixed = synthesis_times(restore_aliases(words, xml), xml)
        self.assertEqual(fixed[0], dict(text="32 000 сум", start=.6, end=2.2-.6))
