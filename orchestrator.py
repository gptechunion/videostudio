"""VideoStudio CLI used by the isolated Hermes skill and local operators."""
import argparse
import json
import re
import shutil
import sys
import uuid
import zipfile
from pathlib import Path

from filelock import Timeout
from jsonschema.exceptions import ValidationError

from jobs import STAGES, Job, dependencies, invalidate, lock
from studio import CFG, ENV, PROJECTS, ROOT, STYLE, TOKENS, read, save
from tools.validation import parse_ssml, wav_info
from tools.library import collect
from tools.script_text import check_copy, script_body


def create(args):
    mode = next(m for m in ("topic", "script", "ssml", "audio") if getattr(args, m) is not None)
    if args.language not in CFG["voices"]:
        raise ValueError("Добавьте голос языка в config.yaml")
    fps = args.fps if args.fps is not None else TOKENS["canvas"]["draftFps" if args.draft else "finalFps"]
    if not 1 <= fps <= 240:
        raise ValueError("FPS вне диапазона 1–240")
    narrated = args.profile == "studio"
    editorial = args.profile == "editorial"
    if editorial and (mode not in ("topic","script") or (mode == "topic" and args.planner == "local")):
        raise ValueError("Для темы выберите Foundry. Для WAV или SSML выберите озвучку.")
    if (editorial or narrated) and args.fps is None:
        fps = 24
    if not set(args.review) <= set(dependencies(mode, editorial)):
        raise ValueError("Выбран пропущенный этап согласования")
    brief = {"mode": mode, "language": args.language, "fps": fps, "review": args.review}
    if narrated:
        from tools.templates import snapshot
        if args.page or args.template:
            brief["design"] = snapshot(PROJECTS, args.page, args.template)
        brief.update(profile="studio", planner="foundry", soundtrack="music",
                     photos=[Path(p).stem[:60] for p in args.photo])
    if editorial:
        if len(args.cta.strip()) > 48:
            raise ValueError("Финальный призыв до 48 знаков")
        brief.update(profile=args.profile, planner=args.planner, soundtrack=args.soundtrack,
                     photos=[Path(p).stem[:60] for p in args.photo], cta=args.cta.strip())
    if mode == "topic":
        brief["topic"] = args.topic.strip()
        if not brief["topic"]:
            raise ValueError("Пустая тема")
    else:
        src = Path(getattr(args, mode))
        if mode == "audio":
            wav_info(src)
        elif mode == "ssml":
            parse_ssml(src.read_text("utf-8-sig"))
        else:
            brief["title"] = " ".join(script_body(src.read_text("utf-8-sig")).split())[:64]
        brief["input"] = "input" + {"script": ".txt", "ssml": ".ssml", "audio": ".wav"}[mode]
    root = PROJECTS / uuid.uuid4().hex
    root.mkdir(parents=True)
    if (editorial or narrated) and args.photo:
        from tools.editorial import copy_photos
        try:
            copy_photos(args.photo, root)
        except Exception:
            shutil.rmtree(root)
            raise
    if mode != "topic":
        shutil.copyfile(src, root / brief["input"])
    if editorial:
        from tools.direction import next_theme
        brief["theme"] = next_theme(PROJECTS)
    save(root / "state.json", {"id": root.name, "brief": brief, "status": "ready", "usage": {},
                               "active": [], "approved": {}, "done": {}})
    return {"id": root.name}


def status(root):
    state = read(root / "state.json")
    state["cancel_requested"] = (root / "cancel").exists()
    if state["status"] == "running":
        try:
            with lock(root):
                state = read(root / "state.json")
                if state["status"] == "running":
                    state.update(status="interrupted", active=[])
        except Timeout:
            pass
    totals = state["usage"]
    costs = [("prompt_tokens", "input_per_million_tokens", 1e6), ("completion_tokens", "output_per_million_tokens", 1e6),
             ("speech_characters", "tts_per_million_characters", 1e6), ("recognition_seconds", "stt_per_hour", 3600)]
    state["estimated_cost"] = {key: (None if CFG["limits"][rate] is None else
                                      round(totals.get(key, 0) * CFG["limits"][rate] / unit, 6))
                               for key, rate, unit in costs}
    state["artifacts"] = {file: str(root / "versions" / entry["version"] / file)
                          for stage in STAGES if (entry := state["done"].get(stage)) for file in entry["files"]}
    return state


def export(root):
    state = status(root)
    if state["status"] != "complete":
        raise ValueError("Сначала завершите рендер и согласования")
    dest = root / "sources.zip"
    tmp = root / "sources.tmp"
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
        for name, path in state["artifacts"].items():
            if not name.endswith(".mp4"):
                z.write(path, "artifacts/" + name)
        for folder in ("renderer/src", "style-library/namo-motion-studio"):
            for path in (ROOT / folder).rglob("*"):
                if path.is_file():
                    z.write(path, str(path.relative_to(ROOT)))
        for name in ("render.mjs", "package.json", "package-lock.json", "tsconfig.json"):
            z.write(ROOT / "renderer" / name, "renderer/" + name)
        z.writestr("README.txt", "From renderer: npm ci\nCreate public/ and copy voiceover.wav or score.wav and photo-*.png from artifacts/ when present.\n"
                   "node render.mjs ../artifacts/plan.json public output.mp4 2\n")
    tmp.replace(dest)
    return {"zip": str(dest), "video": state["artifacts"]["video.mp4"]}


def execute(args):
    if args.cmd == "new":
        if args.planner != "foundry" or args.soundtrack != "music":
            raise ValueError("Новые ролики используют Foundry, голос и музыку. Уберите параметры local и silent.")
        if args.cta:
            raise ValueError("Включите финальную фразу в текст для озвучки.")
        args.profile = "studio"
        return create(args)
    if args.cmd == "list":
        return [{"id": p.parent.name, "status": status(p.parent)["status"]} for p in sorted(PROJECTS.glob("*/state.json"))]
    if args.cmd == "doctor":
        from tools.render import binary
        import azure.cognitiveservices.speech as speech
        return {"python": sys.version.split()[0], "speech_sdk": speech.__version__,
                "node": shutil.which("node"), "ffmpeg": binary("ffmpeg"), "ffprobe": binary("ffprobe"),
                "renderer": (ROOT / "renderer/node_modules/remotion").is_dir(),
                "configured": {k: bool(ENV.get(k)) for k in ("VS_FOUNDRY_BASE_URL","VS_FOUNDRY_API_KEY",
                              "VS_FOUNDRY_DEPLOYMENT","VS_SPEECH_REGION","VS_SPEECH_KEY")}}
    if not re.fullmatch("[a-f0-9]{32}", args.id):
        raise ValueError("Неверный ID проекта")
    root = PROJECTS / args.id
    if not (root / "state.json").is_file():
        raise ValueError("Проект не найден")
    if args.cmd not in ("status", "export", "cancel", "collect") and read(root / "state.json")["brief"].get("profile") != "studio":
        raise ValueError("Архивный проект. Создайте новую версию по его тексту или озвучке.")
    return project_command(args, root)


def project_command(args, root):
    if args.cmd == "status":
        return status(root)
    if args.cmd == "cancel":
        (root / "cancel").touch()
        return {"id": args.id, "cancel_requested": True}
    with lock(root):
        if args.cmd == "collect":
            return {"video": str(collect(root, status(root), ROOT / "Студия", args.name))}
        job = Job(root)
        state = job.state
        if args.cmd == "run":
            job.run(args.to, args.resume)
        elif args.cmd == "variant":
            job.variant(args.restore)
        elif args.cmd == "rerun":
            if args.stage not in job.graph:
                raise ValueError("Этап пропущен для этого входа")
            invalidate(state, args.stage, job.graph)
            if args.stage == "edit":
                job.brief.pop("scene_revision", None)
            job.commit()
            job.run(args.stage)
        elif args.cmd == "approve":
            if args.stage not in state["done"]:
                raise ValueError("Нет версии для согласования")
            state["approved"][args.stage] = state["done"][args.stage]["version"]
            state["status"] = "ready"
            job.commit()
        elif args.cmd == "set-script":
            if job.brief["mode"] in ("ssml", "audio"):
                raise ValueError("Для замены речи импортируйте изменённый SSML или WAV новым проектом")
            data = args.file.read_text("utf-8-sig").strip()
            body = script_body(data)
            new = "script-" + uuid.uuid4().hex + ".txt"
            (root / new).write_text(data, encoding="utf-8")
            job.brief.pop("topic", None)
            job.brief["say_sum_once"] = getattr(args, "say_sum_once", False)
            job.brief.update(mode="script", input=new, title=" ".join(body.split())[:64])
            invalidate(state, "script", job.graph)
            job.commit()
        elif args.cmd == "title":
            if (job.editorial and not job.narrated) or "edit" not in state["done"]:
                raise ValueError("Для правки заголовка нужен готовый монтаж Namo с озвучкой")
            version = state["done"]["edit"]["version"]
            plan = read(root / "versions" / version / "plan.json")
            if args.scene not in {s["id"] for s in plan["scenes"]}:
                raise ValueError("Нет такой сцены")
            title = " ".join(args.text.split())
            if title:
                try:
                    check_copy(title.replace("*", ""))
                except ValidationError as exc:
                    raise ValueError(exc.message) from exc
                if (len(title) > 44 or len(title.split()) > 5 or re.search(r"\d|[$%€₽£]", title)
                        or not re.search(r"\w", title)):
                    raise ValueError("Заголовок до 5 слов и 44 знаков, без чисел и валют")
                if "*" in title and not re.fullmatch(r"[^*]*\*[^*\s]+(?: [^*\s]+)?\*[^*]*", title):
                    raise ValueError("Выделите одно или два соседних слова парой звёздочек")
                if job.narrated:
                    from tools.editorial import NUMBER
                    row = next(s for s in plan["scenes"] if s["id"] == args.scene)
                    if NUMBER.search(row["title"]):
                        raise ValueError("Заголовок с числом связан со сценарием. Измените сценарий.")
                job.brief.setdefault("title_overrides", {})[args.scene] = title
            else:
                job.brief.get("title_overrides", {}).pop(args.scene, None)
            state.pop("takes", None)
            state.pop("takes_edit", None)
            invalidate(state, "render", job.graph)
            job.commit()
        elif args.cmd == "scene":
            if job.editorial and (job.brief["planner"]=="local" or args.scene=="cta"):
                raise ValueError("Правки по описанию доступны для содержательных сцен Foundry")
            if "edit" not in state["done"]:
                raise ValueError("Требуется завершённый монтажный план")
            version = state["done"]["edit"]["version"]
            plan = read(root / "versions" / version / "plan.json")
            if args.scene not in [s["id"] for s in plan["scenes"]]:
                raise ValueError("Нет такой сцены")
            job.brief["scene_revision"] = {"edit": version, "board": state["done"]["board"]["version"],
                                           "scene": args.scene, "note": args.note}
            invalidate(state, "edit", job.graph)
            job.commit()
            job.run("edit")
        elif args.cmd == "direct":
            # Visual direction from the author: the board and the editor redo the picture, the voice stays as it is.
            if "board" not in job.graph:
                raise ValueError("Этап раскадровки пропущен для этого входа")
            job.brief.pop("scene_revision", None)
            if args.note.startswith("@"):
                # A ready storyboard from outside the studio: quotes in a long shell argument get mangled on Windows.
                args.note = Path(args.note[1:]).read_text(encoding="utf-8-sig")
            if args.editor:
                # Only the editor redoes the picture on the approved storyboard: scenes and voice stay as they are.
                if "edit" not in state["done"]:
                    raise ValueError("Требуется готовая раскадровка и монтаж")
                job.brief["edit_direction"] = args.note.strip()
                invalidate(state, "edit", job.graph)
            else:
                job.brief["direction"] = args.note.strip()
                job.brief.pop("edit_direction", None)
                invalidate(state, "board", job.graph)
            job.commit()
            job.run("edit")
        elif args.cmd == "export":
            return export(root)
        if state["status"] == "complete" and root.parent == ROOT / "projects":
            try:
                collect(root, status(root), ROOT / "Студия")
            except (OSError, Timeout, ValueError, KeyError) as exc:
                print(f"Ролик готов, но копию не удалось сохранить в папке студии. {exc}", file=sys.stderr)
    return status(root)


def parser():
    p = argparse.ArgumentParser(description="VideoStudio")
    sub = p.add_subparsers(dest="cmd", required=True)
    for cmd in ("list", "doctor"):
        sub.add_parser(cmd)
    new = sub.add_parser("new")
    inp = new.add_mutually_exclusive_group(required=True)
    for name in ("topic", "script", "ssml", "audio"):
        inp.add_argument("--" + name)
    new.add_argument("--language", default=CFG["language"])
    new.add_argument("--profile", choices=["studio","classic","editorial"], default="studio")
    new.add_argument("--planner", choices=["local","foundry"], default="foundry")
    new.add_argument("--soundtrack", choices=["music","silent"], default="music")
    new.add_argument("--photo", action="append", default=[])
    new.add_argument("--template", help="Идентификатор визуального шаблона")
    new.add_argument("--page", help="Идентификатор страницы студии")
    new.add_argument("--cta", default="")
    new.add_argument("--fps", type=int)
    new.add_argument("--draft", action="store_true")
    new.add_argument("--review", nargs="+", choices=STAGES, default=[])
    for cmd in ("status", "collect", "variant", "run", "rerun", "cancel", "approve", "set-script", "scene", "title", "direct", "export"):
        s = sub.add_parser(cmd)
        s.add_argument("id")
        if cmd == "collect":
            s.add_argument("--name", help="название первой копии в папке студии")
        if cmd == "variant":
            s.add_argument("--restore", type=int)
        if cmd == "run":
            s.add_argument("--to", default="render", choices=STAGES)
            s.add_argument("--resume", action="store_true")
        if cmd in ("approve", "rerun"):
            s.add_argument("stage", choices=STAGES)
        if cmd == "set-script":
            s.add_argument("file", type=Path)
            s.add_argument("--say-sum-once", action="store_true",
                           help="Произнести «сум» только при первой цене, сохранив валюту в графике")
        if cmd == "scene":
            s.add_argument("scene")
            s.add_argument("note")
        if cmd == "title":
            s.add_argument("scene")
            s.add_argument("text", help="новый заголовок Namo, пустая строка для возврата к раскадровке")
        if cmd == "direct":
            s.add_argument("note", help="пожелания к визуалу для раскадровки и монтажа")
            s.add_argument("--editor", action="store_true",
                           help="задание только монтажёру: раскадровка и озвучка остаются прежними")
    return p


if __name__ == "__main__":
    try:
        print(json.dumps(execute(parser().parse_args()), ensure_ascii=False, indent=2))
    except Timeout:
        sys.exit("Проект уже занят другим процессом")
    except (ValueError, RuntimeError, OSError, KeyError) as exc:
        sys.exit(str(exc))
