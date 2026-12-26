"""Run with: python3 -m unittest discover lsp-assist/tests"""
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "server"))

from client import ToolError
from edits import ask_for_edit, edited, plan


def change(line, start, end, text):
    return {"range": {"start": {"line": line, "character": start},
                      "end": {"line": line, "character": end}}, "newText": text}


class EditedTest(unittest.TestCase):
    def test_columns_count_utf16_and_line_endings_are_kept(self):
        self.assertEqual(edited("a\r\n'é😀' foo\r\n", [change(1, 6, 9, "bar")]), "a\r\n'é😀' bar\r\n")

    def test_a_form_feed_is_not_a_line_end(self):
        self.assertEqual(edited("a\fb\nfoo", [change(1, 0, 3, "bar")]), "a\fb\nbar")

    def test_inserts_at_one_place_keep_their_order(self):
        self.assertEqual(edited("x", [change(0, 0, 0, "1"), change(0, 0, 0, "2")]), "12x")

    def test_overlapping_edits_are_refused(self):
        with self.assertRaises(ToolError):
            edited("abcdef", [change(0, 0, 3, ""), change(0, 2, 4, "")])


class PlanTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        subprocess.run(["git", "init", "-q"], cwd=self.root, check=True)
        self.a, self.b = self.root / "a.x", self.root / "b.x"
        self.a.write_text("foo")
        self.b.write_text("foo")

    def edit(self, *paths, new="bar"):
        return {"changes": {path.as_uri(): [change(0, 0, 3, new)] for path in paths}}

    def test_every_file_is_edited(self):
        plan(self.root, self.edit(self.a, self.b)).apply()
        self.assertEqual((self.a.read_text(), self.b.read_text()), ("bar", "bar"))

    def test_a_file_that_changed_since_stops_all_of_it(self):
        planned = plan(self.root, self.edit(self.a, self.b))
        self.b.write_text("other")
        with self.assertRaises(ToolError):
            planned.apply()
        self.assertEqual(self.a.read_text(), "foo")

    def test_files_outside_the_project_are_refused(self):
        (self.root / "inner").mkdir()
        with self.assertRaises(ToolError):
            plan(self.root / "inner", self.edit(self.a))

    def test_generated_files_are_skipped(self):
        (self.root / ".gitignore").write_text("b.x")
        planned = plan(self.root, self.edit(self.a, self.b))
        self.assertEqual((list(planned.texts), planned.skipped), ([self.a], [self.b]))

    def test_a_rename_with_an_edit_can_be_undone(self):
        new = self.root / "sub/c.x"
        planned = plan(self.root, {"documentChanges": [
            {"kind": "rename", "oldUri": self.a.as_uri(), "newUri": new.as_uri()},
            {"textDocument": {"uri": new.as_uri()}, "edits": [change(0, 0, 3, "bar")]},
        ]})
        planned.apply()
        self.assertEqual((new.read_text(), self.a.exists()), ("bar", False))
        planned.undo(planned.moves)
        self.assertEqual((self.a.read_text(), new.exists()), ("foo", False))

    def test_the_server_is_given_a_file_before_its_edit_is_trusted(self):
        class Client:
            language_ids = {".x": "x"}
            texts = {}

            def open(self, path):
                self.texts[path] = path.read_text()

        client = Client()
        answers = [self.edit(self.a, new="stale"), self.edit(self.a, new="right")]
        edit = ask_for_edit(client, lambda: answers.pop(0))
        self.assertEqual(edit, self.edit(self.a, new="right"))


if __name__ == "__main__":
    unittest.main()
