import unittest

from jsonschema import ValidationError

from tools.editorial import NUMBER, verify
from tools.narrated import clean_copy, fit_layouts, screen_rows, validate_titles
from tools.spoken_amounts import screen_amounts


class ScreenAmountsTest(unittest.TestCase):
    def test_mcdonalds_board_and_editor_use_same_prices(self):
        script = ["При заказе от десяти долларов.", "Вы собирались потратить семь долларов.",
                  "Но до подарка не хватает всего трёх.", "Чек увеличивается почти на сорок три процента."]
        rows = [dict(id=f"s{i}", source=text) for i, text in enumerate(script)]
        screen = list(screen_rows(rows))
        self.assertEqual([r["source"] for r in rows], script)
        values = ["$10", "$7", "$3", "43%"]
        self.assertEqual([NUMBER.findall(r["source"]) for r in screen], [[value] for value in values])
        result = {"scenes": [dict(id="s0", title="Картошка бесплатно", detail="При заказе от $10."),
                             dict(id="s1", title="Ваш план", detail="Семь долларов"),
                             dict(id="s2", title="До подарка", detail="Не хватает $3"),
                             dict(id="s3", title="Чек растёт", detail="Почти на 43%")]}
        checked = validate_titles(result, screen)
        art = {"scenes": [dict(id=r["id"], layout="stat", labels=[], photo=0) for r in screen]}
        verify(art, screen, "edit", 0)
        for row, value in zip(checked, values):
            self.assertEqual(NUMBER.findall(row["detail"]), [value])
            row.update(layout="stat", numbers=[value])
            clean_copy(row)
            self.assertFalse(NUMBER.search(row["detail"]))
        self.assertEqual(checked[-1]["detail"], "Почти на")

    def test_only_the_current_anchor_price_is_shown(self):
        rows = list(screen_rows([
            dict(id="s10", source="Первая цена — 25 долларов."),
            dict(id="s11", source="На её фоне товар за 10 долларов перестаёт быть дорогим."),
        ]))
        self.assertEqual([r["numbers"] for r in rows], [["$25"], ["$10"]])
        for detail in ("На фоне $25 товар за $10", "На фоне 25 долларов товар за 10 долларов"):
            result = {"scenes": [dict(id="s10", title="Точка отсчёта", detail="$25"),
                                 dict(id="s11", title="Выгодная покупка", detail=detail)]}
            self.assertEqual(validate_titles(result, rows)[1]["detail"], "$10")
        for detail in ("$25", "€10", "$100"):
            with self.assertRaises(ValidationError):
                validate_titles({"scenes": [dict(id="s11", title="Покупка", detail=detail)]}, rows[1:])

    def test_title_number_does_not_absorb_first_word_of_detail(self):
        rows = [dict(id="s16", source="Большинство выберет вариант за 10.")]
        entry = dict(id="s16", title="Большинство выберет за 10", detail="С приятным чувством экономии.")
        self.assertEqual(validate_titles({"scenes": [entry]}, rows)[0], entry)
        self.assertEqual(NUMBER.findall("Пауза 10 с"), ["10 с"])
        with self.assertRaises(ValidationError):
            validate_titles({"scenes": [dict(entry, title="Пауза 10 с")]}, rows)

    def test_real_comparisons_and_conditions_stay_intact(self):
        rows = list(screen_rows([dict(id="s01", source="Было 25 долларов, стало 10 долларов.")]))
        entry = dict(id="s01", title="Новая цена", detail="Было $25, стало $10")
        self.assertEqual(validate_titles({"scenes": [entry]}, rows)[0]["detail"], "Было $25, стало $10")
        with self.assertRaises(ValidationError):
            validate_titles({"scenes": [dict(entry, detail="Было $10, стало $25")]}, rows)
        self.assertEqual(screen_amounts("10 000 долларов и 20,50 евро"), "$10 000 и €20,50")

    def test_invalid_values_and_missing_qualification(self):
        screen = list(screen_rows([dict(id="s07", source="Рост почти на сорок три процента.")]))
        for detail in ("Почти на 34%", "На 43%", "Почти на $43", "Почти на 43", "Почти на 43% и 5%"):
            with self.subTest(detail=detail), self.assertRaises(ValidationError):
                validate_titles({"scenes": [dict(id="s07", title="Рост чека", detail=detail)]}, screen)
        with self.assertRaises(ValidationError):
            validate_titles({"scenes": [dict(id="s07", title="Подарок", detail="За $3")]},
                            [dict(id="s07", source="Подарок за покупку.")])

    def test_explicit_units_and_context_limits(self):
        for spoken, expected in (("Сто двадцать три рубля", "123 ₽"),
                                 ("До двадцати пяти процентов", "До 25%"),
                                 ("За девяносто девять евро", "За €99"),
                                 ("Один доллар", "$1"), ("от $10 до $15", "от $10 до $15"),
                                 ("Две тысячи три доллара", "Две тысячи три доллара"),
                                 ("Ещё один продукт", "Ещё один продукт")):
            self.assertEqual(screen_amounts(spoken), expected)
        for prev in ([], ["43%"], ["$7", "$9"]):
            self.assertEqual(screen_amounts("Не хватает трёх.", prev), "Не хватает трёх.")
        self.assertEqual(screen_amounts("Не хватает трёх дней.", ["$7"]), "Не хватает трёх дней.")

    def test_no_invented_bars_for_margin_comparison(self):
        rows = [dict(id="s09", source="Дополнительная маржа выше себестоимости подарка."),
                dict(id="s10", source="Прирост 43%."),
                dict(id="s11", source="План $7, заказ $10.")]
        art = {"scenes": [dict(id=r["id"], layout="bars", labels=["Маржа", "Цена"], photo=0)
                          for r in rows]}
        quantities = {r["id"]: NUMBER.findall(r["source"]) for r in rows}
        fit_layouts(art, quantities)
        checked = verify(art, rows, "edit", 0)
        self.assertEqual([s["layout"] for s in checked], ["focus", "stat", "bars"])
        self.assertEqual(checked[0]["labels"], [])
        self.assertEqual(checked[2]["labels"], ["Маржа", "Цена"])
