import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "server"))

import tool
from client import ToolError
from known import knows, refuse_if_unknown


class KnownTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        self.open, self.asked = set(), []
        self.client = SimpleNamespace(language="kotlin", root=self.root, known={},
                                      notify=self.notify, call=self.call,
                                      open=lambda path: None)

    def notify(self, method, params):
        change = self.open.add if method == "textDocument/didOpen" else self.open.remove
        change(params["textDocument"]["uri"])

    def call(self, method, params):
        uri = params["textDocument"]["uri"]
        self.assertIn(uri, self.open)
        self.asked.append(uri)
        return {"items": [{"message": "mismatch"}] if "/src/" in uri else []}

    def test_a_folder_is_asked_about_once_and_nothing_stays_open(self):
        self.assertTrue(knows(self.client, self.root / "src/A.kt"))
        self.assertTrue(knows(self.client, self.root / "src/B.kt"))
        self.assertEqual(len(self.asked), 1)
        self.assertEqual(self.open, set())
        self.assertEqual(list(self.root.iterdir()), [])

    def test_an_unknown_file_is_refused(self):
        refuse_if_unknown(self.client, self.root / "src/A.kt")
        with self.assertRaisesRegex(ToolError, "Nothing was changed"):
            refuse_if_unknown(self.client, self.root / "tools/A.kt")

    def test_java_lists_its_folders(self):
        self.client.language = "java"
        self.client.call = lambda method, params: {"data": [{"path": str(self.root / "src/main/java")}]}
        self.assertTrue(knows(self.client, self.root / "src/main/java/a/b/A.java"))
        self.assertFalse(knows(self.client, self.root / "tools/A.java"))
        self.client.known.clear()
        self.client.call = lambda method, params: {"data": []}
        self.assertFalse(knows(self.client, self.root / "src/main/java/A.java"))

    def test_other_languages_are_not_asked(self):
        self.client.language = "python"
        self.assertTrue(knows(self.client, self.root / "tools/A.py"))
        self.assertEqual(self.asked, [])

    def test_diagnostics_name_what_was_not_checked(self):
        files = [self.root / name for name in ("src/A.kt", "build.gradle.kts")]
        for file in files:
            file.parent.mkdir(exist_ok=True)
            file.touch()
        with mock.patch.object(tool, "client_among", return_value=self.client), \
                mock.patch.object(tool, "diagnostics", return_value=[]):
            report = tool.check({"files": list(map(str, files))})
        self.assertIn("0 problem(s) in 1 file(s) checked.", report)
        self.assertRegex(report, "Not checked.*build.gradle.kts")
