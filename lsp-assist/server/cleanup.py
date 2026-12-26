"""Removes the indexes of checkouts that no longer exist, such as old worktrees.

Kotlin's takes about 1 GB for each, in a folder of JetBrains' own whose name
doesn't show whose it is. So each daemon notes which checkout uses what.
"""
import fcntl
import json
import re
import shutil
import time
from pathlib import Path

from worktree_index import databases, is_unused, write_json

LONG_AGO = 30 * 24 * 3600  # seconds
INDEX = re.compile(r".+/IntelliJServer/workspaces/[0-9a-f]{32}/index/[^/]+")


def notes_in(cache: Path) -> Path:
    return cache / "checkouts"


def note(cache: Path, name: str, root: Path, index: str = None) -> None:
    entry = {"root": str(root), **({"index": index} if index else {})}
    file = notes_in(cache) / f"{name}.json"
    try:
        write_json(file, entry)
        file.touch()
    except OSError as error:
        print(f"could not note the index of this checkout: {error}", flush=True)


def is_gone(root: Path, noted: float) -> bool:
    """A missing parent folder can also mean a drive that isn't connected."""
    if root.exists():
        return False
    return root.parent.is_dir() or time.time() - noted > LONG_AGO


def is_running(lock: Path) -> bool:
    try:
        with open(lock) as file:
            fcntl.flock(file, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except FileNotFoundError:
        return False
    except OSError:
        return True
    return False


def clean(cache: Path, sockets: Path) -> list:
    """Remove what belongs to checkouts that are gone, and return those."""
    removed = []
    for file in notes_in(cache).glob("*.json"):
        try:
            entry = json.loads(file.read_text())
            root = Path(entry["root"])
            if not is_gone(root, file.stat().st_mtime) or is_running(sockets / f"{file.stem}.running"):
                continue
            index = entry.get("index")
            if index and INDEX.fullmatch(index) and Path(index).is_dir():
                if databases(Path(index)) and not is_unused(Path(index)):
                    continue  # an editor has it open
                shutil.rmtree(Path(index).parent.parent)
            shutil.rmtree(cache / file.stem, ignore_errors=True)
            file.unlink()
        except FileNotFoundError:
            continue  # another daemon is cleaning up too
        except (OSError, ValueError, KeyError, TypeError) as error:
            print(f"could not clean up {file.name}: {error}", flush=True)
            continue
        removed.append(root)
        print(f"removed the index of {root}, which no longer exists", flush=True)
    return removed
