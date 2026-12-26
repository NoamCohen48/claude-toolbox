import fcntl
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "server"))

from cleanup import LONG_AGO, clean, note, notes_in


class CleanupTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.top = Path(folder.name).resolve()
        self.cache, self.sockets = self.top / "cache", self.top / "run"
        self.sockets.mkdir()

    def checkout(self, name, digit, exists=False, where="work"):
        root = self.top / where / name
        (root if exists else self.top / "work").mkdir(parents=True, exist_ok=True)
        workspace = self.top / "IntelliJServer/workspaces" / (digit * 32)
        index = workspace / "index/kotlin-server"
        index.mkdir(parents=True)
        (self.cache / name).mkdir(parents=True)
        note(self.cache, name, root, str(index))
        return root, workspace

    def test_only_what_belongs_to_a_missing_checkout_goes(self):
        gone, old = self.checkout("gone", "a")
        _, kept = self.checkout("here", "b", exists=True)
        self.assertEqual(clean(self.cache, self.sockets), [gone])
        self.assertFalse(old.exists() or (self.cache / "gone").exists())
        self.assertTrue(kept.exists() and (self.cache / "here").exists())
        self.assertEqual(clean(self.cache, self.sockets), [])

    def test_a_drive_that_may_be_disconnected_gets_a_month(self):
        root, workspace = self.checkout("x", "a", where="drive")
        self.assertEqual(clean(self.cache, self.sockets), [])
        [file] = notes_in(self.cache).glob("*.json")
        os.utime(file, (0, file.stat().st_mtime - LONG_AGO - 1))
        self.assertEqual(clean(self.cache, self.sockets), [root])

    def test_a_running_server_keeps_its_index(self):
        _, workspace = self.checkout("x", "a")
        with open(self.sockets / "x.running", "w") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            self.assertEqual(clean(self.cache, self.sockets), [])
        self.assertTrue(workspace.exists())

    def test_a_folder_that_is_no_index_is_never_removed(self):
        precious = self.top / "precious/a/b"
        precious.mkdir(parents=True)
        (self.top / "work").mkdir()
        note(self.cache, "x", self.top / "work/gone", str(precious))
        clean(self.cache, self.sockets)
        self.assertTrue(precious.exists())


if __name__ == "__main__":
    unittest.main()
