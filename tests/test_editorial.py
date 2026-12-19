import json
import os
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

from PIL import Image

import orchestrator as cli
import web_app
from studio import ENV, read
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
        return cli.execute(cli.parser().parse_args(args))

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
        for name, layout in (("combo", "receipt"), ("coffee", "stat"),
                             ("energy", "steps"), ("battery", "bars")):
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
        new = web_app.create_project(
            {
                "mode": "script",
                "language": "ru-RU",
                "fps": 24,
                "profile": "editorial",
                "planner": "local",
                "content": "Расходы: Кофе 200 ₽; Печенье 50 ₽.",
                "soundtrack": "silent",
                "review": True,
            }
        )
        pid = new["id"]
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
                "Путь света: Луч → Призма → Спектр",
                "--soundtrack",
                "silent",
                "--fps",
                "12",
            )
            state = self.command("run", pid)
            probe = read(Path(state["artifacts"]["ffprobe.json"]))
            self.assertEqual([s["codec_type"] for s in probe["streams"]], ["video"])
            self.assertEqual(state["status"], "complete")
            with zipfile.ZipFile(self.command("export", pid)["zip"]) as archive:
                self.assertIsNone(archive.testzip())
                self.assertIn("artifacts/grid.jpg", archive.namelist())
                self.assertIn("renderer/src/editorial.tsx", archive.namelist())
                self.assertNotIn("artifacts/video.mp4", archive.namelist())
