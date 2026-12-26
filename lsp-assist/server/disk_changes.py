"""Tells a server that doesn't watch the disk itself what changed there."""
import os
import subprocess
from pathlib import Path

CREATED, CHANGED, DELETED = 1, 2, 3
SKIPPED = {"node_modules", "build", "target", "out", "bin"}


def listed(root: Path) -> list:
    """The project's files, without those git ignores."""
    found = subprocess.run(
        ["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
        cwd=root, capture_output=True, text=True, errors="surrogateescape")
    if found.returncode == 0:
        return found.stdout.split("\0")
    names = []
    for folder, inner, files in os.walk(root):
        inner[:] = [name for name in inner if name not in SKIPPED and not name.startswith(".")]
        names += [os.path.join(folder, name) for name in files]
    return names


class DiskChanges:
    """The server handles events later, in order, and answers a deletion with
    empty diagnostics. So each batch ends with the deletion of a file that never
    existed: once that is answered, the server knows about the others.
    """

    def __init__(self, root: Path, endings: tuple):
        self.root = root
        self.endings = endings
        self.known = self.look()
        self.count = 0
        self.awaited = None  # the made-up file that ends the last batch

    def look(self) -> dict:
        stamps = {}
        for name in listed(self.root):
            if name.endswith(self.endings):
                path = self.root / name
                try:
                    info = path.stat()
                except OSError:
                    continue  # deleted, but still in git's index
                stamps[path] = (info.st_mtime_ns, info.st_size, info.st_ino)
        return stamps

    def batch(self) -> list:
        """The changes since the last call, as events for the server."""
        before, self.known = self.known, self.look()
        events = [(path, CHANGED if path in before else CREATED)
                  for path, stamp in self.known.items() if before.get(path) != stamp]
        events += [(path, DELETED) for path in before if path not in self.known]
        if not events:
            return []
        return self.ended([{"uri": path.as_uri(), "type": kind} for path, kind in events])

    def ended(self, events: list) -> list:
        self.count += 1
        self.awaited = (self.root / f".lsp-assist-{os.getpid()}-{self.count}").as_uri()
        return [*events, {"uri": self.awaited, "type": DELETED}]

    def is_answer(self, uri: str) -> bool:
        if self.awaited != uri:
            return False
        self.awaited = None
        return True
