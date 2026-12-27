"""Keeps the tools from trusting a server about files it doesn't know."""
from pathlib import Path

from client import Client, ToolError
from profiles import PROFILES
from source_folders import WHY, place_of


def knows(client: Client, path: Path) -> bool:
    check = PROFILES[client.language].folder_check
    if not check:
        return True
    place = place_of(path)
    if place not in client.known:
        method, params, document = check.question(path)
        if document:
            client.notify("textDocument/didOpen", {"textDocument": document})
        try:
            client.known[place] = check.is_known(path, client.call(method, params))
        finally:
            if document:
                client.notify("textDocument/didClose", {"textDocument": {"uri": document["uri"]}})
    return client.known[place]


def why_unknown(language: str, what: str) -> str:
    return WHY.format(server=PROFILES[language].folder_check.server, what=what)


def refuse_if_unknown(client: Client, path: Path) -> None:
    client.open(path)
    if not knows(client, path):
        raise ToolError(f"Nothing was changed: {why_unknown(client.language, path.name)}. It would miss usages "
                        "and errors, so search the text and edit by hand, then run the build.")
