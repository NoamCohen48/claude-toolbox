"""What refactoring Java needs beyond asking its server, Eclipse's JDT LS."""
import re
import subprocess
from contextlib import contextmanager
from pathlib import Path

from client import Client, ToolError

MAX_LISTED = 15


def refuse_if_kotlin_uses(client: Client, names) -> None:
    """The server doesn't read Kotlin, so its edits would break Kotlin callers."""
    patterns = [part for name in dict.fromkeys(names) if name.isidentifier() for part in ("-e", name)]
    if client.language != "java" or not patterns:
        return
    found = subprocess.run(
        ["git", "grep", "--untracked", "-nIwF", *patterns, "--", "*.kt", "*.kts"],
        cwd=client.root, capture_output=True, text=True, errors="replace").stdout.splitlines()
    if found:
        raise ToolError("\n".join([
            "Kotlin code may use this, and the Java server can't update it. Nothing was changed:",
            *(f"  {line[:160]}" for line in found[:MAX_LISTED])]))


@contextmanager
def folder_for(client: Client, new_path: Path):
    """The server only updates imports for a package folder that exists."""
    created = []
    if client.language == "java":
        folder = new_path.parent
        while not folder.exists():
            created.append(folder)
            folder = folder.parent
        new_path.parent.mkdir(parents=True, exist_ok=True)
        if created:
            client.notify("workspace/didChangeWatchedFiles", {
                "changes": [{"uri": made.as_uri(), "type": 1} for made in reversed(created)]})
    try:
        yield
    finally:
        for made in created:
            if made.is_dir() and not any(made.iterdir()):
                made.rmdir()


def check_package(text: str, new_path: Path) -> None:
    """Whether a file without edits can move: its package has to fit the folder."""
    declared = re.search(r"^\s*package\s+([\w.]+)\s*;", text, re.M)
    parts = tuple(declared[1].split(".")) if declared else ()
    if parts and new_path.parent.parts[-len(parts):] != parts:
        raise ToolError("The Java server gave no edits for this move, perhaps as the target is outside "
                        "its source folders. Nothing was changed.")
