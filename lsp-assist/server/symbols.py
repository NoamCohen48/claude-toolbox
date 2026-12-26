"""Finding symbols by name, and how far their code reaches."""
import re
from dataclasses import dataclass
from pathlib import Path

from client import Client, ToolError
from edits import split_lines

METHOD, CONSTRUCTOR, FUNCTION, VARIABLE, CONSTANT = 6, 9, 12, 13, 14
# What these declare inside is local.
CLOSED = (METHOD, CONSTRUCTOR, FUNCTION, VARIABLE, CONSTANT)
RUST_IMPL = re.compile(r"impl\b(?:<.*?>)?\s*(?:.*\bfor\s+)?&?(?:\w+::)*(\w+)")
# Comments, annotations and attributes that belong to the code below them.
LEADING = re.compile(r"\s*(//(?!!)|/\*|\*|@|#(?!!))")


@dataclass
class Symbol:
    names: tuple  # with those of the symbols around it
    kind: int
    is_impl: bool  # a Rust impl block, named after its type
    range: dict
    name_line: int  # 0-based
    is_local: bool
    children: list


def symbols_in(client: Client, path: Path) -> list:
    client.open(path)
    found = client.call("textDocument/documentSymbol", {"textDocument": {"uri": path.as_uri()}})

    def convert(items: list, parents: tuple, is_local: bool) -> list:
        result = []
        for item in items or []:
            impl = RUST_IMPL.match(item["name"])
            names = (*parents, impl[1] if impl else item["name"].split("(")[0])
            whole = item.get("range") or item["location"]["range"]
            closed = is_local or item["kind"] in CLOSED
            result.append(Symbol(
                names, item["kind"], bool(impl), whole,
                (item.get("selectionRange") or whole)["start"]["line"], is_local,
                convert(item.get("children"), names, closed)))
        return sorted(result, key=lambda symbol: symbol.range["start"]["line"])

    return convert(found, (), False)


def flat(symbols: list):
    for symbol in symbols:
        yield symbol
        yield from flat(symbol.children)


def matching(symbols: list, name: str, line: int = None) -> list:
    """The symbols called `name`, or `Outer.name`."""
    parts = tuple(name.split("."))
    found = [s for s in flat(symbols) if s.names[-len(parts):] == parts]
    if line is not None:
        found = [s for s in found if s.range["start"]["line"] < line <= s.range["end"]["line"] + 1]
        # The innermost.
        return sorted(found, key=lambda s: s.range["start"]["line"])[-1:]
    # A bare name means the top-level symbol, when there is one.
    return [s for s in found if s.names == parts] or [s for s in found if not s.is_local] or found


def one(client: Client, path: Path, name: str, line: int = None) -> Symbol:
    """The single symbol a change is about."""
    found = matching(symbols_in(client, path), name, line)
    found = [s for s in found if not s.is_impl] or found
    if not found:
        raise ToolError(f"{path} declares no `{name}`" + (f" at line {line}." if line else "."))
    if len(found) > 1:
        listed = ", ".join(f"{'.'.join(s.names)} on line {s.name_line + 1}" for s in found)
        raise ToolError(f"`{name}` is ambiguous: {listed}. Pass `line`.")
    return found[0]


def position(line: int, text: str, index: int) -> dict:
    return {"line": line, "character": len(text[:index].encode("utf-16-le")) // 2}


def on_line(client: Client, path: Path, name: str, line: int) -> dict:
    lines = split_lines(client.open(path))
    text = lines[line - 1] if 0 < line <= len(lines) else ""
    match = re.search(rf"(?<![\w$]){re.escape(name)}(?![\w$])", text)
    if not match:
        raise ToolError(f"{path}:{line} doesn't contain `{name}`.")
    return position(line - 1, text, match.start())


def locate(client: Client, path: Path, name: str, line: int = None) -> dict:
    """The position of a name: its declaration in the file, or any use on `line`."""
    if line is None:
        line = one(client, path, name).name_line + 1
    return on_line(client, path, name.split(".")[-1], line)


def extent(lines: list, symbol: Symbol) -> tuple:
    """First and last line of a symbol, 0-based, with the comments and annotations above it."""
    first, last = symbol.range["start"]["line"], symbol.range["end"]["line"]
    if symbol.range["end"]["character"] == 0 and last > first:
        last -= 1
    while first > 0 and LEADING.match(lines[first - 1]):
        first -= 1
    return first, last
