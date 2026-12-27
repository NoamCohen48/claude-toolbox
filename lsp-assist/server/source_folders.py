"""Finds out whether a server knows the files in a folder.

Outside the source folders of the project it loaded, Kotlin's server still
answers, but as if there were no other files and no errors. So it gets a file
with a mistake, which only exists in its memory, to see if it finds that.
"""
import uuid
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import unquote, urlparse

USAGES = ("textDocument/references", "textDocument/implementation", "textDocument/prepareCallHierarchy",
          "callHierarchy/incomingCalls", "callHierarchy/outgoingCalls")
DEFINITION = "textDocument/definition"  # right when it finds something
WHY = ("the Kotlin server doesn't have {what} in a source folder of the project it loaded. Either the "
       "build doesn't include it, there is no build, or importing the build failed")


def place_of(path: Path) -> tuple:
    return path.parent, path.suffix


def with_mistake(path: Path) -> dict:
    """A document next to this file, to open in the server."""
    name = f"lspAssist{uuid.uuid4().hex}"
    return {"uri": (path.parent / f"{name}{path.suffix}").as_uri(), "languageId": "kotlin",
            "version": 1, "text": f'private val {name}: Int = ""\n'}


def found_it(answer: dict) -> bool:
    return bool((answer or {}).get("items"))


@dataclass(eq=False)
class Probe:
    path: Path  # the file a client asked about
    document: dict
    answer: dict = None  # the server's empty one, when that raised the question


class SourceFolders:
    """What the hub knows about them. Only good news is kept: a build can be
    added or fixed later."""

    def __init__(self):
        self.known = set()

    def probe_for(self, method: str, params) -> Probe:
        """What to ask before this request, if anything."""
        return self.probe(params) if method in USAGES else None

    def probe_after(self, method: str, params, body: dict) -> Probe:
        """What to ask before passing on this answer, if anything."""
        if method != DEFINITION or "error" in body or body.get("result"):
            return None
        return self.probe(params, body)

    def probe(self, params, answer: dict = None) -> Probe:
        uri = (params.get("textDocument") or params.get("item") or {}).get("uri", "")
        path = Path(unquote(urlparse(uri).path))
        if not uri.startswith("file:") or place_of(path) in self.known:
            return None
        return Probe(path, with_mistake(path), answer)

    def learned(self, probe: Probe, answer: dict) -> str:
        """Why the request should be refused, if so."""
        if found_it(answer):
            self.known.add(place_of(probe.path))
            return None
        why = WHY.format(what=probe.path.name)
        flaw = "It finds no definitions in other files there" if probe.answer else "It would leave out usages"
        return f"No answer, as {why}. {flaw}, so search the text instead."
