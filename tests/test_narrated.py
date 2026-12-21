import base64
import os
import tempfile
import unittest
import wave
from pathlib import Path
from unittest.mock import patch

import numpy as np
from jsonschema import ValidationError
from PIL import Image, ImageDraw

import orchestrator as cli
import web_app
from studio import ENV, read
from tools.narrated import fit_layouts, number_list, spoken_beats, subscription_outro, validate_titles
from tools.render import check_title_zone
from tools.soundtrack import mix_score

TEXT = "Нужен подарок? До подарка осталось $12."


class ShortPriceCuts(unittest.TestCase):
    def test_spoken_prices_keep_separate_photos(self):
        text = "Оранжевая стоит триста рублей. Салатовая стоит сто рублей. Всего четыреста рублей."
        words = [dict(text=w, start=i * .35) for i, w in enumerate(text.split())]
        rows = spoken_beats(text, dict(words=words, seconds=5), 24)
        self.assertEqual([r["source"] for r in rows], [s + "." for s in text[:-1].split(". ")])


HEADER = "Сценарий «Как Sephora печатает деньги из воздуха» Продолжительность — около 35 секунд."
WORDS = [dict(text=w, start=t, end=t+.3) for w, t in
         zip(("Нужен", "подарок", "До", "подарка", "осталось", "12"), (.2, .9, 2.25, 2.6, 3., 3.5))]


def generate(role, instructions, inputs, schema, usage):
    usage("model_calls", 1)
    if role == "edit":
        return {"scenes": [dict(id=row["id"], icon="gift", photo=0, labels=[],
                                layout="stat" if row["numbers"] else "question")
                           for row in inputs["scenes"]]}
    return {"script": {"text": HEADER + "\n" + TEXT},
            "sound": {"segments": [{"text": TEXT, "pause": "none"}]},
            "concept": {"approach": "Начать с вопроса", "beats": [{"phrase": "Подарок", "visual": "Коробка"}]},
            "board": {"scenes": [dict(id="s01", title="Нужен подарок?", detail=""),
                                 dict(id="s02", title="До подарка $12", detail="Осталось $12")]}}[role]


def synthesize(ssml, path, language, usage):
    usage("speech_characters", len(ssml))
    with wave.open(str(path), "wb") as stream:
        stream.setparams((1, 2, 48000, 0, "NONE", ""))
        stream.writeframes((3000*np.sin(np.arange(48000*4)*2*np.pi*240/48000)).astype("<i2").tobytes())
    return WORDS


class NarratedTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        for p in (patch.object(cli, "PROJECTS", self.root),
                  patch("pipeline.azure_foundry.generate", side_effect=generate),
                  patch("pipeline.azure_speech.synthesize", side_effect=synthesize)):
            p.start()
            self.addCleanup(p.stop)

    def test_page_snapshot_and_voice(self):
        from tools.templates import update_page, pages
        page = update_page(self.root, dict(name="Кофе и бизнес", template="tech",
                           voice="ru-RU-SvetlanaNeural", gap=25, cta="Больше о кофе"))
        pid = web_app.create_project(dict(mode="script", content=TEXT, language="ru-RU",
                                        fps=24, page=page["id"], template="premium"))["id"]
        update_page(self.root, {"id":page["id"], "delete":True})
        self.assertFalse(pages(self.root))
        state = web_app.cli("run", pid, "--to", "sound")
        self.assertEqual(state["brief"]["design"]["template"], "premium")
        self.assertIn("ru-RU-SvetlanaNeural", Path(state["artifacts"]["voiceover.ssml"]).read_text("utf8"))
        with self.assertRaises(ValueError):
            web_app.cli("new", "--topic", "Кофе", "--page", page["id"])
        with self.assertRaises(ValueError):
            web_app.cli("new", "--topic", "Кофе", "--template", "неизвестный")

    def test_gallery_and_page_validation(self):
        from tools.templates import update_page, CATALOG, snapshot
        self.assertEqual(len(CATALOG), 6)
        self.assertEqual(snapshot(self.root, None, None), {"template":"namo"})
        for key in CATALOG:
            for slide in range(3):
                with Image.open(web_app.WEB / "templates" / f"{key}-{slide}.jpg") as image:
                    self.assertEqual(image.size, (540, 960))
        for extra in ({"name":" "},{"logo":"wrong"},{"gap":70},{"voice":"bad"}):
            with self.assertRaises(ValueError):
                update_page(self.root, dict({"name":"Профиль","template":"minimal"}, **extra))

    @unittest.skipUnless(os.environ.get("VS_RENDER_TEST") == "1", "requires Chromium")
    def test_branded_render(self):
        import base64
        from tools.templates import update_page
        logo = base64.b64encode((web_app.ROOT / "renderer/src/coffee.png").read_bytes()).decode("ascii")
        page = update_page(self.root, dict(name="Моя страница", logo=logo, template="premium",
                           gap=25, cta="Подпишитесь на канал"))
        with patch.dict(ENV, {"VS_BROWSER_PATH": os.environ.get("VS_TEST_BROWSER", "")}):
            pid = web_app.cli("new", "--topic", "Подарок", "--fps", "12", "--page", page["id"])["id"]
            result = web_app.cli("run", pid)
            files = result["artifacts"]
            plan = read(Path(files["plan.json"]))
            self.assertEqual(plan["design"]["template"], "premium")
            self.assertEqual(plan["scenes"][-1]["title"], "Подпишитесь на канал")
            self.assertEqual(read(Path(files["mix.json"]))["musicBelowVoiceDb"], 25)
            report = read(Path(files["frames.json"]))
            self.assertEqual(sum("heading" in row for row in report), 3)
            self.assertEqual(report[1]["circle"], "ok")

    def test_missing_photo_uses_icon_and_keeps_valid_photos(self):
        for count in (0, 1, 2):
            scenes = [dict(id=f"s{i}", layout="hero", photo=i, icon="burger", labels=[]) for i in (1, 2)]
            fit_layouts({"scenes": scenes}, {"s1": [], "s2": []}, count)
            self.assertEqual([s["photo"] for s in scenes], [i if i <= count else 0 for i in (1, 2)])
            self.assertTrue(all(s["icon"] == "burger" for s in scenes))

    def test_list_counts_only_complete_sequences(self):
        rows = [dict(source=text, detail="Текст", numbers=[]) for text in
                ("Первое: А", "Пояснение", "Второе: Б", "Третье: В")]
        number_list(rows[:2]+rows[3:])
        self.assertEqual(rows[0]["detail"], "Текст")
        number_list(rows)
        self.assertEqual([row["detail"] for row in rows], ["1 из 3", "Текст", "2 из 3", "3 из 3"])

    def test_required_voice(self):
        for flag, value in (("--planner", "local"), ("--soundtrack", "silent")):
            with self.assertRaisesRegex(ValueError, "голос"):
                web_app.cli("new", "--topic", "Кофе", flag, value)
        args = cli.parser().parse_args(["new", "--topic", "Кофе", "--profile", "editorial"])
        pid = cli.create(args)["id"]
        self.assertEqual(web_app.cli("status", pid)["status"], "ready")
        with self.assertRaisesRegex(ValueError, "Архив"):
            web_app.cli("run", pid)

    def test_web_review_and_measured_timing(self):
        pid = web_app.create_project(dict(mode="script", content=HEADER+"\n"+TEXT,
                                          language="ru-RU", fps=24, review=True))["id"]
        pending = web_app.cli("run", pid)
        self.assertEqual(pending["status"], "awaiting_approval")
        self.assertEqual(pending["brief"]["profile"], "studio")
        self.assertEqual(read(Path(pending["artifacts"]["script.json"]))["text"], TEXT)
        web_app.cli("approve", pid, "script")
        state = web_app.cli("run", pid, "--to", "edit")
        self.assertEqual(state["usage"]["model_calls"], 4)
        plan = read(Path(state["artifacts"]["plan.json"]))
        self.assertEqual(plan["durationFrames"], 96)
        self.assertTrue(plan["narrated"])
        first, second = plan["scenes"]
        self.assertEqual(first["endFrame"], second["startFrame"])
        self.assertEqual(second["startFrame"], 54)
        self.assertEqual(second["numbers"], ["$12"])
        self.assertEqual(second["detail"], "Осталось")
        self.assertEqual(second["title"], "До подарка")
        changed = web_app.cli("scene", pid, "s02", "По центру")
        self.assertEqual(changed["usage"]["model_calls"], 5)
        self.assertEqual(changed["done"]["voice"], state["done"]["voice"])

    def test_recording_is_kept_and_scored(self):
        original = self.root / "source.wav"
        synthesize("", original, "ru-RU", lambda *args: None)
        recording = base64.b64encode(original.read_bytes()).decode()
        pid = web_app.create_project(dict(mode="audio", content=recording,
                                         language="ru-RU", fps=24))["id"]
        words = [dict(text="Подарок", start=.85, end=1.4), dict(text="рядом", start=1.5, end=2)]
        def recognize(path, language, usage):
            usage("recognition_seconds", 4)
            return words
        def model(role, instructions, inputs, schema, usage):
            if role == "board":
                return {"scenes": [dict(id="s01", title="Подарок рядом", detail="")]}
            self.assertIn(role, ("concept", "edit"))
            return generate(role, instructions, inputs, schema, usage)
        def render(plan, wav, dest, cancelled):
            self.assertEqual(wav.name, "score.wav")
            with wave.open(str(wav), "rb") as stream:
                mixed = np.frombuffer(stream.readframes(stream.getnframes()), dtype="<i2").reshape(-1, 2)
            self.assertGreater(np.max(np.abs(mixed[:,0]-mixed[:,1])), 0)
            (dest / "video.mp4").write_bytes(b"stub")
        with patch("pipeline.azure_speech.recognize", side_effect=recognize), \
                patch("pipeline.azure_speech.synthesize", side_effect=AssertionError("Unexpected TTS")), \
                patch("pipeline.azure_foundry.generate", side_effect=model), \
                patch("tools.narrated.render", side_effect=render):
            state = web_app.cli("run", pid)
        self.assertNotIn("sound", state["done"])
        self.assertEqual(state["usage"]["recognition_seconds"], 4)
        self.assertEqual(Path(state["artifacts"]["voiceover.wav"]).read_bytes(), original.read_bytes())
        self.assertIn("music.wav", state["artifacts"])

    def test_checks(self):
        with self.assertRaises(ValidationError):
            validate_titles({"scenes": [dict(id="s01", title="Сценарий", detail="")]},
                            [dict(id="s01", source=TEXT)])
        with self.assertRaises(ValueError):
            spoken_beats(TEXT, {"words": [dict(text="Чай", start=0)], "seconds": 3}, 24)
        image = Image.new("RGB", (1080, 1920), "white")
        ImageDraw.Draw(image).rectangle((200, 351, 879, 481), fill="black")
        self.assertEqual(check_title_zone(image)["centerOffset"], 0)
        ImageDraw.Draw(image).rectangle((90, 350, 145, 382), fill="black")
        with self.assertRaisesRegex(ValueError, "центрирование"):
            check_title_zone(image)

    def test_white_type_on_pink(self):
        frame = Image.new("RGB", (1080, 1920), "#ff368b")
        draw = ImageDraw.Draw(frame)
        draw.rectangle((200, 351, 879, 481), fill="white")
        self.assertEqual(check_title_zone(frame, white=True)["centerOffset"], 0)
        draw.rectangle((225, 372, 301, 422), fill="black")
        with self.assertRaisesRegex(ValueError, "белый"):
            check_title_zone(frame, white=True)

    def test_outro_keeps_unrelated_text_and_runs_once(self):
        for source in ("Подпишитесь, чтобы узнать больше.", "Подписывайтесь!",
                       "Не забудь подписаться.", "И подпишись на канал.",
                       "Захотите узнать больше таких секретов — подпишитесь на наш канал."):
            plan = dict(scenes=[dict(source=source, id="s12", layout="focus", detail="Лишний текст")])
            subscription_outro(plan, [])
            shot = plan["scenes"][0]
            self.assertEqual(shot["layout"], "cta")
            self.assertEqual(shot["title"], "Подпишитесь")
            self.assertEqual(shot["detail"], "")
            self.assertEqual(shot["icon"], "check")
            self.assertTrue(shot["subscribe"])
        for source in ("Подписка стоит $10.", "Не подписывайтесь на рекламу.",
                       "Подпишите договор.", "Подпишитесь за $10.", "Как влияют бренды?"):
            plan = dict(fps=24, durationFrames=96, scenes=[dict(source=source, layout="focus")])
            subscription_outro(plan, [])
            self.assertEqual(plan["scenes"][0]["layout"], "focus")
            subscription_outro(plan, [])
            self.assertEqual(len(plan["scenes"]), 2)
            self.assertTrue(plan["scenes"][-1]["subscribe"])
            self.assertEqual(plan["durationFrames"], 168)

    def test_merged_subscription_uses_spoken_cue(self):
        row = dict(id="s01", layout="stat", source="Итог $45. Подпишитесь!",
                   startFrame=0, endFrame=96, numbers=["$45"], detail="")
        plan = dict(scenes=[row], durationFrames=96, fps=24)
        subscription_outro(plan, [dict(text="Подпишитесь", start=2.5)])
        first, outro = plan["scenes"]
        self.assertEqual(first["numbers"], ["$45"])
        self.assertEqual(first["source"], "Итог $45.")
        self.assertEqual((first["endFrame"], outro["startFrame"], outro["endFrame"]), (60, 60, 132))

    @unittest.skipUnless(os.environ.get("VS_RENDER_TEST") == "1", "requires Chromium")
    def test_coffee_outro_render(self):
        phrase = "Подпишитесь, чтобы узнать больше."
        def model(role, instructions, inputs, schema, usage):
            if role == "board":
                return {"scenes": [dict(id="s01", title="Подробнее", detail=phrase)]}
            if role == "sound":
                return {"segments": [dict(text=phrase, pause="none")]}
            return generate(role, instructions, inputs, schema, usage)
        def voice(*args):
            synthesize(*args)
            return [dict(text=w, start=.3+i*.8, end=.75+i*.8) for i, w in enumerate(phrase.split())]
        with patch.dict(ENV, {"VS_BROWSER_PATH": os.environ.get("VS_TEST_BROWSER", "")}), \
                patch("pipeline.azure_foundry.generate", side_effect=model), \
                patch("pipeline.azure_speech.synthesize", side_effect=voice):
            pid = web_app.create_project(dict(mode="script", content=phrase, fps=12, language="ru-RU"))["id"]
            files = web_app.cli("run", pid)["artifacts"]
        shot = read(Path(files["plan.json"]))["scenes"][0]
        self.assertTrue(shot["subscribe"])
        # A clear area of the button changes from black to white after the cursor click.
        with Image.open(files["motion.jpg"]) as strip:
            gray = strip.convert("L")
            self.assertLess(gray.getpixel((34, 211)), 50)
            self.assertGreater(gray.getpixel((328+34, 211)), 210)

    def test_no_silent_output(self):
        path = self.root / "silent.wav"
        with wave.open(str(path), "wb") as f:
            f.setparams((1, 2, 48000, 0, "NONE", ""))
            f.writeframes(bytes(96000))
        with self.assertRaisesRegex(ValueError, "тишину"):
            mix_score(dict(durationFrames=24, fps=24), path, self.root, lambda: None)
        self.assertTrue(web_app.music_sample().startswith(b"RIFF"))

    @unittest.skipUnless(os.environ.get("VS_RENDER_TEST") == "1", "requires Chromium")
    def test_narrated_render(self):
        with patch.dict(ENV, {"VS_BROWSER_PATH": os.environ.get("VS_TEST_BROWSER", "")}):
            pid = web_app.cli("new", "--topic", "Подарок", "--fps", "12")["id"]
            before = web_app.cli("run", pid, "--to", "edit")
            web_app.cli("title", pid, "s01", "Нужен *подарок*?")
            result = web_app.cli("run", pid)
            self.assertEqual(result["status"], "complete")
            self.assertEqual(before["usage"], result["usage"])
            files = result["artifacts"]
            mix = read(Path(files["mix.json"]))
            self.assertEqual(mix["seconds"], 7)
            self.assertLess(mix["peak"], .99)
            self.assertEqual(mix["musicBelowVoiceDb"], 20)
            report = read(Path(files["frames.json"]))
            self.assertEqual(len(report), 9)
            self.assertEqual(report[1]["pinkText"], "white")
            self.assertEqual(sum("heading" in row for row in report), 3)
            probe = read(Path(files["ffprobe.json"]))
            self.assertEqual({s["codec_type"] for s in probe["streams"]}, {"video", "audio"})
            self.assertEqual(web_app.cli("run", pid)["done"], result["done"])
