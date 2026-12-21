import base64
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch, Mock

from studio import ENV, read
from providers.azure_images import create_png
from tools.product_art import direct_products, inventory, LIBRARY, match_photo, prepare_art, visual_notes
from tools.render import FrameReviewError, render
from tools.shot_review import review_shots


class ProductArtTest(unittest.TestCase):
    def test_color_and_price_even_when_editor_swaps_products(self):
        names = ["Красная сумка", "Синяя сумка"]
        rows = [dict(id="a", source="Синяя сумка стоит триста рублей.", numbers=["300 ₽"])]
        art = {"a": dict(photo=1, layout="focus", labels=[])}
        self.assertEqual(len(direct_products(rows, names, art)), 1)
        self.assertEqual(art["a"], dict(photo=2, layout="stat", labels=[]))
        self.assertEqual(match_photo("Сумка", names), 0)
        self.assertEqual(match_photo("Помаду за триста рублей", ["Крем и помада", "Помада"]), 2)

    def test_catalog_and_notes(self):
        text = "Один плюс один равно три? Синяя футболка. Оранжевая. Салатовая."
        names, keys = inventory(text, [])
        self.assertEqual(keys, ["offer", "blue-shirt", "orange-shirt", "lime-shirt", "shirt-set"])
        self.assertEqual(match_photo("Оранжевая стоит сто рублей", names), 3)
        self.assertEqual(match_photo("Синяя футболка", names), 2)
        self.assertEqual(inventory(text, ["Мой снимок"]), (["Мой снимок"], []))
        self.assertEqual(inventory("Крем для торта", [])[0], [])
        self.assertEqual(visual_notes("Крем. Помада.", [dict(phrase="Помада", visual="hero")]), ["hero"])

    def test_author_inventory_is_not_replaced_or_billed(self):
        with patch.dict(ENV, VS_IMAGE_DEPLOYMENT="demo"), tempfile.TemporaryDirectory() as tmp:
            usage = Mock()
            names = prepare_art("Мяч", ["Мой мяч"], {"subjects": ["Мяч"]}, Path(tmp), usage, Mock())
            usage.assert_not_called()
            self.assertEqual(names, ["Мой мяч"])

    def test_azure_request_and_alpha(self):
        usage = Mock()
        with patch.dict(ENV, VS_FOUNDRY_BASE_URL="https://example.test/openai/v1",
                        VS_IMAGE_DEPLOYMENT="demo", VS_FOUNDRY_API_KEY="test"), \
                patch("providers.azure_images.build_opener") as opener:
            response = opener.return_value.open.return_value
            # Use a real transparent studio fixture to exercise the response contract.
            payload = (LIBRARY / "cream.png").read_bytes()
            response.__enter__.return_value = io.BytesIO(json.dumps(
                {"data": [{"b64_json": base64.b64encode(payload).decode()}]}).encode())
            with self.assertRaisesRegex(ValueError, "1024"):
                create_png("Крем", usage)
            request = opener.return_value.open.call_args.args[0]
            self.assertEqual(json.loads(request.data)["background"], "transparent")
            usage.assert_called_once_with("image_calls", 1)

    def test_generated_photos_are_reused_and_grounded(self):
        with patch.dict(ENV, VS_IMAGE_DEPLOYMENT="demo"), tempfile.TemporaryDirectory() as tmp, \
                patch("providers.azure_images.create_png", return_value=b"png") as generate:
            names = prepare_art("Мяч и кофе", [], {"subjects": ["Мяч", "Кофе", "Часы", "мяч"]},
                                Path(tmp), Mock(), Mock())
            self.assertEqual(names, ["Мяч"])
            generate.assert_called_once()
            self.assertEqual((Path(tmp)/"photo-1.png").read_bytes(), b"png")

    def test_review_distinguishes_total_from_item_price(self):
        row = dict(id="x", source="Теперь в чеке восемьсот рублей.", title="Шапка",
                   detail="В чеке", photo=1, numbers=["800 ₽"], layout="stat")
        plan = dict(photos=["Шапка и шарф"], scenes=[row])
        review_shots(plan)
        self.assertEqual((row["title"], row["detail"]), ("Сумма чека", ""))
        row.update(source="Итого почти восемьсот рублей.", detail="Почти")
        self.assertEqual(review_shots(plan), [])

    def test_gift_threshold_and_formula(self):
        rows = [
            dict(id="a", source="Один плюс один равно три?", title="Один плюс один равно три?",
                 detail="", photo=1, numbers=[], layout="hero"),
            dict(id="b", source="Кепка.", title="Кепка", detail="", photo=2, numbers=[], layout="hero"),
            dict(id="c", source="Её дают в подарок при покупке от ста рублей.", title="Акция",
                 detail="", photo=0, numbers=["100 ₽"], layout="stat"),
        ]
        review_shots(dict(photos=["Акция 1+1=3", "Кепка"], scenes=rows))
        self.assertEqual(rows[0]["title"], "Как работает акция?")
        self.assertEqual((rows[2]["photo"], rows[2]["detail"]), (2, "При покупке от"))

    def test_frame_retry_is_local_and_bounded(self):
        plan = dict(narrated=True, scenes=[dict(id="a", layout="question", motion={"kind":"question"}),
                                          dict(id="b", layout="hero")])
        failure = FrameReviewError(["a"], {"a"})
        with tempfile.TemporaryDirectory() as tmp, patch("tools.render._render_once", side_effect=[failure, None]) as run:
            dest = Path(tmp)
            (dest/"video.mp4").touch()
            render(plan, None, dest, lambda: None)
            self.assertEqual(run.call_count, 2)
            self.assertEqual(read(dest/"plan.json")["scenes"][0]["motion"]["kind"], "hero")
            self.assertNotIn("compactTitle", plan["scenes"][1])
