import tempfile
import unittest
from pathlib import Path

from tools.library import collect, filename


class LibraryTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.workspace = Path(temp.name) / "Студия"
        self.root = Path(temp.name) / "projects" / "one"
        self.root.mkdir(parents=True)
        self.source = self.root / "video.mp4"
        self.source.write_bytes(b"first")
        self.state = dict(status="complete", approved={"script": "ok"},
                          brief=dict(review=["script"], profile="studio", title="Почему кофе? Ещё один вопрос."),
                          done=dict(script=dict(version="ok"), render=dict(version="v1")),
                          artifacts={"video.mp4": str(self.source)})

    def test_replace_only_owned_files(self):
        path = collect(self.root, self.state, self.workspace)
        self.assertEqual(path, self.workspace / "Готовые видео" / "Почему кофе.mp4")
        self.source.write_bytes(b"new")
        self.state["done"]["render"]["version"] = "v2"
        self.assertEqual(collect(self.root, self.state, self.workspace), path)
        self.assertEqual(path.read_bytes(), b"new")
        path.write_bytes(b"personal")
        other = collect(self.root, self.state, self.workspace)
        self.assertNotEqual(other, path)
        self.assertEqual(path.read_bytes(), b"personal")
        self.assertEqual(other.read_bytes(), b"new")
        self.assertEqual(collect(self.root, self.state, self.workspace), other)

    def test_only_approved_final(self):
        self.state["approved"].clear()
        with self.assertRaises(ValueError):
            collect(self.root, self.state, self.workspace)
        self.assertFalse(self.workspace.exists())

    def test_safe_archive_name(self):
        self.state["brief"]["profile"] = "editorial"
        path = collect(self.root, self.state, self.workspace, "../../A: <B>")
        self.assertEqual(path.parent, self.workspace / "Архив")
        self.assertEqual(filename("CON"), "Видео")
        self.assertEqual(filename("Тема: ролик. Подробности"), "Ролик")
