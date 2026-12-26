"""Applying the edits a server proposes: all of them, or none."""
import os
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

from client import Client, ToolError, path_of, read


def offset(lines: list, position: dict) -> int:
    """Where an LSP position (UTF-16 columns) falls in the text."""
    index = position["line"]
    if index >= len(lines):
        return sum(map(len, lines))
    line = lines[index].rstrip("\r\n")
    units = line.encode("utf-16-le")[: position["character"] * 2]
    return sum(map(len, lines[:index])) + len(units.decode("utf-16-le", "ignore"))


def edited(text: str, edits: list) -> str:
    lines = split_lines(text)
    spots = [
        (offset(lines, e["range"]["start"]), offset(lines, e["range"]["end"]), n, e["newText"])
        for n, e in enumerate(edits)
    ]
    result, position = [], 0
    for start, end, _, new in sorted(spots):
        if start < position:
            raise ToolError("The language server proposed overlapping edits. Nothing was changed.")
        result += [text[position:start], new]
        position = end
    return "".join(result) + text[position:]


def split_lines(text: str) -> list:
    """Lines as LSP counts them, unlike str.splitlines."""
    return [line + "\n" for line in text.split("\n")[:-1]] + [text.split("\n")[-1]]


@dataclass
class Plan:
    root: Path
    texts: dict = field(default_factory=dict)  # path after the moves -> new text
    before: dict = field(default_factory=dict)  # path now -> text the edits are for
    moves: list = field(default_factory=list)
    created: list = field(default_factory=list)
    skipped: list = field(default_factory=list)  # ignored by git, so generated
    lines: dict = field(default_factory=dict)  # path -> 1-based lines edited

    def apply(self) -> None:
        for path, text in self.before.items():
            if read(path) != text:
                raise ToolError(f"{path} changed meanwhile. Nothing was changed, try again.")
        for _, new in self.moves:
            if new.exists():
                raise ToolError(f"{new} already exists. Nothing was changed.")
        moved = []
        try:
            for old, new in self.moves:
                new.parent.mkdir(parents=True, exist_ok=True)
                os.rename(old, new)
                moved.append((old, new))
            for path, text in self.texts.items():
                path.write_bytes(text.encode())
        except OSError as error:
            self.undo(moved)
            raise ToolError(f"Nothing was changed: {error}") from error

    def undo(self, moved: list) -> None:
        for old, new in reversed(moved):
            os.rename(new, old)
        for path, text in self.before.items():
            path.write_bytes(text.encode())
        for path in self.created:
            path.unlink(missing_ok=True)


def ignored(root: Path, paths: list) -> set:
    asked = "\0".join(map(str, paths))
    result = subprocess.run(["git", "check-ignore", "-z", "--stdin"], cwd=root,
                            input=asked, capture_output=True, text=True)
    return {Path(path) for path in result.stdout.split("\0") if path}


def steps(edit: dict) -> list:
    changes = edit.get("documentChanges")
    if changes is None:
        changes = [{"textDocument": {"uri": uri}, "edits": edits}
                   for uri, edits in (edit.get("changes") or {}).items()]
    return changes


def files(edit: dict) -> list:
    return [path_of(step["textDocument"]["uri"]) for step in steps(edit) if "edits" in step]


def plan(root: Path, edit: dict) -> Plan:
    result = Plan(root)
    generated = ignored(root, files(edit))
    for step in steps(edit):
        kind = step.get("kind")
        if kind == "rename":
            old, new = path_of(step["oldUri"]), path_of(step["newUri"])
            check_inside(root, old, new)
            result.moves.append((old, new))
            if old in result.texts:
                result.texts[new] = result.texts.pop(old)
                result.lines[new] = result.lines.pop(old, set())
            continue
        if kind == "create":
            path = path_of(step["uri"])
            check_inside(root, path)
            if path.exists():
                raise ToolError(f"{path} already exists. Nothing was changed.")
            result.texts[path] = ""
            result.created.append(path)
            continue
        if kind:
            raise ToolError(f"The language server wants to {kind} a file. Nothing was changed.")
        if not step["edits"]:
            continue
        path = path_of(step["textDocument"]["uri"])
        if path in generated:
            result.skipped.append(path)
            continue
        check_inside(root, path)
        if path not in result.texts:
            origin = next((old for old, new in result.moves if new == path), path)
            result.before[origin] = read(origin)
            result.texts[path] = result.before[origin]
        result.texts[path] = edited(result.texts[path], step["edits"])
        result.lines.setdefault(path, set()).update(
            e["range"]["start"]["line"] + 1 for e in step["edits"])
    return result


def check_inside(root: Path, *paths) -> None:
    for path in paths:
        if root not in path.resolve().parents:
            raise ToolError(f"{path} is outside the project {root}. Nothing was changed.")


def ask_for_edit(client: Client, ask) -> dict:
    """The edit ask() returns, computed from the files as they are on disk now.

    A server may not have noticed a recent change, and edits made for old text
    would damage the file. So it is handed every file it wants to edit.
    """
    while True:
        edit = ask() or {}
        unseen = [path for path in files(edit)
                  if path not in client.texts and path.exists() and path.suffix in client.language_ids]
        if not unseen:
            return edit
        for path in unseen:
            client.open(path)
