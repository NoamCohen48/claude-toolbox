import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "server"))

import unseen
from client import ToolError


class UnseenTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        subprocess.run(["git", "init", "-q", folder.name], check=True)
        for name, text in {"src/A.kt": "class Store { val id = 1 }", "src/B.kt": "val b = Store()",
                           "tools/C.kt": "val c = Store()", "build.gradle.kts": 'id("x")'}.items():
            (self.root / name).parent.mkdir(exist_ok=True)
            (self.root / name).write_text(text + "\n")
        self.client = SimpleNamespace(language="kotlin", root=self.root)
        patch = mock.patch.object(unseen, "knows", lambda client, path: path.parent.name == "src")
        patch.start()
        self.addCleanup(patch.stop)

    def test_only_files_the_server_does_not_know_are_listed(self):
        text = unseen.warning(self.client, "Store")
        self.assertIn("tools/C.kt:1:val c = Store()", text)
        self.assertNotIn("src/", text)
        self.assertEqual(unseen.warning(self.client, "b"), "")

    def test_a_symbol_they_may_use_is_not_deleted(self):
        with self.assertRaisesRegex(ToolError, "tools/C.kt:1"):
            unseen.refuse_if_unknown_uses(self.client, "Store", ["Store", "id"])

    def test_a_member_named_like_something_in_a_build_script_can_go(self):
        unseen.refuse_if_unknown_uses(self.client, "Other", ["Other", "id"])

    def test_kotlin_is_always_unknown_to_java(self):
        self.client.language = "java"
        self.assertIn("src/B.kt:1:val b = Store()", unseen.warning(self.client, "Store"))

    def test_folders_left_unchecked_are_mentioned(self):
        with mock.patch.object(unseen, "MAX_FOLDERS", 1):
            self.assertIn("1 more folder(s)", unseen.warning(self.client, "Store"))

    def test_the_name_at_a_position(self):
        self.assertEqual(unseen.name_at(self.root / "src/A.kt", 1, 7), "Store")
        self.assertEqual(unseen.name_at(self.root / "src/A.kt", 1, 19), "id")
        self.assertEqual(unseen.name_at(self.root / "src/A.kt", 9, 1), "")
