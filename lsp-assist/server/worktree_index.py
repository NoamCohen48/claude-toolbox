"""Select a compatible index for JetBrains to copy into a linked worktree."""
import fcntl
import hashlib
import json
import os
import subprocess
import tempfile
from pathlib import Path

from build_files import git


def write_json(file: Path, value: dict) -> None:
    data = json.dumps(value)
    try:
        if file.read_text() == data:
            return
    except FileNotFoundError:
        pass
    file.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode="w", dir=file.parent, delete=False) as stream:
        temp = Path(stream.name)
        try:
            stream.write(data)
            stream.close()
            temp.replace(file)
        finally:
            temp.unlink(missing_ok=True)


def databases(directory: Path) -> list:
    if not directory.is_absolute():
        return []
    return [marker.parent for marker in directory.glob("rocks/v*/CURRENT") if marker.is_file()]


def is_unused(directory: Path) -> bool:
    versions = databases(directory)
    for version in versions:
        try:
            # RocksDB uses a POSIX record lock. Closing the file releases our probe.
            with (version / "LOCK").open("r+b") as lock:
                fcntl.lockf(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            return False
    return bool(versions)


class WorktreeIndex:
    def __init__(self, root: Path, registry: Path):
        self.root = root
        self.registry = registry
        self.marker = registry / f"{hashlib.sha256(os.fsencode(root)).hexdigest()}.json"
        self.directory = None

    def initialized(self, answer: dict) -> None:
        caps = (answer.get("result") or {}).get("capabilities") or {}
        experimental = caps.get("experimental") or {}
        directory = experimental.get("indexDir") if isinstance(experimental, dict) else None
        if isinstance(directory, str) and directory:
            self.directory = Path(directory)

    def ready(self, model: str) -> None:
        try:
            if self.directory and databases(self.directory):
                write_json(self.marker, {"root": str(self.root), "model": model,
                                         "indexDir": str(self.directory)})
        except OSError as error:
            print(f"Kotlin: could not record the workspace index: {error}", flush=True)

    def source(self, model: str):
        """Give JetBrains a source URI. It creates and owns the destination index."""
        try:
            own = json.loads(self.marker.read_text())
            if databases(Path(own["indexDir"])):
                return None
        except (OSError, ValueError, TypeError, KeyError):
            pass
        try:
            worktrees = {record[9:] for record in git(
                self.root, "worktree", "list", "--porcelain", "-z").split("\0")
                if record.startswith("worktree ")}
        except (OSError, subprocess.CalledProcessError):
            return None
        sources = []
        for marker in self.registry.glob("*.json"):
            try:
                entry = json.loads(marker.read_text())
                if entry["model"] != model or entry["root"] not in worktrees:
                    continue
                root = Path(entry["root"])
                if root != self.root and root.is_dir() and is_unused(Path(entry["indexDir"])):
                    sources.append((marker.stat().st_mtime_ns, root))
            except (OSError, ValueError, TypeError, KeyError):
                continue
        if sources:
            return max(sources)[1].as_uri()
        return None
