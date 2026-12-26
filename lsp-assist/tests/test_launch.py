import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.dont_write_bytecode = True
PLUGIN = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PLUGIN / "server"))

from capabilities import for_client
from install import server_command
from launch import INSIDE, environment, with_cache


class LaunchTest(unittest.TestCase):
    def on_path(self, *names):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        for name in names:
            file = Path(folder.name) / name
            file.touch()
            file.chmod(0o755)
        patch = mock.patch.dict(os.environ, {"PATH": folder.name, "LSP_ASSIST_MANAGED": ""})
        patch.start()
        self.addCleanup(patch.stop)
        return folder.name

    def test_kotlins_real_server_is_preferred_over_a_wrapper(self):
        folder = self.on_path("kotlin-lsp", "intellij-server")
        self.assertEqual(server_command("kotlin"), [f"{folder}/intellij-server", "--stdio"])

    def test_another_name_for_the_command_is_found(self):
        folder = self.on_path("kotlin-lsp")
        self.assertEqual(server_command("kotlin"), [f"{folder}/kotlin-lsp", "--stdio"])

    def test_a_command_that_leads_back_here_is_an_error(self):
        result = subprocess.run(
            [sys.executable, PLUGIN / "bin/shared-lsp", "kotlin"], env=environment(),
            stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=20)
        self.assertEqual(result.returncode, 1)
        self.assertIn("leads back", result.stderr)
        self.assertNotIn(INSIDE, os.environ)

    def test_only_kotlins_server_is_told_where_to_cache(self):
        self.assertEqual(with_cache(["/x/rust-analyzer"], "k"), ["/x/rust-analyzer"])
        self.assertIn("lsp-assist/k", with_cache(["/x/intellij-server"], "k")[-1])


class WholeFilesTest(unittest.TestCase):
    def sync(self, value):
        answer = for_client({"result": {"capabilities": {"textDocumentSync": value}}})
        return answer["result"]["capabilities"]["textDocumentSync"]

    def test_clients_are_asked_for_whole_files(self):
        self.assertEqual(self.sync(2), 1)
        self.assertEqual(self.sync({"openClose": True, "change": 2}), {"openClose": True, "change": 1})

    def test_an_error_is_passed_on(self):
        self.assertEqual(for_client({"error": {"code": 1}}), {"error": {"code": 1}})


if __name__ == "__main__":
    unittest.main()
