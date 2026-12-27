import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "server"))

import refactor
from client import ToolError
from edits import Plan


class CarryOutTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        self.old, self.new = self.root / "Old.kt", self.root / "New.kt"
        self.old.write_text("class Old")
        self.client = SimpleNamespace(root=self.root, texts={self.old: "class Old"}, written=lambda *_: None)
        self.change = Plan(self.root)
        self.change.before[self.old] = "class Old"
        self.change.texts[self.new] = "class New"
        self.change.moves.append((self.old, self.new))

    def rename(self, *answers):
        item = {"message": "declared twice", "range": {"start": {"line": 0, "character": 0}}}
        found = [{(str(self.new), "None", "declared twice"): (self.new, item)} if bad else {} for bad in answers]
        with mock.patch.object(refactor, "errors", side_effect=found), mock.patch.object(refactor.time, "sleep"):
            return refactor.carry_out(self.client, self.change, "Renamed", keep_errors=False)

    def test_an_error_that_goes_once_the_server_saw_the_move_is_ignored(self):
        self.assertIn("no new errors", self.rename(False, True, False))
        self.assertTrue(self.new.exists())

    def test_an_error_that_stays_undoes_the_move(self):
        with mock.patch.object(refactor, "SETTLE_LIMIT", -1), self.assertRaisesRegex(ToolError, "declared twice"):
            self.rename(False, True)
        self.assertEqual(self.old.read_text(), "class Old")
