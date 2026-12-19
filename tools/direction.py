"""Resolve one reproducible visual score for an approved Editorial cut."""

from hashlib import sha256
from random import Random

from filelock import FileLock

from studio import read, save


def next_theme(projects):
    """Rotate even for consecutive one-scene jobs. Store no script or project data."""
    path = projects / ".next-theme.json"
    with FileLock(projects / ".next-theme.lock", timeout=10):
        index = read(path) if path.exists() else 0
        save(path, (index + 1) % 3)
        return index


def direct(plan, project, take=0, theme=None):
    """Only presentation changes. Never reorder scenes, rewrite text or regenerate data."""
    seed = int.from_bytes(sha256(project.encode()).digest()[:8], "big")
    rng = Random(seed + take)
    family = ((seed if theme is None else theme) + take) % 3
    plan["direction"] = {
        "take": take,
        "name": ("Плакат", "Журнал", "Крупный план")[family],
        "theme": family,
    }
    seen = {}
    last = {}
    for index, row in enumerate(plan["scenes"]):
        kind = row["layout"]
        count = seen.get(kind, 0)
        seen[kind] = count + 1

        def select(key, choices, prior=None):
            pool = [v for v in choices if v != last.get(key)] or choices
            value = prior if prior in pool else rng.choice(pool)
            last[key] = value
            return value

        # Follow the opening art direction, then break up repeated layouts.
        group = (
            "stat" if kind == "stat" else "item" if kind in ("hero", "focus") else kind
        )
        order = select("layout:" + group, [0, 1, 2], family if not count else None)
        row["composition"] = order
        row["entrance"] = select(
            "entry",
            ["lift", "slide", "unfold"],
            ["lift", "slide", "unfold"][family] if not index else None,
        )
        row["accent"] = select("tone", ["#b6ef43", "#ff8a00", "#ff368b"])
        row["transition"] = (
            "none"
            if not index
            else select(
                "cut",
                ["iris", "wipe", "shutter", "push"],
                {"question": "iris", "receipt": "push", "steps": "shutter"}.get(kind),
            )
        )
        if kind == "stat":
            row["variant"] = order
        if kind == "question":
            # One clipped circle. Keep its perimeter away from both text zones.
            row["circle"] = {
                "x": 540,
                "y": 550 if order == 2 else 1190,
                "radius": [302, 330, 298][order],
                "stroke": 28,
            }
        if kind == "bars":
            row["columns"] = (family + count) % 2 == 1 and max(
                map(len, row["labels"])
            ) <= 14
        if kind == "steps":
            row["timeline"] = (family + count) % 2 == 0
        if kind == "cta":
            row["accent"] = "#b6ef43"
    return plan
