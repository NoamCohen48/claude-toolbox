"""Showing a symbol's code, or a file's outline, instead of whole files."""
import re
import subprocess
from pathlib import Path

from client import Client, ToolError
from edits import split_lines
from symbols import Symbol, extent, matching, symbols_in

MAX_LINES = 250  # longer symbols are shown as an outline
MAX_FILES = 30
MAX_SHOWN = 5
MAX_WIDTH = 140


def outline(lines: list, symbols: list, depth: int = 0) -> list:
    result = []
    for symbol in symbols:
        if symbol.is_local:
            continue
        text = lines[symbol.name_line].strip()[:MAX_WIDTH]
        start, end = symbol.range["start"]["line"] + 1, symbol.range["end"]["line"] + 1
        row = f"{start}-{end}" if end > start else str(start)
        # Several names declared on one line, such as constructor properties.
        if not result or not result[-1].endswith(f"  {text}"):
            result.append(f"{row:>9}  {'  ' * depth}{text}")
        result += outline(lines, symbol.children, depth + 1)
    return result


def shown(lines: list, path: Path, symbol: Symbol) -> str:
    first, last = extent(lines, symbol)
    head = f"{path}:{first + 1}-{last + 1}"
    if last - first >= MAX_LINES and symbol.children:
        members = "\n".join(outline(lines, symbol.children))
        return f"{head} is {last - first + 1} lines long, so this is its outline. Ask for one of its members:\n{members}"
    code = "".join(f"{n + 1}\t{lines[n].rstrip()}\n" for n in range(first, last + 1))
    return f"{head}\n{code}"


def file_outline(client: Client, path: Path) -> str:
    lines = split_lines(client.open(path))
    rows = outline(lines, symbols_in(client, path))
    return "\n".join([f"{path}, {len(lines)} lines", *(rows or ["No symbols."])])


def in_file(client: Client, path: Path, name: str, line: int = None) -> list:
    lines = split_lines(client.open(path))
    return [shown(lines, path, s) for s in matching(symbols_in(client, path), name, line)]


def candidates(root: Path, name: str, extensions) -> list:
    """Files that may declare the name, the likeliest first."""
    last = name.split(".")[-1]
    found = subprocess.run(
        ["git", "grep", "--untracked", "-zIwF", "-e", last, "--", *(f"*{e}" for e in extensions)],
        cwd=root, capture_output=True, text=True, errors="replace")
    if found.returncode > 1:
        raise ToolError(f"{root} isn't a git repository, so pass `file`.")
    declared = re.compile(
        r"\b(function\*?|class|interface|type|enum|record|namespace|object|typealias|def|fn|struct|trait|fun|const|let|va[lr]|static)"
        rf"\s+(<[^>]*>\s*)?([\w<>?]+\.)?{re.escape(last)}(?![\w$])")
    scores = {}
    for row in found.stdout.split("\n"):
        path, separator, text = row.partition("\0")
        if separator:
            scores[path] = max(scores.get(path, 0), bool(declared.search(text)))
    return [root / path for path in sorted(scores, key=lambda path: (-scores[path], path))]


def missing(name: str, looked: int, total: int) -> str:
    text = f"No symbol `{name}` in the {looked} file(s) that mention it."
    return text if looked == total else f"{text} {total - looked} more were not searched, so pass `file`."
