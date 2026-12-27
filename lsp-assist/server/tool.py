"""Runs one tool call: reads its arguments as JSON, prints what Claude reads."""
import json
import os
import subprocess
import sys
from pathlib import Path

from check import described, diagnostics
from client import Client, ToolError
from deletion import delete
from install import InstallError
from join import project_root
from known import knows, refuse_if_unknown, why_unknown
from profiles import PROFILES
from reading import MAX_FILES as MAX_SEARCHED
from reading import MAX_SHOWN, candidates, file_outline, in_file, missing
from refactor import apply_action, list_actions, move_file, rename
from source_folders import place_of
from unseen import name_at, warning

MANIFEST = Path(__file__).resolve().parent.parent / ".claude-plugin/plugin.json"
SERVERS = json.loads(MANIFEST.read_text())["lspServers"]
MAX_FILES = 40
MAX_LINES = 100
READ_PATIENCE = 20  # seconds; there are other ways to read a file


def language_of(path: Path):
    return next((name for name, server in SERVERS.items()
                 if path.suffix in server["extensionToLanguage"]), None)


def client_for(language: str, path: Path, patience: float = None) -> Client:
    # A server can run code from the project, and Claude may write these freely.
    config = os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude"
    for folder in (Path(config).resolve(), Path(f"/tmp/claude-{os.getuid()}")):
        if folder in path.parents:
            raise ToolError(f"Language servers don't open files in {folder}.")
    root = project_root(PROFILES[language], path.parent)
    return Client(language, root, SERVERS[language]["extensionToLanguage"], patience)


def source(name: str) -> tuple:
    path = Path(name).resolve()
    language = language_of(path)
    if not path.is_file() or not language:
        raise ToolError(f"{path} is not a source file of a supported language ({', '.join(PROFILES)}).")
    return path, language


def refactor(call: dict) -> str:
    path, language = source(call["file"])
    operation = call["operation"]
    needs = {"rename": ("symbol", "newName"), "moveFile": ("newPath",), "applyAction": ("action",),
             "delete": ("symbol",)}
    if missing := [name for name in needs.get(operation, ()) if not call.get(name)]:
        raise ToolError(f"{operation} needs {' and '.join(missing)}.")
    client = client_for(language, path)
    refuse_if_unknown(client, path)
    symbol, line = call.get("symbol"), call.get("line")
    if operation == "rename":
        return rename(client, path, symbol, call["newName"], line)
    if operation == "moveFile":
        return move_file(client, path, Path(call["newPath"]).resolve())
    if operation == "delete":
        return delete(client, path, symbol, line)
    if operation == "applyAction":
        return apply_action(client, path, call["action"], symbol, line)
    return list_actions(client, path, symbol, line)


def git(*args) -> str:
    result = subprocess.run(["git", *args], capture_output=True, text=True)
    if result.returncode:
        raise ToolError("This folder isn't in a git repository, so name the file.")
    return result.stdout


def changed_files() -> list:
    top = Path(git("rev-parse", "--show-toplevel").strip())
    names = [line[3:] for line in git("status", "--porcelain=v1", "-z", "-uall", "--no-renames").split("\0")]
    return [top / name for name in names if name and (top / name).is_file()]


def check(call: dict) -> str:
    asked = [Path(file).resolve() for file in call.get("files") or []] or changed_files()
    paths = [path for path in asked if language_of(path)]
    if not paths:
        return "No changed files in a supported language."
    report, count, unknown = [], 0, {}
    clients = {}
    for path in paths[:MAX_FILES]:
        if not path.is_file():
            raise ToolError(f"{path} doesn't exist.")
        client = client_among(clients, path)
        client.open(path)
        if not knows(client, path):
            unknown.setdefault(client.language, []).append(str(path.relative_to(client.root)))
            continue
        found = [item for item in diagnostics(client, path) if item.get("severity", 1) <= 2]
        count += len(found)
        report += [described(client.root, path, item) for item in found]
    summary = f"{count} problem(s) in {min(len(paths), MAX_FILES) - sum(map(len, unknown.values()))} file(s) checked."
    if len(paths) > MAX_FILES:
        summary += f" {len(paths) - MAX_FILES} more were not checked."
    for language, names in unknown.items():
        why = why_unknown(language, "these files" if len(names) > 1 else "this file")
        summary += f"\nNot checked, as {why}: {', '.join(names)}. Run the build to check."
    if len(report) > MAX_LINES:
        report = [*report[:MAX_LINES], f"... and {len(report) - MAX_LINES} more"]
    return "\n".join([summary, *report])


def read_symbol(call: dict) -> str:
    name, line = call.get("symbol"), call.get("line")
    if call.get("file"):
        path, language = source(call["file"])
        client = client_for(language, path, READ_PATIENCE)
        if not name:
            return file_outline(client, path)
        found = in_file(client, path, name, line)
        if not found:
            return f"No `{name}` in this file. Its outline:\n{file_outline(client, path)}"
        return "\n".join(found[:MAX_SHOWN])
    if not name:
        raise ToolError("Pass `symbol`, `file` or both.")
    top = Path(git("rev-parse", "--show-toplevel").strip())
    extensions = [e for server in SERVERS.values() for e in server["extensionToLanguage"]]
    paths = candidates(top, name, extensions)
    clients = {}

    def look(wanted: str) -> list:
        return [text for path in paths[:MAX_SEARCHED]
                for text in in_file(client_among(clients, path, READ_PATIENCE), path, wanted)]

    found = look(name)
    if not found:
        problem = missing(name, min(len(paths), MAX_SEARCHED), len(paths))
        if others := look(name.split(".")[-1]) if "." in name else []:
            problem += " These have the same last name:\n" + "\n".join(text.split("\n")[0] for text in others)
        raise ToolError(problem)
    if len(found) > MAX_SHOWN:
        places = "\n".join(text.split("\n")[0] for text in found)
        return f"{len(found)} symbols are called `{name}`. Pass `file`:\n{places}"
    return "\n".join(found)


def unseen_usages(call: dict) -> str:
    """For after a lookup of usages, which only succeeds in a known folder."""
    path, language = source(call["file"])
    name = name_at(path, call["line"], call["character"])
    if not PROFILES[language].folder_check or not name:
        return ""
    client = client_for(language, path, READ_PATIENCE)
    client.known[place_of(path)] = True
    return warning(client, name)


def client_among(clients: dict, path: Path, patience: float = None) -> Client:
    language = language_of(path)
    key = (language, project_root(PROFILES[language], path.parent))
    if key not in clients:
        clients[key] = client_for(language, path, patience)
    return clients[key]


TOOLS = {"refactor": refactor, "diagnostics": check, "read_symbol": read_symbol,
         "unseen_usages": unseen_usages}


def main(tool: str) -> None:
    call = json.load(sys.stdin)
    try:
        print(TOOLS[tool](call))
    except (ToolError, InstallError, RuntimeError) as error:
        print(error)
        sys.exit(1)
