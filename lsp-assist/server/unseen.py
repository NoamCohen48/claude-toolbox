"""Code that Kotlin's server doesn't know, where it leaves out usages without a
warning. Text search finds the files that mention a name there.
"""
import re
import subprocess
from pathlib import Path

from client import Client, ToolError, read
from edits import split_lines
from kotlin import knows
from source_folders import place_of

BUILD_SCRIPT = ".gradle.kts"
MAX_FOLDERS = 40
MAX_LISTED = 15


def mentions_in_unknown(client: Client, names) -> tuple:
    """Lines as git grep shows them, and how many folders were not checked."""
    patterns = [part for name in dict.fromkeys(names) if name for part in ("-e", name)]
    if client.language != "kotlin" or not patterns:
        return [], 0
    found = subprocess.run(
        ["git", "grep", "--untracked", "-znIwF", *patterns, "--", "*.kt", "*.kts"],
        cwd=client.root, capture_output=True, text=True, errors="replace").stdout.splitlines()
    by_place = {}
    for row in found:
        name, _, rest = row.partition("\0")
        by_place.setdefault(place_of(client.root / name), []).append((name, rest.replace("\0", ":", 1)))
    # Build scripts can rarely use the project's code.
    places = sorted(by_place, key=lambda place: place[1] == ".kts")
    rows = [f"{name}:{rest}" for place in places[:MAX_FOLDERS]
            if not knows(client, client.root / by_place[place][0][0]) for name, rest in by_place[place]]
    return rows, len(places[MAX_FOLDERS:])


def listed(rows: list) -> list:
    more = [f"  ... and {len(rows) - MAX_LISTED} more"] if len(rows) > MAX_LISTED else []
    return [f"  {row[:160]}" for row in rows[:MAX_LISTED]] + more


def warning(client: Client, name: str) -> str:
    """What to read next to the usages of this name, if anything."""
    rows, unchecked = mentions_in_unknown(client, [name])
    text = []
    if rows:
        text = [f"The Kotlin server doesn't know these files, so it leaves out usages there. They mention `{name}`, "
                "as this or as another symbol:", *listed(rows)]
    if unchecked:
        text.append(f"{unchecked} more folder(s) mention `{name}` and were not checked for this.")
    return "\n".join(text)


def refuse_if_unknown_uses(client: Client, name: str, members) -> None:
    """Members go by common names, such as `id`, which every build script has."""
    own = name.split(".")[-1]
    rows, unchecked = mentions_in_unknown(client, [own])
    rows += [row for row in mentions_in_unknown(client, set(members) - {own})[0]
             if not row.split(":")[0].endswith(BUILD_SCRIPT)]
    if rows:
        raise ToolError("\n".join([
            f"Nothing was deleted: the Kotlin server doesn't know these files, and they may use `{name}` or a member "
            "of it. If they mean something else, delete it by hand:", *listed(rows)]))
    if unchecked:
        raise ToolError(f"Nothing was deleted: `{own}` is mentioned in too many folders to check them all.")


def name_at(path: Path, line: int, character: int) -> str:
    """The name at a position, counted from 1."""
    lines = split_lines(read(path))
    text = lines[line - 1] if 0 < line <= len(lines) else ""
    return next((match[0].strip("`") for match in re.finditer(r"`[^`]+`|\w+", text)
                 if match.start() < character <= match.end() + 1), "")
