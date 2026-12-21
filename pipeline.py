"""Production stages. Model responses are data, consumed only after validation."""
import copy
import json
import time
import shutil
import tempfile
import re
from pathlib import Path
from jsonschema.exceptions import ValidationError

from providers import azure_foundry, azure_speech
from studio import CFG, STYLE, prompt, read, save
from tools.audio_analysis import analysis, captions, check_board, ensure_intro, lead_in, make_ssml, pad_wav, sentence_starts, storyboard
from tools.headings import prepare_headings
from tools.blocks import MONEY, check as check_blocks, finalize, fit, polish, prune
from tools.render import normalize_for_stt, render
from tools.script_text import script_body
from tools.validation import parse_ssml, schema, validate, wav_info

ROLES = {"script": "scriptwriter", "concept": "director", "sound": "sound-director",
         "board": "audio-director", "edit": "video-editor"}
ROLES.update(motion_concept="motion-director", motion_board="motion-board", motion_edit="motion-edit")
STYLE_DOCS = {
    "motion_concept": ("EDITORIAL.md",), "motion_board": ("EDITORIAL.md",), "motion_edit": ("EDITORIAL.md",),
    "concept": ("DESIGN.md", "DIRECTION.md"),
    "board": ("DESIGN.md", "DIRECTION.md"),
    "edit": ("DESIGN.md", "DIRECTION.md", "SKILL.md", "WORKFLOW.md", "QA.md", "design-system.json"),
}


def model_instructions(stage):
    if stage == "pronunciation":
        return prompt("pronunciation")
    return "\n".join([prompt(ROLES[stage]), *((STYLE / name).read_text("utf-8")
                                              for name in STYLE_DOCS.get(stage, ()))])


class Production:
    def __init__(self, root, brief, inputs, usage, cancelled):
        self.root = root
        self.brief = brief
        self.inputs = inputs
        self.usage = usage
        self.cancelled = cancelled

    def file(self, stage, name):
        return self.inputs[stage] / name

    def model(self, name, check=None, prepare=None, trace=None, profile=None, **inputs):
        instruction = model_instructions(profile or name)
        spec = schema(profile or name)
        self.cancelled()
        attempts = 5 if name == "edit" else 3  # the editor's long structured answer needs more repair rounds
        for attempt in range(attempts):
            self.cancelled()
            try:
                result = azure_foundry.generate(name, instruction, inputs, spec, self.usage)
            except InterruptedError:
                raise
            except json.JSONDecodeError:
                if attempt == attempts - 1:
                    raise ValueError("Foundry не вернул корректный JSON. Проверьте развёртывание роли " + name)
                instruction += "\nОтвет должен содержать ровно один валидный JSON."
                continue
            except OSError as error:
                if attempt == attempts - 1:
                    raise
                for _ in range(max(2**attempt, getattr(error, "delay", 0))):
                    self.cancelled()
                    time.sleep(1)
                continue
            if trace:
                save(trace / f"response-{attempt + 1}.json", result)
            if prepare:
                result = prepare(result)
            try:
                validate(spec, result)
                return check(result) if check else result
            except ValidationError as exc:
                if attempt == attempts - 1:
                    raise
                inputs["previous_response"] = result
                inputs["validation_error"] = f"{list(exc.absolute_path)}: {exc.message}"
                instruction += "\nИсправь ошибку проверки и верни полный объект по схеме."

    def script(self, dest):
        mode = self.brief["mode"]
        if mode == "topic":
            def clean(result):
                try:
                    return {"text": script_body(result["text"])}
                except ValueError as exc:
                    raise ValidationError(str(exc)) from exc
            data = self.model("script", check=clean, topic=self.brief["topic"], language=self.brief["language"])
        elif mode == "audio":
            wav = self.root / self.brief["input"]
            with tempfile.TemporaryDirectory(dir=dest) as tmp:
                normalized = Path(tmp) / "stt.wav"
                normalize_for_stt(wav, normalized)
                words = azure_speech.recognize(normalized, self.brief["language"], self.usage)
            analysis(words, wav_info(wav))
            save(dest / "words.json", words)
            data = {"text": " ".join(w["text"] for w in words)}
        else:
            raw = (self.root / self.brief["input"]).read_text("utf-8-sig")
            data = {"text": parse_ssml(raw) if mode == "ssml" else script_body(raw)}
        save(dest / "script.json", validate(schema("script"), data))

    def concept(self, dest):
        inputs = {"script": read(self.file("script", "script.json"))}
        if self.brief.get("visual_reference"):
            inputs["visual_reference"] = (self.root / self.brief["visual_reference"]).read_text("utf-8-sig")
        data = self.model("concept", **inputs)
        save(dest / "visual_concept.json", data)

    def sound(self, dest):
        if self.brief["mode"] == "ssml":
            raw = ensure_intro((self.root / self.brief["input"]).read_text("utf-8-sig"),
                               CFG["voices"][self.brief["language"]]["intro_ms"])
        else:
            text = read(self.file("script", "script.json"))["text"]
            language = self.brief["language"]
            voice_settings = CFG["voices"][language]
            voice = self.brief.get("design", {}).get("voice")
            if voice and language == "ru-RU":
                voice_settings = dict(voice_settings, name=voice)
            from tools.audio_analysis import foreign_names, russian_readings, stress_checks, reviewed_stresses
            from tools.speech_review import SpeechReview
            review = SpeechReview(text, self.root) if language.lower().startswith("ru") else None
            names = foreign_names(" ".join(review.words.values())) if review else []
            checks = stress_checks(text) if language.lower().startswith("ru") else []
            def checked(result):
                return result, russian_readings(names, result), reviewed_stresses(checks, result)
            result, aliases, stresses = self.model("sound", text=text, names=names, stress_checks=checks,
                                                  check=checked, **(review.inputs() if review else {}))
            segments = result["segments"]
            if review:
                review.resolve(result, aliases, self.model, automatic_currency=not self.brief.get("say_sum_once"))
                if self.brief.get("say_sum_once"):
                    review.say_sum_once()
                save(dest / "pronunciation.json", dict(plan=review.plan, pending=review.pending,
                                                       unconfirmed=review.unconfirmed))
            save(dest / "readings.json", aliases)
            save(dest / "stress-review.json", stresses)
            try:
                raw = make_ssml(text, segments, language, voice_settings, aliases, stresses, review)
            except ValueError as exc:
                if str(exc) not in ("Разметка изменила утверждённый текст", "Разметка изменила границы слов"):
                    raise
                parts = re.split(r"(?<=[,.!?])\s+", text.strip())
                segments = [{"text": part, "pause": ("comma" if part.endswith(",") else "sentence")
                             if i < len(parts) - 1 else "none"} for i, part in enumerate(parts)]
                raw = make_ssml(text, segments, language, voice_settings, aliases, stresses, review)
        parse_ssml(raw)
        (dest / "voiceover.ssml").write_text(raw, encoding="utf-8")

    def voice(self, dest):
        wav = dest / "voiceover.wav"
        if self.brief["mode"] == "audio":
            words = read(self.file("script", "words.json"))
            pad = lead_in(words, CFG["voices"][self.brief["language"]]["intro_ms"])
            if pad:
                pad_wav(self.root / self.brief["input"], wav, pad)
                words = [{**w, "start": w["start"] + pad, "end": w["end"] + pad} for w in words]
            else:
                shutil.copyfile(self.root / self.brief["input"], wav)
        else:
            ssml = self.file("sound", "voiceover.ssml").read_text("utf-8")
            parse_ssml(ssml)
            words = azure_speech.synthesize(ssml, wav, self.brief["language"], self.usage)
            save(dest / "word_boundaries.json", words)
            from tools.audio_analysis import restore_aliases, synthesis_times
            if self.brief["mode"] != "ssml":
                words = restore_aliases(words, ssml)
            words = synthesis_times(words, ssml)
            info = wav_info(wav)
            # With Tailing-exact Azure trims the closing silence but still reports the last word's full duration.
            words = [{**w, "end": min(w["end"], info["seconds"])} for w in words]
            if (info["sampleRate"], info["channels"], info["bits"]) != (48000, 1, 16):
                raise ValueError("Azure Speech вернул неверный формат WAV")
        save(dest / "audio_analysis.json", analysis(words, wav_info(wav)))
        if "sound" in self.inputs and self.file("sound", "pronunciation.json").is_file():
            from tools.speech_review import remember
            self.cancelled()
            remember(self.root, read(self.file("sound", "pronunciation.json"))["pending"])

    def board(self, dest):
        audio = read(self.file("voice", "audio_analysis.json"))
        script = read(self.file("script", "script.json"))
        words = audio["words"]
        # Speech can report the same phrase end for several words. Use actual cuts for
        # minimum shot length and SRT, keeping raw provider boundaries in the voice stage.
        for current, following in zip(words, words[1:]):
            if current["start"] < following["start"]:
                current["end"] = min(current["end"], following["start"])
        opens = sentence_starts(words, script["text"])
        def check(result):
            return check_board(prepare_headings(result, words, opens), words, script["text"])
        decisions = self.model("board", check=check, trace=dest, audio=audio, concept=read(self.file("concept", "visual_concept.json")),
                               script=script, direction=self.brief.get("direction"))
        save(dest / "storyboard.json", storyboard(decisions, audio, self.brief["fps"], script["text"]))
        (dest / "captions.srt").write_text(captions(audio["words"]), encoding="utf-8")

    def edit(self, dest):
        plan = read(self.file("board", "storyboard.json"))
        audio = read(self.file("voice", "audio_analysis.json"))
        words = audio["words"]
        revision = self.brief.get("scene_revision")
        subset = plan["scenes"]
        art, context = {}, None
        prior_blocks = revision and self.root / "versions" / revision["edit"] / "blocks.json"
        if revision and revision["board"] == self.inputs["board"].name and prior_blocks.is_file():
            art = read(prior_blocks)
            subset = [s for s in subset if s["id"] == revision["scene"]]
            context = {sid: blocks for sid, blocks in art.items() if sid != revision["scene"]}
        else:
            revision = None
        brief = [{"id": s["id"], "title": s["title"], "purpose": s["purpose"], "visual": s["visual"],
                  "voice": s["voice"], "words": [[i, words[i]["text"]] for i in range(s["firstWord"], s["lastWordExclusive"])]}
                 for s in subset]
        # Small batches keep each answer short enough for slow deployments; earlier batches give keys to continue.
        # The payoff scene repeats the main number when the video speaks numbers (reference: the closing receipt).
        spoken = any(re.search(MONEY, s["voice"], re.I) for s in plan["scenes"])
        final = plan["scenes"][-1]["id"] if spoken else None
        for n in range(0, len(brief), 4):
            part, scenes = brief[n:n + 4], subset[n:n + 4]
            done = context or {sid: art[sid] for sid in art}
            result = self.model("edit", check=lambda r, s=scenes: check_blocks(r, s, final), prepare=lambda r, s=scenes: polish(fit(prune(r)), s),
                                trace=dest / "responses" / f"part{n // 4 + 1}", scenes=part,
                                revision=revision and revision["note"], other_scenes=done or None,
                                direction=self.brief.get("edit_direction") or self.brief.get("direction"))
            for item in result["scenes"]:
                art[item["id"]] = item["blocks"]
        # The model's design (blocks.json) is the edit result; timing and continuity are recomputed at render,
        # so fixing finalize or the renderer re-renders the same graphics instead of asking the model again.
        save(dest / "blocks.json", art)
        save(dest / "storyboard.json", plan)
        save(dest / "plan.json", finalize(copy.deepcopy(plan), copy.deepcopy(art), words))

    def render(self, dest):
        edit = self.inputs["edit"]
        if (edit / "storyboard.json").is_file():
            words = read(self.file("voice", "audio_analysis.json"))["words"]
            plan = finalize(read(edit / "storyboard.json"), read(edit / "blocks.json"), words)
        else:
            plan = read(self.file("edit", "plan.json"))
        for scene in plan["scenes"]:
            title = self.brief.get("title_overrides", {}).get(scene["id"])
            if title:
                scene["title"] = title
                scene["events"] = [{"frame": scene["startFrame"], "action": "title", "text": title}]
        save(dest / "plan.json", plan)
        render(plan, self.file("voice", "voiceover.wav"), dest, self.cancelled)
