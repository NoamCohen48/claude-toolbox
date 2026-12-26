"""The files clients have open, merged into one view for the server.

The server may see each file opened once, with rising version numbers, however
many clients open it. Agents also change files without telling the server (a
shell command, a git checkout), so open files are compared with the disk.
"""
import os
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import unquote, urlparse


def key(uri: str) -> str:
    return unquote(uri)  # servers and clients escape differently


def stamp(uri: str):
    try:
        info = os.stat(unquote(urlparse(uri).path))
    except OSError:
        return None
    return info.st_mtime_ns, info.st_size


@dataclass
class Document:
    uri: str
    language: str
    version: int
    disk: object  # None while the file is missing, and closed for the server
    clients: set = field(default_factory=set)
    diagnostics: dict = None


class Documents:
    def __init__(self, notify):
        self.notify = notify  # notify(method, params) reaches the server
        self.open_files = {}

    def opened(self, client, params: dict) -> Document:
        item = params["textDocument"]
        document = self.open_files.get(key(item["uri"]))
        if document and document.disk:
            self.replace(document, item["text"])
        elif document:
            self.open(document, item["text"])
        else:
            document = Document(item["uri"], item["languageId"], 0, None)
            self.open_files[key(item["uri"])] = document
            self.open(document, item["text"])
        document.clients.add(client)
        return document

    def changed(self, params: dict) -> None:
        document = self.open_files.get(key(params["textDocument"]["uri"]))
        if document and document.disk:
            self.change(document, params["contentChanges"])

    def closed(self, client, uri: str) -> None:
        document = self.open_files.get(key(uri))
        if not document:
            return
        document.clients.discard(client)
        if not document.clients:
            del self.open_files[key(uri)]
            if document.disk:
                self.close(document)

    def left(self, client) -> None:
        for document in list(self.open_files.values()):
            if client in document.clients:
                self.closed(client, document.uri)

    def refresh(self) -> None:
        """Send the server what changed on disk since it was last told."""
        for document in self.open_files.values():
            now = stamp(document.uri)
            if now == document.disk:
                continue
            if now is None:
                document.disk = None
                self.close(document)
                continue
            path = Path(unquote(urlparse(document.uri).path))
            text = path.read_text(errors="replace")
            if document.disk is None:
                self.open(document, text)
            else:
                self.replace(document, text)

    def open(self, document: Document, text: str) -> None:
        document.version += 1
        document.disk = stamp(document.uri)
        self.notify("textDocument/didOpen", {"textDocument": {
            "uri": document.uri, "languageId": document.language,
            "version": document.version, "text": text,
        }})

    def close(self, document: Document) -> None:
        self.notify("textDocument/didClose", {"textDocument": {"uri": document.uri}})

    def replace(self, document: Document, text: str) -> None:
        self.change(document, [{"text": text}])

    def change(self, document: Document, changes: list) -> None:
        document.version += 1
        document.disk = stamp(document.uri)
        self.notify("textDocument/didChange", {
            "textDocument": {"uri": document.uri, "version": document.version},
            "contentChanges": changes,
        })
