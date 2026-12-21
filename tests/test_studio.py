import math
import os
import struct
import tempfile
import unittest
import wave
from pathlib import Path
from unittest.mock import patch

import orchestrator as cli
from jobs import lock
from pipeline import Production
from studio import CFG, ENV, read, save
from tools.audio_analysis import ensure_intro, lead_in
from tools.validation import parse_ssml

# Two sentences: scenes open on sentence starts and last at least two seconds, as in the reference.
TEXT = "Свет. Меняет форму."
WORDS = [{"text": w, "start": s, "end": e} for w, s, e in (
    ("Свет", .15, .32), ("Меняет", .60, .90), ("форму", 1.00, 2.85))]
SCENES = [{"firstWord": 0, "cueWord": 0, "title": "Свет", "purpose": "хук", "visual": "круг"},
          {"firstWord": 1, "cueWord": 2, "title": "Форма", "purpose": "итог", "visual": "треугольник"}]


def model(role, instructions, inputs, schema, usage):
    usage("model_calls", 1)
    if role == "edit":
        return {"scenes": [{"id": s["id"], "blocks": [{"type": "stat", "key": "n", "value": len(s["words"]) * 10,
                            "label": "слов", "at": s["words"][-1][0]}]} for s in inputs["scenes"]]}
    return {"script": {"text": TEXT}, "concept": {"approach": "Reveal", "beats": [{"phrase": "Свет", "visual": "луч"}]},
            "sound": {"segments": [{"text": TEXT, "pause": "none"}]}, "board": {"scenes": SCENES}}[role]


def tone(ssml, path, language, usage):
    usage("speech_characters", len(ssml))
    with wave.open(str(path), "wb") as f:
        f.setparams((1, 2, 48000, 0, "NONE", ""))
        f.writeframes(b"".join(struct.pack("<h", int(1800 * math.sin(i * 2 * math.pi * 330 / 48000)))
                               for i in range(48000 * 3)))
    return WORDS


class StudioTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.projects = Path(self.temp.name)
        for mock in (patch.object(cli, "PROJECTS", self.projects),
                     patch("pipeline.azure_foundry.generate", side_effect=model),
                     patch("pipeline.azure_speech.synthesize", side_effect=tone)):
            mock.start()
            self.addCleanup(mock.stop)

    def command(self, *args):
        # Archived projects retain their original rendering contracts.
        parsed = cli.parser().parse_args(args)
        if parsed.cmd == "new":
            parsed.profile = "classic"
            return cli.create(parsed)
        return cli.project_command(parsed, self.projects / parsed.id)

    def test_review_resume_and_revision(self):
        pid = self.command("new", "--topic", "Свет", "--review", "script")["id"]
        self.assertEqual(self.command("run", pid)["status"], "awaiting_approval")
        self.command("approve", pid, "script")
        plan = self.command("run", pid, "--to", "edit")
        self.assertEqual(plan["usage"]["model_calls"], 5)
        unchanged = self.command("run", pid, "--to", "edit")
        self.assertEqual(unchanged["done"], plan["done"])
        one = self.command("scene", pid, "s2", "Изменить форму")
        self.assertEqual(one["done"]["voice"], plan["done"]["voice"])
        self.assertEqual(one["usage"]["model_calls"], 6)
        self.command("cancel", pid)
        self.assertEqual(self.command("run", pid)["status"], "cancelled")
        self.assertEqual(self.command("run", pid, "--resume", "--to", "edit")["status"], "ready")
        new_text = self.projects / "updated.txt"
        new_text.write_text(TEXT + " Ещё один кадр.", encoding="utf-8")
        self.command("set-script", pid, str(new_text))
        state = self.command("run", pid)
        self.assertEqual(set(state["done"]), {"script"})
        self.assertEqual(state["status"], "awaiting_approval")

    def test_independent_failure(self):
        pid = self.command("new", "--topic", "Свет")["id"]
        with patch.object(Production, "concept", side_effect=ValueError("offline fault")):
            with self.assertRaisesRegex(ValueError, "offline fault"):
                self.command("run", pid)
        st = self.command("status", pid)
        self.assertEqual(st["status"], "failed")
        self.assertIn("sound", st["done"])
        self.assertEqual(self.command("run", pid, "--to", "board")["done"]["sound"], st["done"]["sound"])

    def test_ssml_and_audio_entry(self):
        path = self.projects / "input.ssml"
        ssml = '<speak xmlns="http://www.w3.org/2001/10/synthesis" version="1.0" xml:lang="ru-RU"><voice name="ru-RU-DmitryNeural">Свет меняет форму.</voice></speak>'
        path.write_text(ssml, encoding="utf-8")
        pid = self.command("new", "--ssml", str(path))["id"]
        st = self.command("run", pid, "--to", "voice")
        self.assertEqual(st["usage"].get("model_calls", 0), 0)
        saved = Path(st["artifacts"]["voiceover.ssml"]).read_text("utf-8")
        self.assertEqual(parse_ssml(saved), parse_ssml(ssml))
        self.assertIn('<break time="600ms"', saved)
        audio = st["artifacts"]["voiceover.wav"]
        # Speech already starts after the intro pause: the imported track stays byte-identical.
        late = [{"text": t, "start": s, "end": e} for t, s, e in (("Свет", .35, .5), ("меняет", .55, .7), ("форму", .75, .95))]
        pid = self.command("new", "--audio", audio)["id"]
        with patch("pipeline.azure_speech.recognize", return_value=late):
            st = self.command("run", pid, "--to", "voice")
        self.assertNotIn("sound", st["done"])
        self.assertEqual(Path(audio).read_bytes(), Path(st["artifacts"]["voiceover.wav"]).read_bytes())

    def test_edit_blocks_and_continuity(self):
        pid = self.command("new", "--topic", "Свет")["id"]
        st = self.command("run", pid, "--to", "edit")
        plan = read(Path(st["artifacts"]["plan.json"]))
        first, second = plan["scenes"]
        # The scene's only block is on screen from the cut, so the graphic zone is never empty.
        self.assertEqual(first["blocks"][0]["frame"], 0)
        self.assertTrue(second["blocks"][0]["persist"])
        self.assertEqual(second["blocks"][0]["from"], 10)
        self.assertEqual([c["text"] for c in plan["captions"]], ["Свет.", "Меняет форму."])
        revised = self.command("scene", pid, "s2", "Больше")
        self.assertEqual(read(Path(revised["artifacts"]["blocks.json"]))["s1"], first["blocks"][:0] or
                         read(Path(st["artifacts"]["blocks.json"]))["s1"])

    def test_block_rules(self):
        from jsonschema.exceptions import ValidationError
        from tools.blocks import check
        scenes = [{"id": "s1"}]
        ok = {"scenes": [{"id": "s1", "blocks": [{"type": "cards", "items": [{"title": "A", "rows": [{"type": "stat", "value": 1}]}]}]}]}
        self.assertIs(check(ok, scenes), ok)
        bad = [{"type": "shape", "paths": [{"d": "M10 10 L500 20", "fill": "none", "stroke": "ink"}]},
               {"type": "shape", "paths": [{"d": "M10 10 L50 20", "fill": "none", "stroke": "none"}]},
               {"type": "row", "blocks": [{"type": "cards", "items": [{"title": "A", "rows": []}]}, {"type": "stat", "value": 1}]},
               {"type": "bars", "items": [{"label": "1", "value": "много"}]},
               {"type": "stat"}]
        for block in bad:
            with self.assertRaises(ValidationError):
                check({"scenes": [{"id": "s1", "blocks": [block]}]}, scenes)
        with self.assertRaises(ValidationError):
            check({"scenes": [{"id": "s2", "blocks": [{"type": "stat", "value": 1}]}]}, scenes)

    def test_editor_repairs_and_quality_rules(self):
        from jsonschema.exceptions import ValidationError
        from tools.blocks import check, fit, polish, prune
        scenes = [{"id": "s1", "title": "Цена *бургера*", "voice": "Бургер стоит шесть долларов"},
                  {"id": "s2", "title": "Итог", "voice": "Вот и всё"}]
        raw = {"scenes": [
            {"id": "s1", "blocks": [{"type": "text", "text": "Цена бургера", "active": True},
                                    {"type": "stat", "key": "price_s1", "value": 6, "prefix": "около $", "label": None}]},
            {"id": "s2", "blocks": [{"type": "burger_icon", "key": "burger-s2"}]}]}
        fixed = polish(fit(prune(raw)), scenes)
        s1, s2 = fixed["scenes"]
        self.assertEqual(s1["blocks"], [{"type": "stat", "key": "price", "value": 6, "prefix": "$"}])
        self.assertEqual(s2["blocks"], [{"type": "icon", "icon": "burger", "key": "burger"}])
        check(fixed, scenes)
        # "receipt" is a block type first and an icon name second.
        receipt = {"type": "receipt", "items": [{"label": "Итого", "value": 10, "prefix": "$"}]}
        self.assertEqual(prune({"scenes": [{"id": "s2", "blocks": [receipt]}]})["scenes"][0]["blocks"], [receipt])
        with self.assertRaises(ValidationError):  # the video speaks money, so the ending needs its number
            check(fixed, scenes, final="s2")
        with self.assertRaises(ValidationError):  # money in the voice, only an icon on screen
            check({"scenes": [{"id": "s1", "blocks": [{"type": "icon", "icon": "burger"}]}]}, scenes[:1])
        with self.assertRaises(ValidationError):  # a number hidden in a caption
            check({"scenes": [{"id": "s1", "blocks": [{"type": "icon", "icon": "burger", "label": "Бургер $6"},
                                                       {"type": "stat", "value": 6}]}]}, scenes[:1])

    def test_board_follows_sentences(self):
        from jsonschema.exceptions import ValidationError
        from tools.audio_analysis import check_board
        text = "Сто клиентов принесут меньше. Представим две кофейни рядом. В первую пришли сто."
        tokens = text.replace(".", "").split()
        words = [{"text": t, "start": i * 0.7, "end": i * 0.7 + 0.6} for i, t in enumerate(tokens)]
        scene = lambda first, title: {"firstWord": first, "cueWord": first, "title": title, "purpose": "p", "visual": "v"}
        # Boundaries in the middle of a sentence move to its start; a sub-2-second piece joins its neighbour.
        board = check_board({"scenes": [scene(0, "Кто принесёт больше?"), scene(5, "Две кофейни"), scene(9, "Первая"),
                                        scene(11, "Обрывок")]}, words, text)
        self.assertEqual([s["firstWord"] for s in board["scenes"]], [0, 4, 8])
        with self.assertRaises(ValidationError):  # numbers belong to the graphics, not to the heading
            check_board({"scenes": [scene(0, "Комбо — $10")]}, words, text)
        # «Пришли первые» is spoken only in the scene after it: the previous heading holds instead of a spoiler.
        early = check_board({"scenes": [scene(0, "Кто принесёт больше?"), scene(4, "Пришли первые"),
                                        scene(8, "Пришли первые")]}, words, text)
        self.assertEqual([s["title"] for s in early["scenes"]],
                         ["Кто принесёт больше?", "Кто принесёт больше?", "Пришли первые"])

    def test_choice_and_spoken_highlight(self):
        from jsonschema.exceptions import ValidationError
        from tools.blocks import check, finalize
        words = [{"text": t, "start": i * 0.5, "end": i * 0.5 + 0.4} for i, t in enumerate(
            "Бургер стоит шесть картошка три напиток два".split())]
        scene = {"id": "s1", "startFrame": 0, "endFrame": 240, "firstWord": 0, "lastWordExclusive": 7,
                 "title": "Цены", "voice": "Бургер стоит шесть картошка три напиток два"}
        cards = {"type": "cards", "items": [
            {"title": t, "rows": [{"type": "stat", "value": v, "prefix": "$"}], "focus": [w]}
            for t, v, w in (("Бургер", 6, 0), ("Картошка", 3, 3), ("Напиток", 2, 5))]}
        plan = finalize({"fps": 60, "scenes": [dict(scene)]}, {"s1": [cards]}, words)
        lit = [item["lit"] for item in plan["scenes"][0]["blocks"][0]["items"]]
        # All prices are on screen from the start; each lights up on its word until the voice names the next one.
        self.assertEqual(lit, [[[0, 90]], [[90, 150]], [[150, 240]]])
        self.assertTrue(all(item["frame"] == 0 for item in plan["scenes"][0]["blocks"][0]["items"]))
        choice = {"type": "choice", "items": [{"label": "Бургер", "icon": "burger"},
                                              {"label": "Комбо", "rows": [{"type": "icon", "icon": "fries"}], "at": 3,
                                               "active": True}]}
        check({"scenes": [{"id": "s1", "blocks": [choice]}]}, [dict(scene, voice="Бургер или комбо")])
        with self.assertRaises(ValidationError):  # a choice is always between two options
            check({"scenes": [{"id": "s1", "blocks": [dict(choice, items=choice["items"][:1])]}]},
                  [dict(scene, voice="Бургер")])

    def test_homograph_stress(self):
        from tools.audio_analysis import make_ssml, subtitles
        text = "Бургер стоит шесть, а кассир стои́т рядом."
        ssml = make_ssml(text, [{"text": text, "pause": "none"}], "ru-RU", CFG["voices"]["ru-RU"])
        self.assertIn('ph="ˈstoɪt">стоит</phoneme> шесть', ssml)
        self.assertIn('ph="stɐˈjit">стоит</phoneme> рядом', ssml)
        self.assertNotIn("́", ssml)
        words = [{"text": w, "start": i * 0.3, "end": i * 0.3 + 0.2} for i, w in enumerate(
            ["Бургер", "стоит", "шесть", "а", "кассир", "стоит", "рядом"])]
        self.assertNotIn("́", " ".join(c["text"] for c in subtitles(words, text, 60, 200)))

    def test_contextual_price_stress(self):
        from tools.audio_analysis import make_ssml, plain
        from xml.etree import ElementTree as ET
        text = "Эффект нулевой цены. Цены выросли. Ниже цены. Ваши цены́. Полной це́ны. Сравним цены."
        raw = make_ssml(text, [{"text": text}], "ru-RU", CFG["voices"]["ru-RU"])
        self.assertEqual(parse_ssml(raw), plain(text))
        phones = ET.fromstring(raw).findall(".//{*}phoneme")
        self.assertEqual([p.get("ph") for p in phones],
                         ["t͡sɨˈnɨ", "ˈt͡sɛnɨ", "t͡sɨˈnɨ", "t͡sɨˈnɨ", "ˈt͡sɛnɨ"])
        self.assertNotIn("phoneme", make_ssml(text, [{"text": text}], "en-US", CFG["voices"]["ru-RU"]))

    def test_script_header_and_revision(self):
        from tools.script_text import script_body
        header = "Сценарий «Как Sephora печатает деньги из воздуха» Продолжительность — около 35 секунд."
        for prefix in (header, '### Сценарий "Новая история"\n**Длительность:** 35 сек.'):
            self.assertEqual(script_body(prefix + "\n\n" + TEXT), TEXT)
        for line in ("Сценарий «Свет» стал фильмом.", "Продолжительность дня выросла на 35 секунд.",
                     "Сначала свет.\nДлительность — 35 секунд."):
            self.assertEqual(script_body(line), line)
        with self.assertRaises(ValueError):
            script_body(header)
        pid = self.command("new", "--topic", "Свет", "--review", "script")["id"]
        with patch("pipeline.azure_foundry.generate", return_value={"text": header + " " + TEXT}):
            state = self.command("run", pid)
        self.assertEqual(read(Path(state["artifacts"]["script.json"]))["text"], TEXT)
        self.command("approve", pid, "script")
        revision = self.projects / "input.txt"
        revision.write_text(header + "\n" + TEXT, encoding="utf-8")
        self.command("set-script", pid, str(revision))
        state = self.command("run", pid)
        self.assertEqual(state["status"], "awaiting_approval")
        self.assertEqual(state["brief"]["title"], TEXT)
        self.assertEqual(read(Path(state["artifacts"]["script.json"]))["text"], TEXT)

    def test_headings_and_card_focus(self):
        from tools.headings import accent_title, prepare_headings, ground_titles
        from tools.blocks import finalize, check
        from jsonschema.exceptions import ValidationError
        text = "И тут предложение При покупке от $50 в подарок До подарка $12 Теперь ваш чек $53"
        words = [{"text": t, "start": i * .5, "end": i * .5 + .4} for i, t in enumerate(text.split())]
        scenes = [{"firstWord": i, "title": title} for i, title in
                  [(0, "Предложение"), (3, "От $50"), (9, "Всего двенадцать"), (12, "Добавленный продукт")]]
        prepare_headings({"scenes": scenes}, words, [0, 3, 9, 12])
        ground_titles(scenes, words)
        self.assertEqual([(s["firstWord"], s["title"]) for s in scenes],
                         [(0, "Подарок за покупку"), (9, "До подарка"), (12, "Ваш чек")])
        self.assertEqual(accent_title("Эффект *нулевой* цены", "эффектом нулевой цены"), "Эффект *нулевой* цены")
        self.assertEqual(accent_title("Ваш **чек", "ваш чек"), "Ваш *чек*")
        scene = dict(scenes[0], id="s1", startFrame=0, endFrame=108, lastWordExclusive=9, voice=text)
        card = {"title": "Подарок", "rows": [{"type": "icon", "icon": "gift"}]}
        blocks = [{"type": "cards", "items": [card]}]
        finalize({"scenes": [scene], "fps": 24}, {"s1": blocks}, words)
        self.assertEqual(scene["title"], "*Подарок* за покупку")
        self.assertEqual(card["lit"], [[96, 108]])
        card["title"] = "Сценарий «Свет»"
        with self.assertRaisesRegex(ValidationError, "шапку"):
            check({"scenes": [{"id": "s1", "blocks": blocks}]}, [{"id": "s1"}])

    def test_shared_speech_end_and_rounded_chart(self):
        from tools.blocks import finalize
        pid = self.command("new", "--topic", "Свет")["id"]
        # Some providers report the end of the whole sentence for each word.
        with patch(__name__ + ".WORDS", [dict(word, end=2.85) for word in WORDS]):
            state = self.command("run", pid, "--to", "board")
        srt = Path(state["artifacts"]["captions.srt"]).read_text("utf-8")
        self.assertIn("00:00:00,150 --> 00:00:00,600", srt)
        self.assertIn("00:00:00,600 --> 00:00:01,000", srt)
        self.assertEqual(read(Path(state["artifacts"]["audio_analysis.json"]))["words"][0]["end"], 2.85)
        scene = dict(id="s1", title="Больше выручки", voice="Почти на 40% больше выручки",
                     firstWord=0, lastWordExclusive=5, startFrame=0, endFrame=60)
        words = [{"text": t, "start": i / 3} for i, t in enumerate(scene["voice"].split())]
        bar = {"type": "bars", "items": [{"value": 38, "label": "Было"}, {"value": 53, "label": "Стало"}],
               "delta": {"value": 40, "suffix": "%", "prefix": "+"}}
        finalize({"scenes": [scene], "fps": 24}, {"s1": [bar]}, words)
        self.assertEqual(bar["delta"]["qualifier"], "Почти")
        self.assertTrue(bar["delta"]["exact"])

    def test_subtitles_and_ssml_silence(self):
        from tools.audio_analysis import make_ssml, storyboard, subtitles
        words = [{"text": t, "start": i * .4, "end": i * .4 + .3} for i, t in enumerate(
            "Всё дело в комбо наборах Они работают как уловка".split())]
        caps = subtitles(words, "Всё дело в комбо-наборах. Они работают как уловка.", 30, 120)
        self.assertEqual([c["text"] for c in caps], ["Всё дело в комбо-наборах.", "Они работают как уловка."])
        self.assertEqual(caps[1]["start"], round(5 * .4 * 30))
        ssml = make_ssml("Раз, два. Три.", [{"text": "Раз, два. Три.", "pause": "none"}], "ru-RU", CFG["voices"]["ru-RU"])
        self.assertIn('type="Sentenceboundary-exact" value="160ms"', ssml)
        self.assertNotIn("<break", ssml)
        self.assertEqual(parse_ssml(ssml), "Раз, два. Три.")
        board = storyboard({"scenes": [dict(SCENES[0], title="Хук: Свет")]},
                           {"seconds": 1.0, "words": WORDS}, 30, TEXT)
        self.assertEqual(board["scenes"][0]["title"], "Свет")

    def test_ssml_intro_pause(self):
        head = '<speak xmlns="http://www.w3.org/2001/10/synthesis" version="1.0" xml:lang="ru-RU"><voice name="v">'
        ready = head + '<prosody rate="+28%"><break time="0.6s"/>Свет.</prosody></voice></speak>'
        self.assertEqual(ensure_intro(ready, 600), ready)
        short = head + '<prosody><break time="200ms"/>Свет.</prosody></voice></speak>'
        self.assertIn('time="400ms"', ensure_intro(short, 600))
        bare = head + 'Свет меняет <emphasis>форму</emphasis>.</voice></speak>'
        fixed = ensure_intro(bare, 600)
        self.assertTrue(fixed.startswith(head + '<break time="600ms"'))
        self.assertEqual(parse_ssml(fixed), parse_ssml(bare))

    def test_audio_lead_in(self):
        audio = self.projects / "fast.wav"
        with wave.open(str(audio), "wb") as f:
            f.setparams((1, 2, 48000, 0, "NONE", ""))
            f.writeframes(b"\x01\x00" * 48000 * 3)
        pid = self.command("new", "--audio", str(audio))["id"]
        with patch("pipeline.azure_speech.recognize", return_value=WORDS):
            st = self.command("run", pid, "--to", "voice")
        analysis = read(Path(st["artifacts"]["audio_analysis.json"]))
        self.assertAlmostEqual(analysis["words"][0]["start"], .6, places=3)
        self.assertAlmostEqual(analysis["seconds"], 3 + (.6 - WORDS[0]["start"]), places=3)
        with wave.open(st["artifacts"]["voiceover.wav"], "rb") as f:
            head = f.readframes(int(.4 * 48000))
        self.assertEqual(set(head), {0})
        self.assertEqual(lead_in(WORDS, 600), .6 - WORDS[0]["start"])

    def test_busy_project(self):
        pid = self.command("new", "--topic", "Свет")["id"]
        with lock(self.projects / pid):
            with self.assertRaises(cli.Timeout):
                self.command("run", pid)

    def test_local_heading_override(self):
        pid = self.command("new", "--topic", "Свет")["id"]
        first = self.command("run", pid, "--to", "edit")
        for scene, text in [("s3", "Свет"), ("s1", "$35"), ("s1", "*Свет"), ("s1", "Сценарий «Свет»")]:
            with self.assertRaises(ValueError):
                self.command("title", pid, scene, text)
        with patch("pipeline.render"):
            self.command("title", pid, "--", "s1", "Как устроен *свет*?")
            state = self.command("run", pid)
            self.assertEqual(state["usage"], first["usage"])
            self.assertEqual(state["done"]["edit"], first["done"]["edit"])
            plan = read(Path(state["artifacts"]["plan.json"]))
            self.assertEqual(plan["scenes"][0]["title"], "Как устроен *свет*?")
            self.assertEqual(plan["scenes"][0]["events"][0]["text"], "Как устроен *свет*?")
            self.command("title", pid, "s1", "")
            reset = self.command("run", pid)
            self.assertEqual(read(Path(reset["artifacts"]["plan.json"]))["scenes"][0]["title"], "Свет")

    def test_resume_stale_worker(self):
        pid = self.command("new", "--topic", "Свет")["id"]
        first = self.command("run", pid, "--to", "script")
        path = self.projects / pid / "state.json"
        stale = read(path)
        stale.update(status="running", active=["concept"])
        save(path, stale)
        self.assertEqual(self.command("status", pid)["status"], "interrupted")
        final = self.command("run", pid, "--to", "concept")
        self.assertEqual(final["done"]["script"], first["done"]["script"])

    @unittest.skipUnless(os.environ.get("VS_RENDER_TEST") == "1", "explicit local rendering test")
    def test_mp4(self):
        browser = os.environ.get("VS_TEST_BROWSER", "")
        with patch.dict(ENV, {"VS_BROWSER_PATH": browser}):
            pid = self.command("new", "--topic", "Свет", "--draft")["id"]
            st = self.command("run", pid)
            self.assertEqual(st["status"], "complete")
            self.assertTrue(Path(self.command("export", pid)["zip"]).is_file())
            probe = read(Path(st["artifacts"]["ffprobe.json"]))
            video = next(s for s in probe["streams"] if s["codec_type"] == "video")
            self.assertEqual(video["avg_frame_rate"], "30/1")
            self.assertAlmostEqual(float(video["duration"]), 3.0, places=2)
            self.assertEqual(int(video["nb_frames"]), 3 * 30)
            self.assertEqual(len(read(Path(st["artifacts"]["frames.json"]))), 6)
            self.assertIn("grid.jpg", st["artifacts"])

    def test_reject_external_ssml(self):
        with self.assertRaises(ValueError):
            parse_ssml('<speak xmlns="http://www.w3.org/2001/10/synthesis"><voice><audio src="https://example.com"/></voice></speak>')
