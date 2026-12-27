import asyncio
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "server"))

from hub import CONTENT_MODIFIED, Hub
from profiles import Profile
from source_folders import JavaCheck, KotlinCheck, SourceFolders
from test_hub import Pipe

FOUND = {"items": [{"message": "mismatch"}]}


class SourceFoldersTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.server = Pipe()
        self.hub = Hub(Profile(["x"], folder_check=KotlinCheck), Path("/p"), self.server)
        self.client = self.hub.join(Pipe())
        self.hub.from_client(self.client, {"id": 0, "method": "initialize", "params": {}})
        self.hub.from_server({"id": 1, "result": {"capabilities": {}}})
        self.server.take()
        self.client.writer.take()

    def ask(self, file="/p/src/A.kt", method="textDocument/references"):
        self.hub.from_client(self.client, {"id": 5, "method": method, "params": {
            "textDocument": {"uri": f"file://{file}"}}})
        return self.server.take()

    def reply(self, asked, **body):
        self.hub.from_server({"id": asked["id"], **body})
        return self.server.take()

    async def test_usages_in_a_known_folder_are_looked_up_after_one_check(self):
        opened, asked = self.ask()
        self.assertEqual(asked["params"]["textDocument"]["uri"], opened["params"]["textDocument"]["uri"])
        closed, passed = self.reply(asked, result=FOUND)
        self.assertEqual((closed["method"], passed["method"]),
                         ("textDocument/didClose", "textDocument/references"))
        self.reply(passed, result=["usage"])
        self.assertEqual(self.client.writer.take()[0]["result"], ["usage"])
        self.assertEqual([m["method"] for m in self.ask("/p/src/B.kt")], ["textDocument/references"])

    async def test_usages_in_an_unknown_folder_are_refused_each_time_it_is_checked(self):
        for _ in range(2):
            _, asked = self.ask()
            self.assertEqual([m["method"] for m in self.reply(asked, result={"items": []})],
                             ["textDocument/didClose"])
            self.assertIn("A.kt", self.client.writer.take()[0]["error"]["message"])

    async def test_a_definition_that_is_found_is_not_checked(self):
        asked, = self.ask(method="textDocument/definition")
        self.assertEqual(self.reply(asked, result=["place"]), [])
        self.assertEqual(self.client.writer.take()[0]["result"], ["place"])

    async def test_a_definition_not_found_in_an_unknown_folder_is_refused(self):
        asked, = self.ask(method="textDocument/definition")
        _, check = self.reply(asked, result=[])
        self.assertEqual(check["method"], "textDocument/diagnostic")
        self.reply(check, result={"items": []})
        self.assertIn("no definitions in other files", self.client.writer.take()[0]["error"]["message"])

    async def test_a_definition_not_found_in_a_known_folder_stays_so(self):
        asked, = self.ask(method="textDocument/definition")
        _, check = self.reply(asked, result=[])
        self.assertEqual([m["method"] for m in self.reply(check, result=FOUND)], ["textDocument/didClose"])
        self.assertEqual(self.client.writer.take()[0]["result"], [])

    async def test_other_lookups_are_not_checked(self):
        self.assertEqual([m["method"] for m in self.ask(method="textDocument/hover")], ["textDocument/hover"])

    async def test_a_check_that_met_an_edit_is_repeated(self):
        _, asked = self.ask()
        self.hub.retry = again = mock.Mock()
        self.reply(asked, error={"code": CONTENT_MODIFIED, "message": ""})
        self.assertEqual(self.client.writer.take(), [])
        await asyncio.sleep(0.4)
        again.assert_called_once()

    async def test_java_needs_no_document_for_its_check(self):
        self.hub.folders = SourceFolders(JavaCheck)
        asked, = self.ask("/p/src/A.java")
        self.assertEqual(asked["method"], "workspace/executeCommand")
        passed, = self.reply(asked, result={"data": [{"path": "/p/src"}]})
        self.assertEqual(passed["method"], "textDocument/references")

    async def test_the_check_ends_when_its_client_leaves(self):
        self.ask()
        self.hub.leave(self.client)
        self.assertEqual([m["method"] for m in self.server.take()], ["$/cancelRequest", "textDocument/didClose"])
