import json
import os
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

from PIL import Image, ImageDraw

import orchestrator as cli
import web_app
from studio import ENV, read
from tools.direction import direct
from tools.render import check_circle
from tools.editorial import NUMBER, beats, chart
from tools.validation import validate


class EditorialTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        override = patch.object(cli, "PROJECTS", self.folder)
        override.start()
        self.addCleanup(override.stop)

    def command(self, *args):
        # Archived projects retain their original rendering contracts.
        parsed = cli.parser().parse_args(args)
        if parsed.cmd == "new":
            parsed.profile = "editorial"
            return cli.create(parsed)
        return cli.project_command(parsed, self.folder / parsed.id)

    def new(self, text, *args):
        path = self.folder / "input.txt"
        path.write_text(text, encoding="utf8")
        return self.command(
            "new",
            "--script",
            str(path),
            "--profile",
            "editorial",
            "--planner",
            "local",
            *args,
        )["id"]

    def test_storyboard(self):
        with patch(
            "pipeline.azure_foundry.generate",
            side_effect=AssertionError("Unexpected network"),
        ):
            pid = self.new(
                "Что изменилось?\nВремя: Пешком 20 мин; Метро 10 мин.\nПуть: Дом → Парк → Офис",
                "--cta",
                "Подпишитесь",
            )
            status = self.command("run", pid, "--to", "edit")
            plan = read(Path(status["artifacts"]["plan.json"]))
            self.assertEqual(plan["fps"], 24)
            scenes = plan["scenes"]
            self.assertEqual(
                [s["layout"] for s in scenes], ["question", "bars", "steps", "cta"]
            )
            self.assertEqual(scenes[1]["ratios"], [1, 0.5])
            self.assertEqual(scenes[2]["labels"], ["Дом", "Парк", "Офис"])
            self.assertEqual(
                [s["startFrame"] for s in scenes],
                [0] + [s["endFrame"] for s in scenes[:-1]],
            )
            self.assertEqual(plan["durationFrames"], scenes[-1]["endFrame"])
            self.assertEqual(
                status["done"], self.command("run", pid, "--to", "edit")["done"]
            )

    def test_examples(self):
        for name, layout in (
            ("combo", "receipt"),
            ("coffee", "stat"),
            ("energy", "steps"),
            ("battery", "bars"),
        ):
            with self.subTest(name=name):
                src = Path(__file__).resolve().parents[1] / "examples" / (name + ".txt")
                pid = self.new(src.read_text("utf-8"))
                status = self.command("run", pid, "--to", "edit")
                scenes = read(Path(status["artifacts"]["plan.json"]))["scenes"]
                self.assertIn(layout, [s["layout"] for s in scenes])
                if name == "combo":
                    bars = next(s for s in scenes if s["layout"] == "bars")
                    self.assertEqual(bars["ratios"], [0.6, 1.0])

    def test_currency_and_units(self):
        self.assertEqual(NUMBER.findall("Билет $3,50 или 200 ₽."), ["$3,50", "200 ₽"])
        self.assertEqual(chart(["3 кг", "7 км"]), [])
        self.assertEqual(chart(["0", "0"]), [])
        self.assertEqual(chart(["-3%", "7%"]), [])
        self.assertEqual(chart(["$2,50", "$10"]), [0.25, 1])

    def test_author_text(self):
        source = "Нам важно увидеть свет.\n" + "Разные слова " * 19
        self.assertEqual(
            " ".join(s["source"] for s in beats(source)), " ".join(source.split())
        )
        with self.assertRaises(ValueError):
            beats("a" * 90)
        with self.assertRaises(ValueError):
            self.command(
                "new", "--topic", "Тема", "--planner", "local", "--profile", "editorial"
            )

    def test_pasted_header_and_gift(self):
        from tools.editorial import verify
        from jsonschema.exceptions import ValidationError
        source = ("Сценарий «Как Sephora печатает деньги из воздуха» Продолжительность — около 35 секунд. "
                  "Замечали, как это работает? При покупке от $50 вы получите набор миниатюр в подарок.")
        pid = self.new(source)
        state = self.command("run", pid, "--to", "edit")
        plan = read(Path(state["artifacts"]["plan.json"]))
        self.assertEqual(len(plan["scenes"]), 2)
        first, offer = plan["scenes"]
        self.assertTrue(first["title"].startswith("Замечали"))
        self.assertNotIn("35 секунд", json.dumps(plan, ensure_ascii=False))
        self.assertEqual((offer["title"], offer["detail"], offer["numbers"], offer["threshold"]),
                         ("Подарок", "Набор миниатюр", ["$50"], True))
        with self.assertRaisesRegex(ValidationError, "шапку"):
            verify({"scenes": [{"id": first["id"], "title": "Сценарий «Свет»", "detail": ""}]},
                   [first], "board", 0)

    def test_foundry_contract_and_correction(self):
        called = []

        def respond(role, instructions, inputs, spec, usage):
            called.append(role)
            usage("model_calls", 1)
            if role == "concept":
                return validate(
                    spec,
                    {
                        "approach": "Цена",
                        "beats": [{"phrase": "Билет", "visual": "Цена"}],
                    },
                )
            if role == "board":
                if called.count("board") == 1:
                    raise json.JSONDecodeError("broken", "x", 0)
                amount = "$7" if called.count("board") == 2 else "$6"
                return {"scenes": [{"id": "s01", "title": "Билет", "detail": amount}]}
            self.assertEqual(role, "edit")
            self.assertEqual(inputs["scenes"][0]["numbers"], ["$6"])
            return {
                "scenes": [
                    {
                        "id": "s01",
                        "layout": "stat",
                        "labels": ["Цена"],
                        "icon": "wallet",
                        "photo": 0,
                    }
                ]
            }

        with patch("pipeline.azure_foundry.generate", side_effect=respond):
            pid = self.new("Билет $6", "--planner", "foundry")
            state = self.command("run", pid, "--to", "edit")
            self.assertEqual(called, ["concept", "board", "board", "board", "edit"])
            self.assertEqual(
                read(Path(state["artifacts"]["plan.json"]))["scenes"][0]["detail"], "$6"
            )
            self.command("scene", pid, "s01", "Покажи цену")
            self.assertEqual(len(called), 6)

    def test_direction(self):
        def design(project, take):
            return direct(
                {
                    "scenes": [
                        {"layout": kind}
                        for kind in [
                            "hero",
                            "question",
                            "question",
                            "stat",
                            "stat",
                            "stat",
                            "steps",
                        ]
                    ]
                },
                project,
                take,
            )

        self.assertEqual(design("a", 1), design("a", 1))
        self.assertEqual(
            len({design("a", n)["scenes"][0]["composition"] for n in range(3)}), 3
        )
        sequences = set()
        for i in range(32):
            scenes = design(str(i), 0)["scenes"]
            self.assertNotEqual(scenes[1]["circle"], scenes[2]["circle"])
            for a, b in zip(scenes, scenes[1:]):
                self.assertNotEqual(a["transition"], b["transition"])
                self.assertNotEqual(a["entrance"], b["entrance"])
            sequences.add(
                tuple(
                    (s["composition"], s["entrance"], s["transition"]) for s in scenes
                )
            )
        self.assertEqual(len(sequences), 32)

    def test_new_project_rotation(self):
        themes = [
            self.command("status", self.new("Что происходит?"))["brief"]["theme"]
            for _ in range(6)
        ]
        self.assertEqual(themes, [0, 1, 2, 0, 1, 2])

    def test_circle_regression(self):
        spec = {"x": 540, "y": 1190, "radius": 302, "stroke": 28}
        frame = Image.new("RGB", (1080, 1920), "#b6ef43")
        draw = ImageDraw.Draw(frame)
        draw.ellipse((238, 888, 841, 1491), fill="white", outline="black", width=28)
        check_circle(frame, spec)
        damaged = frame.copy()
        ImageDraw.Draw(damaged).rectangle((530, 880, 550, 930), fill="white")
        with self.assertRaisesRegex(ValueError, "Разрыв"):
            check_circle(damaged, spec)
        draw.line((740, 1390, 940, 1550), fill="black", width=45)
        with self.assertRaisesRegex(ValueError, "Лишняя"):
            check_circle(frame, spec)

    def test_local_variant_uses_frozen_edit_and_rolls_back(self):
        def render(plan, wav, dest, cancelled):
            (dest / "video.mp4").write_bytes(b"demo")

        pid = self.new("Сколько стоит кофе?\nЦена 500 ₽.", "--soundtrack", "silent")
        with patch("tools.editorial.render", side_effect=render):
            before = self.command("run", pid)
            with patch(
                "jobs.Job.run",
                side_effect=AssertionError("Unexpected pipeline restart"),
            ):
                after = self.command("variant", pid)
                plan = read(Path(after["artifacts"]["plan.json"]))
                old = read(Path(before["artifacts"]["plan.json"]))
                self.assertNotEqual(plan["direction"]["name"], old["direction"]["name"])
                self.assertEqual(before["done"]["edit"], after["done"]["edit"])
                self.assertEqual(plan["durationFrames"], old["durationFrames"])
                self.assertEqual(
                    [s["title"] for s in plan["scenes"]],
                    [s["title"] for s in old["scenes"]],
                )
                restored = self.command("variant", pid, "--restore", "0")
                self.assertEqual(before["artifacts"], restored["artifacts"])
                with self.assertRaises(ValueError):
                    self.command("variant", pid, "--restore", "77")
        with patch("tools.editorial.render", side_effect=ValueError("bad frame")):
            with self.assertRaisesRegex(ValueError, "bad frame"):
                self.command("variant", pid)
        restored = self.command("status", pid)
        self.assertEqual(before["artifacts"], restored["artifacts"])
        self.assertEqual(restored["status"], "complete")
        self.assertEqual(restored["brief"]["take"], 0)

    def test_images(self):
        image = self.folder / "in.png"
        image.write_bytes(b"no")
        with self.assertRaises(ValueError):
            self.new("Фото", "--photo", str(image))
        Image.new("RGB", (32, 32), "orange").save(image)
        pid = self.new("Фото", "--photo", str(image), "--photo", str(image))
        state = self.command("run", pid, "--to", "edit")
        self.assertEqual(
            read(Path(state["artifacts"]["plan.json"]))["scenes"][0]["collage"], [2, 1]
        )

    def test_distinct_prompts(self):
        prompts = web_app.PROMPT_FILES
        self.assertEqual(prompts["concept"].name, "02-director.md")
        self.assertEqual(prompts["motion_concept"].name, "09-motion-director.md")
        self.assertEqual(len(prompts), len(set(prompts.values())))

    def test_web(self):
        for role in ("motion_board", "motion_concept", "motion_edit"):
            self.assertIn("Namo Editorial", web_app.prompt_data(role)["effective"])
        text = "Расходы: Кофе 200 ₽; Печенье 50 ₽."
        with self.assertRaisesRegex(ValueError, "голосом"):
            web_app.create_project(dict(mode="script", language="ru-RU", fps=24,
                                        planner="local", content=text, soundtrack="silent"))
        pid = self.new(text, "--review", "script")
        self.assertEqual(self.command("run", pid)["status"], "awaiting_approval")
        self.command("approve", pid, "script")
        state = self.command("run", pid, "--to", "edit")
        scene = read(Path(state["artifacts"]["plan.json"]))["scenes"][0]
        self.assertEqual(scene["layout"], "receipt")
        self.assertEqual(scene["labels"], ["Кофе", "Печенье"])

    @unittest.skipUnless(os.environ.get("VS_RENDER_TEST") == "1", "requires Chromium")
    def test_export_silent(self):
        with patch.dict(
            ENV, {"VS_BROWSER_PATH": os.environ.get("VS_TEST_BROWSER", "")}
        ):
            pid = self.new(
                "Как меняется свет?\nПуть света: Луч → Призма → Спектр",
                "--soundtrack",
                "silent",
                "--fps",
                "12",
            )
            state = self.command("run", pid)
            probe = read(Path(state["artifacts"]["ffprobe.json"]))
            self.assertEqual([s["codec_type"] for s in probe["streams"]], ["video"])
            self.assertEqual(state["status"], "complete")
            report = read(Path(state["artifacts"]["frames.json"]))
            self.assertEqual([r.get("circle") for r in report[:3]], ["ok"] * 3)
            self.assertEqual(len(report), 6)
            self.assertIn("motion.jpg", state["artifacts"])
            with zipfile.ZipFile(self.command("export", pid)["zip"]) as archive:
                self.assertIsNone(archive.testzip())
                self.assertIn("artifacts/grid.jpg", archive.namelist())
                self.assertIn("renderer/src/editorial.tsx", archive.namelist())
                self.assertNotIn("artifacts/video.mp4", archive.namelist())
