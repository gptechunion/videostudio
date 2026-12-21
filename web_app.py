"""Local web controls for VideoStudio. The CLI remains the production worker."""
import argparse
import base64
import hashlib
import io
from functools import lru_cache
import json
import mimetypes
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import wave
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import quote, unquote, urlsplit
from xml.etree.ElementTree import ParseError

import yaml
from dotenv import dotenv_values, set_key
from filelock import FileLock, Timeout

import orchestrator
from jobs import STAGES, dependencies, lock
from pipeline import ROLES, STYLE_DOCS, model_instructions
from providers.azure_foundry import system_prompt
from studio import PROJECTS, ROOT, prompt_path, read
from tools.validation import schema
from tools.library import filename
from tools.templates import CATALOG, pages, update_page

WEB = ROOT / "web"
ENV_FILE = ROOT / ".env"
CONFIG_FILE = ROOT / "config.yaml"
SETTINGS_LOCK = ROOT / ".runtime" / "web-settings.lock"
ROLES = {**ROLES, "voice": "voice-actor"}
PROMPT_FILES = {stage: prompt_path(role) for stage, role in ROLES.items()}
PROVIDER_FIELDS = ("base_url", "deployment", "region", "foundry_key", "speech_key")
CONFIG_LOCK = threading.RLock()
MAX_REQUEST = 48 * 1024 * 1024
ID = r"[a-f0-9]{32}"


@lru_cache(maxsize=1)
def music_sample():
    from tools.soundtrack import RATE, bed, write_audio
    samples = bed(9 * RATE, lambda: None)
    stream = io.BytesIO()
    write_audio(stream, samples * .18)
    return stream.getvalue()


def fresh_config():
    return yaml.safe_load(CONFIG_FILE.read_text("utf-8"))


def revision(value):
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def replace_text(path, value):
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=path.parent, delete=False) as out:
        temp = Path(out.name)
        out.write(value)
    try:
        temp.replace(path)
    finally:
        temp.unlink(missing_ok=True)


def cli(*args):
    return orchestrator.execute(orchestrator.parser().parse_args(args))


def prompt_data(stage):
    path = PROMPT_FILES[stage]
    content = path.read_text("utf-8")
    docs = STYLE_DOCS.get(stage, ())
    return {"stage": stage, "file": path.relative_to(ROOT).as_posix(), "content": content,
            "revision": revision(content), "documents": docs,
            "effective": None if stage == "voice" else system_prompt(model_instructions(stage), schema(stage))}


def settings():
    cfg = fresh_config()
    env = dotenv_values(ENV_FILE, interpolate=False)
    model = cfg["foundry"]
    roles, ready = {}, {}
    for stage in ROLES.keys() - {"voice","motion_concept","motion_board","motion_edit"}:
        role = {**model, **model["roles"].get(stage, {})}
        roles[stage] = role.get("deployment") or env.get(role["deployment_env"]) or ""
        # Settings report presence only.
        ready[stage] = bool(roles[stage] and env.get(role["base_url_env"]) and env.get(role["key_env"]))
    return {"ready":ready, "base_url": env.get(model["base_url_env"]) or "",
            "deployment": model.get("deployment") or env.get(model["deployment_env"]) or "",
              "image_deployment": env.get("VS_IMAGE_DEPLOYMENT") or "",
            "region": env.get("VS_SPEECH_REGION") or "",
            "foundry_configured": bool(env.get(model["key_env"])),
            "speech_configured": bool(env.get("VS_SPEECH_KEY")),
            "default_language": cfg["language"], "voices": cfg["voices"], "roles": roles}


def update_settings(data):
    env = dotenv_values(ENV_FILE, interpolate=False)
    cfg_text = CONFIG_FILE.read_text("utf-8")
    cfg = yaml.safe_load(cfg_text)
    model = cfg["foundry"]
    get = lambda field: strings(data, field)
    endpoint, deployment, region = (get(field) for field in PROVIDER_FIELDS[:3])
    if endpoint:
        url = urlsplit(endpoint)
        if (url.scheme != "https" or not re.fullmatch(r"[a-z0-9-]+\.(?:openai|services\.ai)\.azure\.com",
                url.netloc, re.I) or not re.fullmatch(r"(?:/api/projects/[A-Za-z0-9_.-]+)?/openai/v1/?", url.path)
                or url.query or url.fragment):
            raise ValueError("Укажите HTTPS endpoint ресурса Azure с окончанием /openai/v1")
        endpoint = endpoint.rstrip("/")
    if region and not re.fullmatch(r"[a-z0-9]+", region):
        raise ValueError("Укажите код региона Azure Speech, например eastus")
    if model.get("deployment") and deployment != model["deployment"]:
        raise ValueError("Основная модель задана напрямую в config.yaml")
    new_values = {model["base_url_env"]: endpoint, model["deployment_env"]: deployment,
                  "VS_SPEECH_REGION": region}
    if "image_deployment" in data:
        image_model = get("image_deployment")
        if image_model and not re.fullmatch(r"[A-Za-z0-9_.-]{1,64}", image_model):
            raise ValueError("Проверьте имя развёртывания GPT Image в Azure")
        new_values["VS_IMAGE_DEPLOYMENT"] = image_model
    for field, key in (("foundry_key", model["key_env"]), ("speech_key", "VS_SPEECH_KEY")):
        value = get(field)
        if value:
            if any(char.isspace() for char in value):
                raise ValueError("Ключ Azure содержит пробел")
            new_values[key] = value

    language = get("language")
    voice = cfg["voices"].get(language)
    if not voice:
        raise ValueError("Неизвестный язык")
    name, rate = get("voice"), get("rate")
    if not re.fullmatch(r"[A-Za-z0-9-]+", name) or not re.fullmatch(r"[+-]?\d+%", rate):
        raise ValueError("Укажите имя голоса Azure и темп в процентах")
    changes = {"name": name, "rate": rate}
    for key in ("intro_ms", "outro_ms", "sentence_ms", "comma_ms"):
        if type(data.get(key)) is not int or data[key] < 0:
            raise ValueError("Паузы задаются целыми неотрицательными числами")
        changes[key] = data[key]
    if any(voice.get(key) != value for key, value in changes.items()):
        # Edit scalar values in place so comments and per-role overrides stay intact.
        node = yaml.compose(cfg_text)
        child = lambda parent, key: next(v for k, v in parent.value if k.value == key)
        voice_node = child(child(node, "voices"), language)
        patches = []
        for key, value in changes.items():
            field = child(voice_node, key)
            patches.append((field.start_mark.index, field.end_mark.index, json.dumps(value)))
        for start, end, value in sorted(patches, reverse=True):
            cfg_text = cfg_text[:start] + value + cfg_text[end:]
    if any(env.get(key) != value for key, value in new_values.items()):
        with tempfile.NamedTemporaryFile(dir=ROOT, prefix=".env.web-", delete=False) as file:
            temp = Path(file.name)
        try:
            if ENV_FILE.exists():
                shutil.copyfile(ENV_FILE, temp)
            for key, value in new_values.items():
                if env.get(key) != value:
                    set_key(temp, key, value)
            temp.replace(ENV_FILE)
        finally:
            temp.unlink(missing_ok=True)
    if cfg_text != CONFIG_FILE.read_text("utf-8"):
        replace_text(CONFIG_FILE, cfg_text)
    return settings()


def strings(data, field):
    value = data.get(field, "")
    if not isinstance(value, str):
        raise ValueError(f"Поле {field} должно быть текстом")
    return value.strip()


def project_root(pid):
    root = PROJECTS / pid
    if not (root / "state.json").is_file():
        raise FileNotFoundError("Проект не найден")
    return root


def trash_entries():
    entries = []
    for record in PROJECTS.glob("*/trashed.json"):
        root = record.parent
        if not re.fullmatch(ID, root.name) or root.resolve() != PROJECTS.resolve() / root.name:
            continue
        try:
            state = read(record)
            brief = state["brief"]
            title = brief.get("title") or brief.get("topic") or "Моя озвучка"
            if (root / "library.json").is_file():
                title = read(root / "library.json")["title"]
            entries.append(dict(id=root.name, title=title, updated=int(record.stat().st_mtime),
                                status="trashed", profile=brief.get("profile")))
        except FileNotFoundError:
            continue
    return sorted(entries, key=lambda item: item["updated"], reverse=True)


def change_library(server, data):
    action, ids = data.get("action"), data.get("ids")
    if action not in ("trash", "restore", "purge") or not isinstance(ids, list) or not ids:
        raise ValueError("Выберите проекты и действие")
    if any(not isinstance(pid, str) or not re.fullmatch(ID, pid) for pid in ids):
        raise ValueError("Неверный номер проекта")
    if action == "purge" and data.get("permanent") is not True:
        raise ValueError("Подтвердите окончательное удаление")
    changed, skipped = [], []
    with FileLock(str(PROJECTS / ".library-actions.lock"), timeout=5):
        for pid in dict.fromkeys(ids):
            root = PROJECTS / pid
            live, trash = root / "state.json", root / "trashed.json"
            try:
                if (not root.is_dir() or root.resolve() != PROJECTS.resolve() / pid or
                        live.is_symlink() or trash.is_symlink()):
                    raise ValueError
                with server.process_lock:
                    worker = server.processes.get(pid)
                    if worker and worker.poll() is None:
                        raise ValueError
                    # State filename is the visibility switch for both CLI and web.
                    # A worker or a simultaneous CLI operation holds this same lock.
                    with lock(root):
                        if action == "trash":
                            if not live.is_file() or trash.exists() or read(live)["id"] != pid:
                                raise ValueError
                            live.rename(trash)
                        else:
                            if live.exists() or not trash.is_file() or read(trash)["id"] != pid:
                                raise ValueError
                            if action == "restore":
                                trash.rename(live)
                    server.processes.pop(pid, None)
                if action == "purge":
                    # No live state to start a worker. Close worker.lock before Windows deletes it.
                    shutil.rmtree(root)
                changed.append(pid)
            except (OSError, ValueError, KeyError, Timeout):
                skipped.append(pid)
    return dict(changed=changed, skipped=skipped)


def start_worker(server, root, *args):
    pid = root.name
    with server.process_lock:
        existing = server.processes.get(pid)
        if existing and existing.poll() is None:
            raise Timeout(str(root))
        with lock(root):
            project_root(pid)
        options = ({"creationflags": subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP}
                   if os.name == "nt" else {"start_new_session": True})
        with (root / "web-worker.log").open("wb") as log:
            process = subprocess.Popen([sys.executable, "-X", "utf8", str(ROOT / "orchestrator.py"), *args],
                                       cwd=ROOT, stdin=subprocess.DEVNULL, stdout=log,
                                       stderr=subprocess.STDOUT, **options)
        server.processes[pid] = process


def project_data(server, root):
    project = orchestrator.status(root)
    pid = root.name
    with server.process_lock:
        process = server.processes.get(pid)
        if process:
            code = process.poll()
            if code is None and not project["active"] and project["status"] not in ("running", "failed"):
                project["status"] = "running"
            if code is not None:
                server.processes.pop(pid)
                if code and project["status"] != "failed" and project["status"] != "running":
                    project["worker_error"] = "Не удалось запустить этап. Подробности в web-worker.log."
    if "render" in project["active"]:
        logs = list((root/"versions").glob("render-*/render.log"))
        if logs:
            latest = max(logs,key=lambda f:f.stat().st_mtime)
            with latest.open("rb") as f:
                f.seek(max(0,latest.stat().st_size-1024))
                matches = re.findall(rb"progress=(\d+)",f.read())
                if matches:
                    project["percent"] = int(matches[-1])
    files = project["artifacts"]
    project["artifacts"] = [key for key, value in files.items() if Path(value).is_file()]
    if (root / "sources.zip").is_file() and project["status"] == "complete":
        project["artifacts"].append("sources.zip")
    library = root / "library.json"
    if library.exists():
        project["display_title"] = read(library)["title"]
    project["stages"] = list(dependencies(project["brief"]["mode"], project["brief"].get("profile")=="editorial"))
    project["script"] = read(Path(files["script.json"]))["text"] if "script.json" in project["artifacts"] else ""
    project["scenes"] = []
    if "plan.json" in project["artifacts"]:
        plan = read(Path(files["plan.json"]))
        project["scenes"] = [s["id"] for s in plan["scenes"]]
        project["direction"] = plan.get("direction", {})
        project["timeline"] = [{"id":r["id"], "start":round(r["startFrame"]/plan["fps"],3)} for r in plan["scenes"]]
        project["seconds"] = round(plan["durationFrames"]/plan["fps"],1)
        overrides = project["brief"].get("title_overrides", {})
        project["scene_titles"] = {s["id"]: overrides.get(s["id"], s["title"]) for s in plan["scenes"]}
    return project


def create_project(data):
    mode = strings(data, "mode")
    if mode not in ("topic", "script", "ssml", "audio"):
        raise ValueError("Выберите тип исходного материала")
    language = strings(data, "language")
    fps = data.get("fps")
    if type(fps) is not int:
        raise ValueError("Укажите целую частоту кадров")
    args = ["new", f"--language={language}", f"--fps={fps}"]
    for field in ("template", "page"):
        if data.get(field):
            args.append(f"--{field}=" + strings(data, field))
    if data.get("review"):
        args.extend(["--review", "script"])
    content = strings(data, "content")
    with tempfile.TemporaryDirectory() as folder:
        if data.get("planner") == "local" or data.get("soundtrack") == "silent":
            raise ValueError("Обновите страницу. Все новые видео создаются с голосом и музыкой.")
        photos = data.get("photos", [])
        if not isinstance(photos, list) or len(photos) > 6:
            raise ValueError("До 6 фотографий")
        for i, photo in enumerate(photos):
            if not isinstance(photo, dict):
                raise ValueError("Неизвестный формат фото")
            label = re.sub(r"[^а-яА-ЯёЁa-zA-Z0-9 +=-]", " ", strings(photo,"name"))[:45].strip()
            image = Path(folder) / f"{i+1}-{label}.png"
            image.write_bytes(base64.b64decode(strings(photo,"content"), validate=True))
            args.append("--photo="+str(image))
        if mode == "topic":
            return cli(*args, f"--topic={content}")
        path = Path(folder) / mode
        if mode == "audio":
            path.write_bytes(base64.b64decode(content, validate=True))
        else:
            path.write_text(content, encoding="utf-8")
        return cli(*args, f"--{mode}={path}")


class StudioServer(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, port):
        super().__init__(("127.0.0.1", port), Handler)
        self.processes = {}
        self.process_lock = threading.Lock()
        port = self.server_port
        self.hosts = {f"127.0.0.1:{port}", f"localhost:{port}"}


class Handler(BaseHTTPRequestHandler):
    def request_path(self):
        if self.headers.get("Host") not in self.server.hosts:
            raise PermissionError("Откройте панель по локальному адресу")
        return unquote(urlsplit(self.path).path)

    def headers_for(self, code, media, size, **extra):
        self.send_response(code)
        self.send_header("Content-Type", media)
        self.send_header("Content-Length", str(size))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", "default-src 'self'; img-src 'self' data:; object-src 'none'; frame-ancestors 'none'")
        for key, value in extra.items():
            self.send_header(key.replace("_", "-"), value)
        self.end_headers()

    def json(self, data, code=200):
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.headers_for(code, "application/json; charset=utf-8", len(body))
        self.wfile.write(body)

    def file(self, path, download=False, title=None):
        media = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
        if media.startswith("text/") or media in ("application/json", "application/javascript"):
            media += "; charset=utf-8"
        with path.open("rb") as stream:
            size = os.fstat(stream.fileno()).st_size
            start, end, code = 0, size - 1, 200
            extras = {"Accept_Ranges": "bytes"}
            value = self.headers.get("Range")
            if value:
                match = re.fullmatch(r"bytes=(\d*)-(\d*)", value)
                if match:
                    a, b = match.groups()
                    if a:
                        start, end = int(a), min(end, int(b)) if b else end
                    elif b:
                        start = max(0, size - int(b))
                    else:
                        start = size
                if not match or start >= size or start > end:
                    self.headers_for(416, media, 0, Content_Range=f"bytes */{size}")
                    return
                code = 206
                extras["Content_Range"] = f"bytes {start}-{end}/{size}"
            if download:
                extras["Content_Disposition"] = f'attachment; filename="{path.name}"'
                if title:
                    name = filename(title) + path.suffix
                    extras["Content_Disposition"] += "; filename*=UTF-8''" + quote(name, safe="")
            remaining = end - start + 1
            self.headers_for(code, media, remaining, **extras)
            stream.seek(start)
            while remaining:
                chunk = stream.read(min(remaining, 128 * 1024))
                if not chunk:
                    break
                self.wfile.write(chunk)
                remaining -= len(chunk)

    def do_GET(self):
        self.respond(self.get)

    def do_POST(self):
        self.respond(self.post)

    def respond(self, fn):
        try:
            fn(self.request_path())
        except (BrokenPipeError, ConnectionResetError):
            pass
        except Timeout:
            self.json({"error": "Проект или настройки уже изменяются. Повторите позже."}, 409)
        except PermissionError as exc:
            self.json({"error": str(exc)}, 403)
        except FileNotFoundError as exc:
            self.json({"error": exc.args[0] if exc.errno is None else "Файл не найден"}, 404)
        except (ValueError, KeyError, ParseError, wave.Error, EOFError) as exc:
            self.json({"error": str(exc) or "Неверные данные"}, 400)
        except Exception:
            self.log_error("Failed to handle request")
            self.json({"error": "Не удалось выполнить операцию"}, 500)

    def get(self, path):
        static = {"/": "index.html", "/app.js": "app.js", "/styles.css": "styles.css", "/templates.js":"templates.js", "/templates.css":"templates.css"}
        if match := re.fullmatch(r"/samples/(burger|bill|breakfast|comparison)\.jpg", path):
            return self.file(WEB / "samples" / (match[1] + ".jpg"))
        if path == "/music.wav":
            body = music_sample()
            self.headers_for(200, "audio/wav", len(body))
            self.wfile.write(body)
            return
        if path in static:
            return self.file(WEB / static[path])
        if match := re.fullmatch(r"/fonts/(inter-(?:latin|cyrillic)-(?:400|500|600|700|900)-normal\.woff2)", path):
            return self.file(ROOT / "renderer/node_modules/@fontsource/inter/files" / match[1])
        if match := re.fullmatch(r"/api/examples/(battery|combo|energy|coffee)", path):
            example = ROOT / "examples" / (match[1] + ".txt")
            return self.json({"content": example.read_text("utf-8").strip()})
        if path == "/api/designs":
            return self.json({"templates": CATALOG, "pages": list(pages(PROJECTS).values())})
        if match := re.fullmatch(r"/templates/([a-z]+-[0-2]\.jpg)", path):
            return self.file(WEB / "templates" / match[1])
        if path == "/api/trash":
            return self.json(trash_entries())
        if path == "/api/projects":
            items = []
            for entry in PROJECTS.glob("*/state.json"):
                if re.fullmatch(ID, entry.parent.name):
                    try:
                        updated = int(entry.stat().st_mtime)
                        p = project_data(self.server, entry.parent)
                    except FileNotFoundError:
                        continue
                    brief = p["brief"]
                    title = p.get("display_title") or brief.get("title") or brief.get("topic") or p["script"] or "Моя озвучка"
                    title = re.sub(r"^Сценарий\s+«([^»]+)».*", r"\1", title, flags=re.S|re.I)
                    items.append({"id":p["id"], "title":" ".join(title.split())[:82], "status":p["status"],
                        "template":brief.get("design",{}).get("template","namo"),
                        "page":brief.get("design",{}).get("name",""),
                        "seconds":p.get("seconds"), "profile":brief.get("profile"), "updated":updated,
                        "cover":"cover.jpg" in p["artifacts"], "version":p.get("done",{}).get("render",{}).get("version")})
            return self.json(sorted(items, key=lambda p: p["updated"], reverse=True))
        if path == "/api/settings":
            with CONFIG_LOCK:
                return self.json(settings())
        if path == "/api/prompts":
            return self.json([{"stage": name, "file": file.relative_to(ROOT).as_posix()}
                              for name, file in PROMPT_FILES.items()])
        if match := re.fullmatch(r"/api/prompts/(\w+)", path):
            with CONFIG_LOCK:
                return self.json(prompt_data(match[1]))
        if match := re.fullmatch(rf"/api/projects/({ID})(?:/(preview|download)/([-\w.]+))?", path):
            root = project_root(match[1])
            if not match[2]:
                return self.json(project_data(self.server, root))
            file = match[3]
            if file == "sources.zip":
                candidate = root / file if orchestrator.status(root)["status"] == "complete" else None
            else:
                candidate = orchestrator.status(root)["artifacts"].get(file)
            if candidate and Path(candidate).resolve().is_relative_to(root.resolve()):
                if match[2] == "download" or file in ("video.mp4","cover.jpg","grid.jpg"):
                    library = root / "library.json"
                    title = (read(library)["title"] if file == "video.mp4" and match[2] == "download"
                             and library.is_file() else None)
                    return self.file(Path(candidate), download=match[2] == "download", title=title)
        raise FileNotFoundError("Страница или файл не найдены")

    def body(self):
        origin = self.headers.get("Origin")
        if (origin and origin != f"http://{self.headers['Host']}") or self.headers.get("X-VideoStudio") != "local":
            raise PermissionError("Запрос должен исходить из панели VideoStudio")
        if self.headers.get_content_type() != "application/json":
            raise ValueError("Требуется JSON")
        size = int(self.headers.get("Content-Length", "0"))
        if not 0 < size <= MAX_REQUEST:
            raise ValueError("Размер запроса превышает допустимый размер файла")
        data = json.loads(self.rfile.read(size))
        if not isinstance(data, dict):
            raise ValueError("Требуется объект JSON")
        return data

    def post(self, path):
        data = self.body()
        if path == "/api/pages":
            return self.json(update_page(PROJECTS,data))
        if path == "/api/library":
            return self.json(change_library(self.server, data))
        if path == "/api/projects":
            with CONFIG_LOCK:
                orchestrator.CFG.update(fresh_config())
                if data.get("autostart"):
                    config = settings()
                    required = ["concept", "board", "edit"]
                    if data.get("mode") == "topic":
                        required.append("script")
                    if data.get("mode") in ("script", "topic"):
                        required.append("sound")
                    missing = [k for k in required if not config["ready"][k]]
                    if missing:
                        raise ValueError("Проверьте настройки Azure Foundry для ролей " + ", ".join(missing))
                    if not (config["speech_configured"] and config["region"]):
                        raise ValueError("Заполните регион и ключ Azure Speech в настройках.")
                result = create_project(data)
                if data.get("autostart"):
                    start_worker(self.server, project_root(result["id"]), "run", result["id"])
                return self.json(result, 201)
        if path == "/api/settings":
            SETTINGS_LOCK.parent.mkdir(exist_ok=True)
            with CONFIG_LOCK, FileLock(str(SETTINGS_LOCK), timeout=0):
                return self.json(update_settings(data))
        if match := re.fullmatch(r"/api/prompts/(\w+)", path):
            stage = match[1]
            content = data.get("content")
            if not isinstance(content, str) or not content.strip():
                raise ValueError("Промпт не может быть пустым")
            SETTINGS_LOCK.parent.mkdir(exist_ok=True)
            with CONFIG_LOCK, FileLock(str(SETTINGS_LOCK), timeout=0):
                if prompt_data(stage)["revision"] != data.get("revision"):
                    return self.json({"error": "Файл изменился. Загрузите текущую версию перед сохранением."}, 409)
                replace_text(PROMPT_FILES[stage], content)
                return self.json(prompt_data(stage))
        if match := re.fullmatch(rf"/api/projects/({ID})/actions", path):
            return self.project_action(project_root(match[1]), data)
        raise FileNotFoundError("Действие не найдено")

    def project_action(self, root, data):
        pid = root.name
        action = strings(data, "action")
        stage = strings(data, "stage") or "render"
        if stage not in STAGES:
            raise ValueError("Неизвестный этап")
        if action not in ("export", "cancel") and orchestrator.status(root)["brief"].get("profile") != "studio":
            raise ValueError("Это архивный монтаж. Создайте новый ролик по его сценарию.")
        if action == "run":
            resume = ["--resume"] if data.get("resume") else []
            start_worker(self.server, root, "run", pid, "--to", stage, *resume)
        elif action == "variant":
            if "restore" in data:
                if type(data["restore"]) is not int:
                    raise ValueError("Неверный номер варианта")
                cli("variant", pid, "--restore", str(data["restore"]))
            else:
                start_worker(self.server, root, "variant", pid)
        elif action in ("rerun", "export"):
            start_worker(self.server, root, action, pid, *([stage] if action == "rerun" else []))
        elif action == "title":
            cli("title", pid, "--", strings(data, "scene"), strings(data, "note"))
        elif action == "scene":
            start_worker(self.server, root, "scene", pid, "--", strings(data, "scene"), strings(data, "note"))
        elif action == "set-script":
            with tempfile.TemporaryDirectory() as folder:
                path = Path(folder) / "script.txt"
                path.write_text(strings(data, "script"), encoding="utf-8")
                cli("set-script", pid, str(path))
        elif action in ("approve", "cancel"):
            cli(action, pid, *([stage] if action == "approve" else []))
            if action=="approve" and data.get("continue") is True:
                start_worker(self.server, root, "run", pid)
        else:
            raise ValueError("Неизвестное действие")
        return self.json(project_data(self.server, root))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Локальная панель VideoStudio")
    parser.add_argument("--open",action="store_true",help="Открыть панель в браузере")
    parser.add_argument("--port", type=int, default=8771)
    args = parser.parse_args()
    try:
        server = StudioServer(args.port)
    except OSError:
        if not args.open:
            raise
        # A second click on the launcher should reopen the running studio.
        import http.client
        import webbrowser
        connection = http.client.HTTPConnection("127.0.0.1", args.port, timeout=2)
        try:
            connection.request("GET", "/api/prompts")
            response = connection.getresponse()
            if response.status != 200 or not any(
                    role.get("stage") == "motion_board" for role in json.loads(response.read(8192))):
                raise
        finally:
            connection.close()
        webbrowser.open(f"http://127.0.0.1:{args.port}/")
        sys.exit(0)
    if args.open:
        import webbrowser
        threading.Timer(.4, webbrowser.open, args=(f"http://127.0.0.1:{server.server_port}/",)).start()
    print(f"VideoStudio: http://127.0.0.1:{server.server_port}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
