"""Keeps the tools from trusting Kotlin's server about files it doesn't know."""
from pathlib import Path

from client import Client, ToolError
from source_folders import WHY, found_it, place_of, with_mistake


def knows(client: Client, path: Path) -> bool:
    if client.language != "kotlin":
        return True
    place = place_of(path)
    if place not in client.known:
        document = with_mistake(path)
        only_uri = {"textDocument": {"uri": document["uri"]}}
        client.notify("textDocument/didOpen", {"textDocument": document})
        try:
            client.known[place] = found_it(client.call("textDocument/diagnostic", only_uri))
        finally:
            client.notify("textDocument/didClose", only_uri)
    return client.known[place]


def refuse_if_unknown(client: Client, path: Path) -> None:
    if not knows(client, path):
        raise ToolError(f"Nothing was changed: {WHY.format(what=path.name)}. It would miss usages and "
                        "errors, so search the text and edit by hand, then run the build.")
