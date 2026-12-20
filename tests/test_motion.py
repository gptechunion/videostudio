import unittest
from tools.motion import amount_cues, direct_motion, is_total, products


def shot(layout, source, numbers=(), labels=(), photo=0):
    return dict(layout=layout, source=source, startFrame=0, endFrame=96,
                numbers=list(numbers), labels=list(labels), photo=photo)


class MotionTest(unittest.TestCase):
    def test_verified_total_and_currency(self):
        self.assertTrue(is_total(["$6", "$3,50", "$3"], "$12.50"))
        self.assertTrue(is_total(["200 ₽", "100 ₽"], "300 ₽"))
        self.assertFalse(is_total(["$6", "€2"], "$8"))
        self.assertFalse(is_total(["$6", "$2"], "$7"))

    def test_receipt_continuity(self):
        receipt = shot("receipt", "Кофе и круассан", ["200 ₽", "100 ₽"], ["Кофе", "Круассан"])
        total = shot("stat", "Вместе 300 ₽", ["300 ₽"])
        deal = shot("stat", "В наборе 250 ₽", ["250 ₽"])
        rows = [receipt, total, deal]
        images = direct_motion(dict(fps=24, scenes=rows), [])
        self.assertEqual(images, {"coffee", "croissant"})
        self.assertEqual(total["bill"]["values"], receipt["numbers"])
        self.assertEqual(deal["oldPrice"], "300 ₽")
        self.assertEqual(deal["motion"]["items"], ["coffee", "croissant"])

    def test_cues_from_measured_words(self):
        words = [("стоит", .1), ("шесть", .5), ("долларов", .9),
                 ("затем", 1.3), ("три", 2.8), ("доллара", 3)]
        self.assertEqual(amount_cues(words, ["$6", "$3"], 4), [.5, 2.8])

    def test_keep_author_photo(self):
        photo = shot("hero", "Бургер и кола", photo=1)
        self.assertFalse(direct_motion(dict(fps=24, scenes=[photo]), []))
        self.assertEqual(photo["motion"]["items"], [])
        self.assertEqual(products("Бургер, картошка фри и кола."), ["burger", "fries", "cola"])
        self.assertFalse(products("Яблочный сок, кофеин, школа"))

    def test_no_false_discount(self):
        for price in ("$9", "$8", "€6"):
            rows = [shot("receipt", "Картошка фри и кола", ["$5", "$3"], ["Фри", "Кола"]),
                    shot("stat", "Итого восемь долларов", ["$8"]),
                    shot("stat", "Цена комбо", [price])]
            direct_motion(dict(fps=24, scenes=rows), [])
            self.assertNotIn("oldPrice", rows[-1])

    def test_bundle_reveal_and_reset(self):
        rows = [shot("hero", "Бургер или набор"),
                shot("hero", "Бургер, картошка фри и кола"),
                shot("focus", "Смена темы"),
                shot("focus", "Заказ книги")]
        direct_motion(dict(fps=24, scenes=rows), [{"text":"набор", "start":2.0}])
        self.assertEqual(rows[0]["motion"]["items"], ["burger", "fries", "cola"])
        self.assertEqual(rows[0]["motion"]["entry"], 2.0)
        self.assertEqual(rows[-1]["motion"]["items"], [])
