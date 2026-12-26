"""Run with: python3 -m unittest discover lsp-assist/tests"""
import asyncio
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "server"))

from hub import Hub
from join import project_root
from profiles import PROFILES, Profile

READY = {"method": "ready"}


class Pipe:
    def __init__(self):
        self.messages = []

    def is_closing(self):
        return False

    def write(self, data):
        self.messages.append(json.loads(data.split(b"\r\n\r\n", 1)[1]))

    def take(self):
        taken, self.messages = self.messages, []
        return taken


class HubTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.file = Path(folder.name) / "a.x"
        self.file.write_text("one")
        self.uri = self.file.as_uri()
        self.server = Pipe()
        profile = Profile(["x"], ready=lambda m: True if m.get("method") == "ready" else None)
        self.hub = Hub(profile, Path(folder.name), self.server)
        self.a, self.b = (self.hub.join(Pipe()) for _ in "ab")

    def ask(self, client, id, method="find"):
        self.hub.from_client(client, {"id": id, "method": method, "params": {}})

    def open(self, client, text="one"):
        self.hub.from_client(client, {"method": "textDocument/didOpen", "params": {
            "textDocument": {"uri": self.uri, "languageId": "x", "version": 1, "text": text}}})

    def start(self):
        self.ask(self.a, 0, "initialize")
        self.hub.from_server({"id": 1, "result": {"capabilities": {}}})
        self.ask(self.b, 0, "initialize")
        self.hub.from_server(READY)
        for pipe in (self.server, self.a.writer, self.b.writer):
            pipe.take()

    def methods(self):
        return [m.get("method") for m in self.server.take()]

    async def test_the_server_is_initialized_once(self):
        self.ask(self.a, 7, "initialize")
        self.ask(self.b, 8, "initialize")
        self.assertEqual(self.methods(), ["initialize"])
        self.hub.from_server({"id": 1, "result": {"capabilities": {}}})
        self.assertEqual(self.a.writer.take()[0]["id"], 7)
        self.assertEqual(self.b.writer.take()[0]["result"], {"capabilities": {}})

    async def test_a_failed_index_copy_replays_initialization_to_a_new_server(self):
        class Gradle:
            index = None

            def options(self):
                return {"projects": [{"type": "json", "path": "file:///workspace.json"}],
                        "fromWorkspace": "file:///source"}

        self.hub.gradle = Gradle()
        self.ask(self.a, 7, "initialize")
        first, = self.server.take()
        self.assertIn("fromWorkspace", first["params"]["initializationOptions"])
        self.open(self.a)
        replacement = Pipe()
        self.hub.restart_without_index_copy(replacement)
        retry, = replacement.take()
        self.assertNotIn("fromWorkspace", retry["params"]["initializationOptions"])
        self.assertIn("projects", retry["params"]["initializationOptions"])
        self.hub.from_server({"id": retry["id"], "result": {"capabilities": {}}})
        self.assertEqual(self.a.writer.take()[0]["id"], 7)
        self.assertEqual([m["method"] for m in replacement.take()],
                         ["initialized", "textDocument/didOpen"])

    async def test_a_first_client_that_leaves_does_not_block_the_next(self):
        self.ask(self.a, 7, "initialize")
        self.hub.leave(self.a)
        self.hub.from_server({"id": 1, "result": {"capabilities": {}}})
        self.ask(self.b, 8, "initialize")
        self.assertEqual(self.b.writer.take()[0]["result"], {"capabilities": {}})

    async def test_answers_reach_the_client_that_asked(self):
        self.start()
        self.ask(self.a, 5)
        self.ask(self.b, 5)
        first, second = [m["id"] for m in self.server.take()]
        self.hub.from_server({"id": second, "result": "for b"})
        self.hub.from_server({"id": first, "result": "for a"})
        self.assertEqual(self.a.writer.take(), [{"jsonrpc": "2.0", "id": 5, "result": "for a"}])
        self.assertEqual(self.b.writer.take(), [{"jsonrpc": "2.0", "id": 5, "result": "for b"}])

    async def test_lookups_wait_until_the_project_is_loaded(self):
        self.ask(self.a, 0, "initialize")
        self.hub.from_server({"id": 1, "result": {}})
        self.server.take()
        self.ask(self.a, 1)
        self.open(self.a)
        self.assertEqual(self.methods(), ["textDocument/didOpen"])
        self.ask(self.a, 2, "textDocument/documentSymbol")  # needs only the file
        self.assertEqual(self.methods(), ["textDocument/documentSymbol"])
        self.hub.from_server(READY)
        self.assertEqual(self.methods(), ["find"])

    async def test_a_lookup_held_too_long_is_refused(self):
        self.ask(self.a, 1)
        self.hub.give_up(self.hub.held[0])
        self.assertIn("still loading", self.a.writer.take()[0]["error"]["message"])

    async def test_a_file_stays_open_until_its_last_client_closes_it(self):
        self.start()
        self.open(self.a)
        self.open(self.b, "two")
        self.assertEqual(self.methods(), ["textDocument/didOpen", "textDocument/didChange"])
        self.hub.leave(self.a)
        self.assertEqual(self.methods(), [])
        self.hub.leave(self.b)
        self.assertEqual(self.methods(), ["textDocument/didClose"])

    async def test_changes_made_on_disk_are_sent_before_a_lookup(self):
        self.start()
        self.open(self.a)
        self.server.take()
        self.file.write_text("changed")
        self.ask(self.a, 1)
        change, lookup = self.server.take()
        self.assertEqual(change["params"]["contentChanges"], [{"text": "changed"}])
        self.assertEqual(lookup["method"], "find")

    async def test_a_file_that_disappears_and_returns_is_reopened(self):
        self.start()
        self.open(self.a)
        self.file.unlink()
        self.ask(self.a, 1)
        self.assertEqual(self.methods(), ["textDocument/didOpen", "textDocument/didClose", "find"])
        self.file.write_text("back")
        self.ask(self.a, 2)
        self.assertEqual(self.methods(), ["textDocument/didOpen", "find"])

    async def test_a_lookup_that_met_an_edit_is_repeated(self):
        self.start()
        self.ask(self.a, 1)
        sent = self.server.take()[0]
        self.hub.from_server({"id": sent["id"], "error": {"code": -32801, "message": "modified"}})
        await asyncio.sleep(0.4)
        self.hub.from_server({"id": self.server.take()[0]["id"], "result": "ok"})
        self.assertEqual([m["result"] for m in self.a.writer.take()], ["ok"])

    async def test_a_commands_edit_goes_to_the_client_that_ran_it(self):
        self.start()
        self.ask(self.b, 1, "workspace/executeCommand")
        self.server.take()
        self.hub.from_server({"id": 9, "method": "workspace/applyEdit", "params": {"edit": "e"}})
        self.assertEqual(self.server.take()[0]["result"], {"applied": True})
        self.assertEqual(self.b.writer.take()[0]["params"], {"edit": "e"})
        self.assertEqual(self.a.writer.take(), [])

    async def test_diagnostics_go_to_clients_with_the_file_open(self):
        self.start()
        self.open(self.a)
        self.hub.from_server({"method": "textDocument/publishDiagnostics",
                              "params": {"uri": self.uri, "version": 9, "diagnostics": [1]}})
        self.assertEqual(self.a.writer.take()[0]["params"], {"uri": self.uri, "diagnostics": [1]})
        self.assertEqual(self.b.writer.take(), [])
        self.open(self.b)
        self.assertEqual(self.b.writer.take()[0]["params"]["diagnostics"], [1])


class SettingsTest(unittest.TestCase):
    def test_python_uses_the_projects_environment(self):
        with tempfile.TemporaryDirectory() as name:
            settings = PROFILES["python"].settings
            self.assertEqual(settings(Path(name)), {})
            python = Path(name) / ".venv/bin/python"
            python.parent.mkdir(parents=True)
            python.touch()
            self.assertEqual(settings(Path(name)), {"python": {"pythonPath": str(python)}})


class RootTest(unittest.TestCase):
    def test_the_outermost_marked_folder_of_the_checkout_is_the_project(self):
        with tempfile.TemporaryDirectory() as name:
            root = Path(name).resolve()
            inner = root / "repo/host/crates/one/src"
            inner.mkdir(parents=True)
            (root / "repo/.git").mkdir()
            for folder in ("host", "host/crates/one"):
                (root / "repo" / folder / "Cargo.toml").touch()
            self.assertEqual(project_root(PROFILES["rust"], inner), root / "repo/host")
            self.assertEqual(project_root(PROFILES["typescript"], inner), root / "repo")
            self.assertEqual(project_root(PROFILES["rust"], root / "repo"), root / "repo")


if __name__ == "__main__":
    unittest.main()
