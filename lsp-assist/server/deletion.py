"""Deleting a symbol, but only one that nothing uses."""
import re
from pathlib import Path

from client import Client, ToolError, path_of, read
from edits import plan, split_lines
from reading import candidates
from java import refuse_if_kotlin_uses
from refactor import carry_out, mentions
from symbols import Symbol, extent, flat, locate, on_line, one
from unseen import refuse_if_unknown_uses

MAX_OPENED = 40
MAX_LISTED = 25
UNTYPED = (".py", ".pyi", ".js", ".jsx", ".mjs", ".cjs")
WORDS = (r"export|default|declare|const|let|var|val|public|private|protected|internal|static|readonly|"
         r"final|open|override|lateinit|abstract|async|type|pub(?:\([^)]*\))?")
BEFORE = re.compile(rf"\s*(?:(?:{WORDS})\s+)*")


def uses(client: Client, path: Path, spot: dict, first: int, last: int) -> list:
    """References from outside the lines to delete, as (path, line)."""
    found = client.call("textDocument/references", {
        "textDocument": {"uri": path.as_uri()}, "position": spot,
        "context": {"includeDeclaration": False}}) or []
    places = {(path_of(item["uri"]), item["range"]["start"]["line"]) for item in found}
    return sorted(p for p in places if not (p[0] == path and first <= p[1] <= last))


def outside_uses(client: Client, path: Path, symbol: Symbol, spot: dict, first: int, last: int) -> list:
    found = uses(client, path, spot, first, last)
    for child in symbol.children:
        # A member can be used without naming what it belongs to.
        if found or child.is_local:
            break
        try:
            inner = on_line(client, path, child.names[-1], child.name_line + 1)
        except ToolError:
            continue  # has no name in the code, such as an initializer
        found = uses(client, path, inner, first, last)
    return found


def removal(lines: list, symbol: Symbol, first: int, last: int) -> dict:
    """The edit that takes whole lines out, with the blank lines after them."""
    start, end = symbol.range["start"], symbol.range["end"]
    before = lines[start["line"]].encode("utf-16-le")[: start["character"] * 2].decode("utf-16-le")
    after = lines[end["line"]].encode("utf-16-le")[end["character"] * 2:].decode("utf-16-le")
    if not BEFORE.fullmatch(before) or not re.fullmatch(r"[;,]?\s*(//.*|#.*)?\s*", after):
        raise ToolError("Other code is on the same line, so delete it by hand.")
    stop = last + 1
    if first == 0 or not lines[first - 1].strip():
        while stop < len(lines) - 1 and not lines[stop].strip():
            stop += 1
    if stop >= len(lines) - 1:  # it was the last thing in the file
        while first > 0 and not lines[first - 1].strip():
            first -= 1
    return {"range": {"start": {"line": first, "character": 0},
                      "end": {"line": stop, "character": 0}}, "newText": ""}


def delete(client: Client, path: Path, name: str, line: int = None) -> str:
    symbol = one(client, path, name, line)
    spot = locate(client, path, name, symbol.name_line + 1)
    # Handing these over makes sure the server knows their current text.
    related = [file for file in candidates(client.root, name, client.language_ids)][:MAX_OPENED]
    for file in related:
        client.open(file)
    lines = split_lines(client.open(path))
    first, last = extent(lines, symbol)
    if found := outside_uses(client, path, symbol, spot, first, last):
        rows = [f"  {file.relative_to(client.root) if client.root in file.parents else file}:{row + 1}: "
                f"{split_lines(read(file))[row].strip()[:140]}" for file, row in found[:MAX_LISTED]]
        if len(found) > MAX_LISTED:
            rows.append(f"  ... and {len(found) - MAX_LISTED} more")
        raise ToolError("\n".join([f"`{name}` or a member of it is still used, so nothing was deleted:", *rows]))

    members = [member.names[-1] for member in flat([symbol]) if not member.is_local]
    refuse_if_kotlin_uses(client, members)
    refuse_if_unknown_uses(client, name, members)
    edit = {"changes": {path.as_uri(): [removal(lines, symbol, first, last)]}}
    change = plan(client.root, edit)
    change.lines = {}  # the title has them
    report = carry_out(client, change, f"Deleted `{name}`, lines {first + 1}-{last + 1}, which nothing used:",
                       keep_errors=False, also=related)
    report += "\nImports that only it needed may be left over."
    if path.suffix in UNTYPED:
        report += " Code without type hints can use it in ways the language server doesn't see."
    if left := mentions(client, name.split(".")[-1]):
        report += "\nThe name still appears here, as text or as another symbol:\n" + "\n".join(left)
    return report
