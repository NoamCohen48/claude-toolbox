import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "server"))

from client import ToolError
from disk_changes import CHANGED, CREATED, DELETED, DiskChanges
from hub import Hub
from jdks import installed, runtimes
from java import check_package, folder_for, refuse_if_kotlin_uses
from profiles import Profile
from test_hub import Pipe


class JavaTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        subprocess.run(["git", "init", "-q", folder.name], check=True)
        self.sent = []
        self.client = SimpleNamespace(language="java", root=self.root,
                                      notify=lambda method, params: self.sent.append(params))

    def test_a_name_that_kotlin_uses_is_refused(self):
        (self.root / "A.kt").write_text("val a = Greeter()\n")
        refuse_if_kotlin_uses(self.client, ["Other"])
        with self.assertRaisesRegex(ToolError, "A.kt:1"):
            refuse_if_kotlin_uses(self.client, ["Greeter"])

    def test_a_new_package_folder_goes_again_when_the_move_fails(self):
        target = self.root / "a/b/C.java"
        with self.assertRaises(ToolError), folder_for(self.client, target):
            self.assertTrue(target.parent.is_dir())
            raise ToolError()
        self.assertFalse((self.root / "a").exists())
        self.assertEqual([change["uri"] for change in self.sent[0]["changes"]],
                         [(self.root / name).as_uri() for name in ("a", "a/b")])

    def test_a_file_whose_package_would_not_fit_cannot_move(self):
        check_package("package a.b;", Path("/x/a/b/C.java"))
        with self.assertRaises(ToolError):
            check_package("package a.b;", Path("/x/a/c/C.java"))

    def test_only_full_jdks_are_offered(self):
        for name, version, tool in (("a", "1.8.0_1", "javac"), ("b", "21.0.7", "javac"), ("jre", "17", "java")):
            (self.root / name / "bin").mkdir(parents=True)
            (self.root / name / "bin" / tool).touch()
            (self.root / name / "release").write_text(f'JAVA_VERSION="{version}"\n')
        with mock.patch.dict("os.environ", {"JAVA_HOME": ""}):
            found = runtimes(installed([(self.root, "*")]))
        self.assertEqual([jdk["name"] for jdk in found], ["JavaSE-1.8", "JavaSE-21"])

    def test_disk_changes_end_with_a_file_that_never_existed(self):
        for name in ("Edited.java", "Gone.java", "note.txt"):
            (self.root / name).write_text("1")
        disk = DiskChanges(self.root, (".java",))
        self.assertEqual(disk.batch(), [])
        (self.root / "Edited.java").write_text("22")
        (self.root / "note.txt").write_text("22")
        (self.root / "New.java").write_text("1")
        (self.root / "Gone.java").unlink()
        *events, end = disk.batch()
        self.assertEqual({(e["uri"].rsplit("/", 1)[-1], e["type"]) for e in events},
                         {("Edited.java", CHANGED), ("New.java", CREATED), ("Gone.java", DELETED)})
        self.assertEqual((end["uri"], end["type"]), (disk.awaited, DELETED))


class DiskHubTest(unittest.IsolatedAsyncioTestCase):
    async def test_lookups_wait_until_the_server_knows_what_changed(self):
        with tempfile.TemporaryDirectory() as folder:
            server = Pipe()
            hub = Hub(Profile(["x"], watched=(".java",)), Path(folder), server)
            client = hub.join(Pipe())
            hub.from_client(client, {"id": 0, "method": "initialize", "params": {}})
            hub.from_server({"id": 1, "result": {"capabilities": {}}})
            server.take()
            (Path(folder) / "A.java").write_text("1")
            hub.from_client(client, {"id": 5, "method": "find", "params": {}})
            [events] = server.take()
            self.assertEqual(events["method"], "workspace/didChangeWatchedFiles")
            end = events["params"]["changes"][-1]["uri"]
            hub.from_server({"method": "textDocument/publishDiagnostics",
                             "params": {"uri": end, "diagnostics": []}})
            self.assertEqual([m["method"] for m in server.take()], ["find"])


if __name__ == "__main__":
    unittest.main()
