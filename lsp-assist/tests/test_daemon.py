import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

DAEMON = Path(__file__).resolve().parent.parent / "server/daemon.py"
SLOW = """
import pathlib, signal, sys, time
def end(*_):
    time.sleep(0.5)
    pathlib.Path("ended").touch()
    sys.exit()
signal.signal(signal.SIGTERM, end)
pathlib.Path("started").touch()
time.sleep(30)
"""


class DaemonTest(unittest.TestCase):
    def test_a_stopped_daemon_waits_for_its_server(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            daemon = subprocess.Popen(
                [sys.executable, "-B", DAEMON, "python", folder, root / "x.sock", sys.executable, "-c", SLOW],
                stdout=subprocess.DEVNULL, env={**os.environ, "XDG_CACHE_HOME": folder})
            self.addCleanup(daemon.kill)
            deadline = time.monotonic() + 10
            while not (root / "started").exists() and time.monotonic() < deadline:
                time.sleep(0.02)
            daemon.terminate()
            daemon.wait(10)
            self.assertTrue((root / "ended").exists())
