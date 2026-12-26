"""Compiler errors and warnings, asked for instead of waited for."""
from pathlib import Path

from client import Client

ERROR = 1
SEVERITIES = {1: "error", 2: "warning"}
TSSERVER = {"error": 1, "warning": 2, "suggestion": 4}


def tsserver(client: Client, path: Path) -> list:
    found = []
    for command in ("syntacticDiagnosticsSync", "semanticDiagnosticsSync"):
        answer = client.call("workspace/executeCommand", {
            "command": "typescript.tsserverRequest", "arguments": [command, {"file": str(path)}]})
        for item in (answer or {}).get("body") or []:
            spots = [{"line": item[end]["line"] - 1, "character": item[end]["offset"] - 1}
                     for end in ("start", "end")]
            found.append({
                "range": {"start": spots[0], "end": spots[1]}, "message": item["text"],
                "code": item.get("code"), "source": "typescript",
                "severity": TSSERVER.get(item.get("category"), 1),
            })
    return found


def diagnostics(client: Client, path: Path) -> list:
    client.open(path)
    if client.language == "typescript":
        return tsserver(client, path)
    params = {"textDocument": {"uri": path.as_uri()}}
    if client.language == "java":
        # JDT LS pushes diagnostics. This request waits for the initial import and
        # earlier document-open/change jobs before explicitly scheduling validation.
        client.call("java/extendedDocumentSymbol", params)
        client.published.pop(path, None)
        client.notify("java/validateDocument", params)
        return client.wait_for_diagnostics(path, 15)
    answer = client.call("textDocument/diagnostic", params)
    return (answer or {}).get("items") or []


def identity(path: Path, item: dict) -> tuple:
    return str(path), str(item.get("code")), item["message"]


def errors(client: Client, paths) -> dict:
    """Errors by identity, which stays the same when lines shift."""
    return {identity(path, item): (path, item) for path in paths
            for item in diagnostics(client, path) if item.get("severity", ERROR) == ERROR}


def described(root: Path, path: Path, item: dict) -> str:
    start = item["range"]["start"]
    kind = SEVERITIES.get(item.get("severity", ERROR), "note")
    message = item["message"].replace("\n", " ")
    return f"{path.relative_to(root)}:{start['line'] + 1}:{start['character'] + 1} {kind}: {message}"
