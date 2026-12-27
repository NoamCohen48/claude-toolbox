"""Whether Kotlin's server knows a file.

Outside the source folders of the project it loaded, it still answers, but as if
there were no other files and no errors.
"""
import uuid
from pathlib import Path

from client import Client, ToolError

MISTAKE = 'private val {name}: Int = ""\n'
WHY = ("the Kotlin server doesn't have {what} in a source folder of the project it loaded. Either the "
       "build doesn't include it, there is no build, or importing the build failed")


def knows(client: Client, path: Path) -> bool:
    """See if the server finds a mistake in a file next to this one, which only
    exists in its memory."""
    place = (path.parent, path.suffix)
    if client.language != "kotlin":
        return True
    if place not in client.known:
        name = f"lspAssist{uuid.uuid4().hex}"
        document = {"uri": (path.parent / f"{name}{path.suffix}").as_uri()}
        client.notify("textDocument/didOpen", {"textDocument": {
            **document, "languageId": "kotlin", "version": 1, "text": MISTAKE.format(name=name)}})
        try:
            answer = client.call("textDocument/diagnostic", {"textDocument": document})
        finally:
            client.notify("textDocument/didClose", {"textDocument": document})
        client.known[place] = bool((answer or {}).get("items"))
    return client.known[place]


def refuse_if_unknown(client: Client, path: Path) -> None:
    if not knows(client, path):
        raise ToolError(f"Nothing was changed: {WHY.format(what=path.name)}. It would miss usages and "
                        "errors, so search the text and edit by hand, then run the build.")
