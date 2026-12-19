"""Shared paths and crash-safe file operations for a single studio checkout."""
import json
import os
import tempfile
import time
from pathlib import Path

import yaml
from dotenv import dotenv_values

ROOT = Path(__file__).resolve().parent
STYLE = ROOT / "style-library" / "namo-motion-studio"
PROJECTS = ROOT / "projects"
CFG = yaml.safe_load((ROOT / "config.yaml").read_text("utf-8"))
TOKENS = json.loads((STYLE / "design-system.json").read_text("utf-8"))
# Deliberately ignore ambient provider keys from other applications.
ENV = dotenv_values(ROOT / ".env", interpolate=False)


def read(path):
    return json.loads(path.read_text("utf-8-sig"))


def save(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", dir=path.parent, encoding="utf-8", delete=False) as f:
        json.dump(value, f, ensure_ascii=False, indent=2, allow_nan=False)
        f.flush()
        os.fsync(f.fileno())
    # On Windows a reader (another stage thread, the web console, an antivirus scan) briefly locks the target:
    # os.replace then fails with "access denied". Wait it out instead of failing the whole run.
    for attempt in range(20):
        try:
            os.replace(f.name, path)
            return
        except PermissionError:
            if attempt == 19:
                os.unlink(f.name)
                raise
            time.sleep(0.05 * (attempt + 1))


def required(name):
    value = ENV.get(name)
    if not value:
        raise ValueError(f"Заполните {name} в .env видеостудии")
    return value


def prompt_path(role):
    matches = list((ROOT / "agents").glob(f"[0-9][0-9]-{role}.md"))
    if len(matches) != 1:
        raise ValueError(f"Для роли {role} нужен один файл NN-{role}.md")
    return matches[0]


def prompt(role):
    return prompt_path(role).read_text("utf-8")
