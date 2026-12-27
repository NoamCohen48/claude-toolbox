"""The refactorings: rename, move a file, delete, and the server's own code actions."""
import subprocess
import time
from pathlib import Path

from check import described, diagnostics, errors
from client import Client, ToolError
from edits import Plan, ask_for_edit, check_inside, plan, split_lines
from java import check_package, folder_for, refuse_if_kotlin_uses
from symbols import locate
from unseen import warning

MAX_CHECKED = 20
MAX_MENTIONS = 15
SETTLE_LIMIT = 3  # seconds for a server to notice that a file moved


def carry_out(client: Client, change: Plan, title: str, keep_errors: bool = True, also=()) -> str:
    """Apply a plan, and report what it changed and what it broke.

    Without keep_errors, a plan that breaks something is undone. Files in `also`
    are checked too.
    """
    root = client.root
    affected = [*change.before, *(path for path in also if path not in change.before)]
    now = [path for path in affected if path in client.texts][:MAX_CHECKED]
    old_errors = errors(client, now)
    change.apply()
    client.written(change.moves, change.texts)
    moved = dict(change.moves)
    later = [moved.get(path, path) for path in now]
    old_keys = {(str(moved.get(Path(path), path)), *rest) for path, *rest in old_errors}
    try:
        deadline = time.monotonic() + SETTLE_LIMIT
        while True:
            fresh = [found for key, found in errors(client, later).items() if key not in old_keys]
            # Until then, everything in the file seems to be declared twice.
            if not fresh or not change.moves or time.monotonic() > deadline:
                break
            time.sleep(0.3)
        problems = ["  " + described(root, path, item) for path, item in fresh]
        if fresh and not keep_errors:
            raise ToolError("\n".join(["This would cause new errors, so nothing was changed:", *problems]))
    except ToolError:
        if not keep_errors:
            change.undo(change.moves)
            client.written([(new, old) for old, new in change.moves], change.before)
        raise

    report = [title]
    report += [f"  {old.relative_to(root)} -> {new.relative_to(root)}" for old, new in change.moves]
    for path in change.texts:
        lines = ", ".join(map(str, sorted(change.lines.get(path, ()))))
        report.append(f"  {path.relative_to(root)}" + (f" (lines {lines} before the edit)" if lines else ""))
    if change.skipped:
        report.append("Left alone, as git ignores them: " + ", ".join(str(p.relative_to(root)) for p in change.skipped))
    if fresh:
        report += ["New errors in these files:", *problems]
    else:
        checked = "these files" if len(now) == len(affected) else f"the {len(now)} files checked"
        report.append(f"The language server finds no new errors in {checked}.")
    return "\n".join(report)


def mentions(client: Client, name: str) -> list:
    root = client.root
    found = subprocess.run(["git", "grep", "--untracked", "-nIwF", "-e", name], cwd=root,
                           capture_output=True, text=True, errors="replace").stdout.splitlines()
    # Code first: a missed use there matters more than one in the docs.
    found.sort(key=lambda line: Path(line.split(":")[0]).suffix not in client.language_ids)
    shown = [f"  {line[:160]}" for line in found[:MAX_MENTIONS]]
    if len(found) > len(shown):
        shown.append(f"  ... and {len(found) - len(shown)} more")
    return shown


def rename(client: Client, path: Path, symbol: str, new_name: str, line: int = None) -> str:
    spot = locate(client, path, symbol, line)
    refuse_if_kotlin_uses(client, [symbol.split(".")[-1]])
    edit = ask_for_edit(client, lambda: client.call("textDocument/rename", {
        "textDocument": {"uri": path.as_uri()}, "position": spot, "newName": new_name}))
    change = plan(client.root, edit)
    if not change.texts:
        raise ToolError(f"The language server can't rename `{symbol}`. Nothing was changed.")
    report = carry_out(client, change, f"Renamed `{symbol}` to `{new_name}` in {len(change.texts)} file(s):", keep_errors=False)
    old_name = symbol.split(".")[-1]
    if unseen := warning(client, old_name):
        report += f"\n{unseen}"
    if left := mentions(client, old_name):
        report += f"\n`{old_name}` still appears here, as text or as another symbol. Update what should follow:\n"
        report += "\n".join(left)
    return report


def move_file(client: Client, path: Path, new_path: Path) -> str:
    operations = (client.capabilities.get("workspace") or {}).get("fileOperations") or {}
    # Java's server can do it, but only says so later on.
    if "willRename" not in operations and client.language != "java":
        raise ToolError(f"The {client.language} server can't update imports for a moved file. Use git mv "
                        "and fix the imports yourself, then run the diagnostics tool.")
    check_inside(client.root, new_path)
    refuse_if_kotlin_uses(client, [path.stem])
    with folder_for(client, new_path):
        return move_with_imports(client, path, new_path)


def move_with_imports(client: Client, path: Path, new_path: Path) -> str:
    client.open(path)
    move = {"oldUri": path.as_uri(), "newUri": new_path.as_uri()}
    edit = ask_for_edit(client, lambda: client.call("workspace/willRenameFiles", {"files": [move]}))
    change = plan(client.root, edit)
    if client.language == "java" and path not in change.texts:
        check_package(client.texts[path], new_path)
    if path not in change.before:
        change.before[path] = client.texts[path]
    change.moves.append((path, new_path))
    if path in change.texts:
        change.texts[new_path] = change.texts.pop(path)
        change.lines[new_path] = change.lines.pop(path)
    return carry_out(client, change, "Moved the file and updated the imports of it:")


def actions(client: Client, path: Path, symbol: str = None, line: int = None) -> list:
    """What the server offers for a symbol, a line or the whole file."""
    lines = split_lines(client.open(path))
    found = diagnostics(client, path)
    if symbol:
        start = locate(client, path, symbol, line)
        end = {**start, "character": start["character"] + len(symbol.split(".")[-1])}
    elif line:
        text = lines[min(line, len(lines)) - 1].rstrip()
        indent = len(text) - len(text.lstrip())
        start, end = ({"line": line - 1, "character": at} for at in (indent, len(text)))
    else:
        start = {"line": 0, "character": 0}
        end = {"line": len(lines) - 1, "character": len(lines[-1])}
    near = [d for d in found if d["range"]["start"]["line"] <= end["line"]
            and d["range"]["end"]["line"] >= start["line"]]
    params = {"textDocument": {"uri": path.as_uri()}, "range": {"start": start, "end": end}}
    offered = client.call("textDocument/codeAction", {**params, "context": {"diagnostics": near}}) or []
    # Some servers name these only when asked for the kind.
    offered += client.call("textDocument/codeAction", {
        **params, "context": {"diagnostics": [], "only": ["source"]}}) or []
    return list({action["title"]: action for action in reversed(offered)}.values())[::-1]


def list_actions(client: Client, path: Path, symbol: str = None, line: int = None) -> str:
    offered = actions(client, path, symbol, line)
    if not offered:
        return "The language server offers nothing here. Try a `symbol`, or the `line` of an error."
    return "Titles to pass as `action`:\n" + "\n".join(f"- {action['title']}" for action in offered)


def apply_action(client: Client, path: Path, title: str, symbol: str = None, line: int = None) -> str:
    def ask():
        action = next((a for a in actions(client, path, symbol, line) if a["title"] == title), None)
        if not action:
            raise ToolError(f"No action is called `{title}` here. List them with listActions.")
        if symbol and str(action.get("kind")).startswith("refactor"):
            refuse_if_kotlin_uses(client, [symbol.split(".")[-1]])
        if "edit" not in action and "data" in action and not action.get("command"):
            action = client.call("codeAction/resolve", action)
        if action.get("edit"):
            return action["edit"]
        client.edits = []
        # Either the action has a command, or it is one.
        command = action["command"] if isinstance(action.get("command"), dict) else action
        if not command.get("command"):
            return {}
        client.call("workspace/executeCommand", {
            "command": command["command"], "arguments": command.get("arguments") or []})
        if len(client.edits) > 1:
            raise ToolError("This action makes several edits in turn, which isn't supported. Nothing was changed.")
        return client.edits[0] if client.edits else {}

    change = plan(client.root, ask_for_edit(client, ask))
    if not change.texts and not change.moves:
        return f"`{title}` had nothing to change."
    return carry_out(client, change, f"Applied `{title}`:")
