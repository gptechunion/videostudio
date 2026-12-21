import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch, Mock

import orchestrator
import web_app
from jobs import lock
from studio import save


class LibraryActionsTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        for module in (web_app, orchestrator):
            self.enterContext(patch.object(module, "PROJECTS", self.root))
        self.server = web_app.StudioServer(0)
        self.addCleanup(self.server.server_close)
        self.ids = []
        for index, status in enumerate(("complete", "ready", "failed", "cancelled", "awaiting_approval", "interrupted", "complete")):
            pid = str(index) * 32
            self.ids.append(pid)
            project = self.root / pid
            project.mkdir()
            save(project / "state.json", dict(id=pid, status=status, usage={}, done={}, active=[], approved={},
                brief=dict(mode="script", review=[], title="Видео " + str(index), profile="studio" if index else "editorial")))
            (project / "source.txt").write_text("original", encoding="utf8")

    def change(self, action, ids, **options):
        return web_app.change_library(self.server, dict(action=action, ids=ids, **options))

    def test_restore_and_purge(self):
        movie = self.root / "copy.mp4"
        movie.write_bytes(b"movie")
        self.assertEqual(self.change("trash", self.ids)["changed"], self.ids)
        self.assertFalse(web_app.cli("list"))
        self.assertEqual({p["id"] for p in web_app.trash_entries()}, set(self.ids))
        self.assertEqual(self.change("restore", self.ids[:1])["changed"], self.ids[:1])
        self.assertEqual(web_app.cli("list")[0]["status"], "complete")
        with self.assertRaises(ValueError):
            self.change("purge", self.ids)
        self.assertEqual(self.change("purge", self.ids, permanent=True)["skipped"], self.ids[:1])
        self.assertEqual((self.root / self.ids[0] / "source.txt").read_text(), "original")
        self.assertFalse((self.root / self.ids[1]).exists())
        self.assertFalse(web_app.trash_entries())
        self.assertEqual(movie.read_bytes(), b"movie")

    def test_busy_invalid_and_duplicate(self):
        a, b, c = self.ids[:3]
        with self.assertRaises(ValueError):
            self.change("trash", [a, "../outside"])
        self.server.processes[b] = Mock()
        self.server.processes[b].poll.return_value = None
        with lock(self.root / a):
            result = self.change("trash", [a, b, c, c])
        self.assertEqual(result, dict(changed=[c], skipped=[a, b]))
        self.assertEqual(self.change("trash", [c])["skipped"], [c])
        self.assertEqual(self.change("restore", [c])["changed"], [c])
