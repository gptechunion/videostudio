"""One writer per project; status, versions and quotas survive worker restarts."""
import hashlib
import json
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from filelock import FileLock

from pipeline import Production
from tools.editorial import Editorial
from tools.narrated import Narrated
from studio import CFG, ROOT, STYLE, prompt_path, read, save

STAGES = ("script", "concept", "sound", "voice", "board", "edit", "render")


def dependencies(mode, editorial=False):
    if editorial:
        return {"script": (), "concept": ("script",), "board": ("script","concept"),
                "edit": ("board",), "render": ("edit",)}
    graph = {"script": (), "concept": ("script",), "sound": ("script",), "voice": ("sound",),
             "board": ("script", "concept", "voice"), "edit": ("board", "voice"), "render": ("edit", "voice")}
    if mode == "audio":
        del graph["sound"]
        graph["voice"] = ("script",)
    return graph


def lock(root):
    return FileLock(str(root / "worker.lock"), timeout=0)


def invalidate(state, stage, graph):
    stale = {stage}
    for name, deps in graph.items():
        if stale.intersection(deps):
            stale.add(name)
    if "edit" in stale:
        state.pop("takes_edit", None)
        state.pop("takes", None)
        state["brief"].pop("take", None)
    if "board" in stale:
        state["brief"].pop("title_overrides", None)
    for name in stale:
        state["done"].pop(name, None)
        state.get("approved", {}).pop(name, None)
    state["status"] = "ready"
    state.pop("error", None)


class Paused(Exception):
    pass


class Job:
    def __init__(self, root):
        self.root = root
        self.state = read(root / "state.json")
        self.brief = self.state["brief"]
        self.narrated = self.brief.get("profile") == "studio"
        self.editorial = self.narrated or self.brief.get("profile") == "editorial"
        self.production = Narrated if self.narrated else Editorial if self.editorial else Production
        self.graph = dependencies(self.brief["mode"], self.editorial and not self.narrated)
        self.mutex = threading.RLock()

    def commit(self):
        save(self.root / "state.json", self.state)

    def cancelled(self):
        if (self.root / "cancel").exists():
            raise InterruptedError("Задача остановлена")

    def usage(self, name, amount):
        with self.mutex:
            self.cancelled()
            totals = self.state.setdefault("usage", {})
            if name == "tokens":
                for k in ("prompt_tokens", "completion_tokens"):
                    totals[k] = totals.get(k, 0) + amount.get(k, 0)
            else:
                total = totals.get(name, 0) + amount
                totals[name] = total
            self.commit()

    def fingerprint(self, stage):
        import inspect
        # Only the stage's own method (and the shared model call) counts, so editing one stage keeps the others.
        def source(fn):
            try:
                return inspect.getsource(fn)
            except (TypeError, OSError):
                return repr(fn)
        # The shared model call only retries and repairs answers; changing it must not discard approved results.
        code = [source(getattr(self.production, stage))]
        files = [ROOT / "tools/validation.py"]
        if stage in ("script", "board", "edit"):
            files.append(ROOT / "tools/script_text.py")
        if not self.editorial and stage in ("board", "render"):
            files.append(ROOT / "tools/headings.py")
        # Block checks only accept or reject an answer; timing and continuity run at render.
        # So fixing tools/blocks.py re-renders the accepted design instead of asking the editor model again.
        if stage == "render":
            files.append(ROOT / "tools/blocks.py")
        if stage == "script" and self.brief.get("input"):
            files.append(self.root / self.brief["input"])
        if stage == "concept" and self.brief.get("visual_reference"):
            files.append(self.root / self.brief["visual_reference"])
        if stage == "render":
            files += sorted((ROOT / "renderer/src").glob("*")) + [ROOT / "renderer/render.mjs",
                      ROOT / "tools/render.py", ROOT / "renderer/package-lock.json"]
        if stage in ("script", "voice"):
            files.append(ROOT / "providers/azure_speech.py")
        if stage in ("concept", "board", "edit", "render"):
            files += ([STYLE/"EDITORIAL.md"] if self.editorial else
                      sorted(p for p in STYLE.glob("*") if p.name!="EDITORIAL.md"))
        if stage in ("voice", "board", "sound"):
            files.append(ROOT / "tools/audio_analysis.py")
        if stage == "sound":
            files.extend([ROOT / "tools/spoken_amounts.py", ROOT / "tools/speech_review.py",
                          ROOT / "tools/ru_numbers.py", ROOT / "schemas/pronunciation.json",
                          prompt_path("pronunciation")])
        from pipeline import ROLES
        from studio import ENV
        identity = []
        if stage == "render" and not self.editorial:
            identity.extend([self.brief.get("title_overrides"), CFG["render"].get("exact_amounts", True)])
        uses_model = stage in ROLES and not (
            (stage == "script" and self.brief["mode"] != "topic") or
            (stage == "sound" and self.brief["mode"] == "ssml"))
        role = stage
        if self.editorial:
            identity.extend([self.brief["fps"], self.brief["planner"], self.brief["photos"]])
            if stage in ("concept","board","edit"):
                role = "motion_" + stage
                files.append(ROOT / "tools/editorial.py")
            if stage == "edit":
                identity.extend([self.brief.get("cta"),self.brief["soundtrack"]])
            if stage == "render":
                identity.extend([self.brief.get("take", 0), self.brief.get("theme")])
                files += [ROOT/"tools/direction.py", ROOT/"tools/score.py", *sorted(self.root.glob("photo-*.png"))]
            uses_model = uses_model and self.brief["planner"] == "foundry"
        if self.narrated:
            if stage in ("concept", "board", "edit"):
                files.extend([ROOT / "tools/product_art.py", ROOT / "tools/headings.py", ROOT / "tools/motion.py"])
                identity.append(ENV.get("VS_IMAGE_DEPLOYMENT"))
            if stage == "board":
                files.extend(sorted((ROOT / "style-library/products").glob("*.png")))
                files.append(ROOT / "providers/azure_images.py")
            if stage == "board":
                from tools.narrated import screen_rows, spoken_beats, validate_titles
                code.extend([source(spoken_beats), source(screen_rows), source(validate_titles)])
                files.append(ROOT / "tools/spoken_amounts.py")
            if stage == "edit":
                from tools.narrated import clean_copy, fit_layouts
                code.extend([source(clean_copy), source(fit_layouts)])
            if stage == "render":
                if "design" in self.brief:
                    identity.append(self.brief["design"])
                from tools.narrated import number_list, subscription_outro
                code.extend([source(number_list), source(subscription_outro)])
                files.extend([ROOT / "tools/soundtrack.py", ROOT / "tools/motion.py", ROOT / "tools/shot_review.py"])
                identity.extend([self.brief.get("title_overrides"), CFG["render"].get("music_below_voice_db")])
        if uses_model:
            cfg = {**CFG["foundry"], **CFG["foundry"]["roles"].get(stage, {})}
            identity.extend([cfg.get("deployment") or ENV.get(cfg["deployment_env"]), ENV.get(cfg["base_url_env"])])
            if self.editorial:
                identity.append(cfg.get("temperature"))
            files.append(prompt_path(ROLES[role]))
            files += [ROOT / "schemas" / (role + ".json"), ROOT / "providers/azure_foundry.py"]
        if stage == "sound" and self.brief["mode"] != "ssml":
            identity.append(CFG["voices"][self.brief["language"]])
            if voice := self.brief.get("design", {}).get("voice"):
                identity.append(voice)
            if self.brief.get("say_sum_once"):
                identity.append("say_sum_once")
        if (stage, self.brief["mode"]) in (("sound", "ssml"), ("voice", "audio")):
            identity.append(CFG["voices"][self.brief["language"]]["intro_ms"])
        if stage in ("board", "edit") and self.brief.get("direction"):
            identity.append(self.brief["direction"])
        if stage == "edit" and self.brief.get("edit_direction"):
            identity.append(["editor", self.brief["edit_direction"]])
        digest = hashlib.sha256(json.dumps([identity, code]).encode())
        for path in files:
            with path.open("rb") as f:
                digest.update(hashlib.file_digest(f, "sha256").digest())
        return digest.hexdigest()

    def stage(self, name):
        self.cancelled()
        if name == "render":
            (self.root/"sources.zip").unlink(missing_ok=True)
        begin = time.monotonic()
        version = name + "-" + uuid.uuid4().hex
        dest = self.root / "versions" / version
        dest.mkdir(parents=True)
        with self.mutex:
            inputs = {k: self.root / "versions" / self.state["done"][k]["version"] for k in self.graph[name]}
            self.state["active"].append(name)
            self.commit()
        try:
            production = self.production(self.root, self.brief, inputs, self.usage, self.cancelled)
            fingerprint = self.fingerprint(name)
            getattr(production, name)(dest)
            self.cancelled()
            with self.mutex:
                self.state["done"][name] = {"version": version, "fingerprint": fingerprint,
                    "files": [p.name for p in dest.iterdir() if p.is_file()],
                    "seconds": round(time.monotonic() - begin, 2)}
        except Exception as exc:
            with self.mutex:
                self.state.setdefault("failures", []).append({"stage": name, "attempt": version,
                    "seconds": round(time.monotonic() - begin, 2), "error": str(exc)})
            raise
        finally:
            with self.mutex:
                self.state["active"].remove(name)
                self.commit()

    def variant(self, restore=None):
        """Render a fresh take against the saved edit, without running any model."""
        state = self.state
        if not self.editorial or state["status"] != "complete" or "render" not in state["done"]:
            raise ValueError("Нужен готовый ролик Editorial")
        edit = state["done"]["edit"]["version"]
        if state.get("takes_edit") != edit:
            state.update(takes_edit=edit, takes={})
        current = self.brief.get("take", 0)
        takes = state["takes"]
        takes[str(current)] = state["done"]["render"]
        if restore is not None:
            entry = takes.get(str(restore))
            if not entry or not all((self.root / "versions" / entry["version"] / f).is_file()
                                    for f in entry["files"]):
                raise ValueError("Вариант недоступен")
            (self.root / "sources.zip").unlink(missing_ok=True)
            self.brief["take"] = restore
            state["done"]["render"] = entry
            state.pop("error", None)
            if "render" in self.brief["review"]:
                state["approved"]["render"] = entry["version"]
            self.commit()
            return
        self.cancelled()
        self.brief["take"] = max(map(int, takes)) + 1
        state.update(status="running", active=[])
        state.pop("error", None)
        self.commit()
        try:
            self.stage("render")
            takes[str(self.brief["take"])] = state["done"]["render"]
            if "render" in self.brief["review"]:
                state["status"] = "awaiting_approval"
            else:
                state["status"] = "complete"
        except Exception as exc:
            self.brief["take"] = current
            state["done"]["render"] = takes[str(current)]
            state.update(status="complete", error=str(exc))
            (self.root / "cancel").unlink(missing_ok=True)
            raise
        finally:
            self.commit()

    def run(self, target, resume=False):
        if target not in self.graph:
            raise ValueError(f"Этап {target} пропущен для этого входа")
        if resume:
            (self.root / "cancel").unlink(missing_ok=True)
        self.state.update(status="running", active=[])
        self.state.pop("error", None)
        self.commit()
        try:
            self.cancelled()
            for name in self.graph:
                entry = self.state["done"].get(name)
                if entry and (entry["fingerprint"] != self.fingerprint(name) or not all(
                        (self.root / "versions" / entry["version"] / f).is_file() for f in entry["files"])):
                    invalidate(self.state, name, self.graph)
            self.state["status"] = "running"
            self.commit()
            needed = {target}
            for name in reversed(self.graph):
                if name in needed:
                    needed.update(self.graph[name])
            with ThreadPoolExecutor(max_workers=2) as pool:
                while needed.difference(self.state["done"]):
                    self.cancelled()
                    ready = [n for n, deps in self.graph.items() if n in needed and n not in self.state["done"]
                             and all(d in self.state["done"] for d in deps)]
                    allowed = [n for n in ready if all(self.approved(d) for d in self.graph[n])]
                    if not allowed:
                        raise Paused
                    futures = [pool.submit(self.stage, n) for n in allowed]
                    for future in futures:
                        future.result()
            self.state["status"] = ("awaiting_approval" if not self.approved(target) else
                                    "complete" if target == "render" else "ready")
        except Paused:
            self.state["status"] = "awaiting_approval"
        except InterruptedError:
            self.state["status"] = "cancelled"
        except Exception as exc:
            self.state.update(status="failed", error=str(exc))
            raise
        finally:
            self.commit()

    def approved(self, name):
        return name not in self.brief["review"] or self.state["approved"].get(name) == self.state["done"][name]["version"]
