"""A short-lived client of the shared server, for one refactoring or check."""
import json
import time
from pathlib import Path
from urllib.parse import unquote, urlparse

from install import server_command
from join import join_or_start

LOADING_LIMIT = 240


class ToolError(Exception):
    """Something Claude should read, not a bug."""


def path_of(uri: str) -> Path:
    return Path(unquote(urlparse(uri).path))


def read(path: Path) -> str:
    try:
        return path.read_bytes().decode()
    except UnicodeDecodeError as error:
        raise ToolError(f"{path} is not UTF-8 text") from error
    except OSError as error:
        raise ToolError(f"{path}: {error.strerror}") from error


class Client:
    def __init__(self, language: str, root: Path, language_ids: dict, patience: float = None):
        self.language = language
        self.root = root
        self.language_ids = language_ids  # by file extension
        self.texts = {}  # path -> the text the server has
        self.last_id = 0
        self.edits = []  # sent by the server while it runs a command
        self.known = {}  # folder and extension -> whether Kotlin's server knows the files there
        self.published = {}  # latest diagnostic notification for an open file
        self.conn = join_or_start(language, root, server_command(language))
        self.conn.settimeout(patience)
        self.stream = self.conn.makefile("rb")
        self.capabilities = self.call("initialize", {
            "processId": None, "rootUri": root.as_uri(), "capabilities": {},
            "workspaceFolders": [{"uri": root.as_uri(), "name": root.name}],
        })["capabilities"]
        self.notify("initialized", {})

    def notify(self, method: str, params) -> None:
        self.send({"method": method, "params": params})

    def send(self, message: dict) -> None:
        body = json.dumps({"jsonrpc": "2.0", **message}).encode()
        self.conn.sendall(b"Content-Length: %d\r\n\r\n%s" % (len(body), body))

    def call(self, method: str, params):
        deadline = time.monotonic() + LOADING_LIMIT
        while True:
            self.last_id += 1
            self.send({"id": self.last_id, "method": method, "params": params})
            answer = self.receive()
            error = answer.get("error")
            if not error:
                return answer.get("result")
            if "still loading" not in error["message"] or time.monotonic() > deadline:
                raise ToolError(f"The language server refused: {error['message']}")

    def receive(self) -> dict:
        try:
            return self.next_answer()
        except TimeoutError as error:
            raise ToolError("The language server is still loading this project. "
                            "For now, read the file directly.") from error

    def read_message(self) -> dict:
        length = 0
        while (line := self.stream.readline()).strip():
            name, _, value = line.partition(b":")
            if name.lower() == b"content-length":
                length = int(value)
        if not line:
            raise ToolError("The language server stopped.")
        message = json.loads(self.stream.read(length))
        if message.get("method") == "workspace/applyEdit":
            self.edits.append(message["params"]["edit"])
        elif message.get("method") == "textDocument/publishDiagnostics":
            params = message["params"]
            self.published[path_of(params["uri"])] = params["diagnostics"]
        return message

    def next_answer(self) -> dict:
        """The answer to the last request."""
        while True:
            message = self.read_message()
            if message.get("id") == self.last_id and "method" not in message:
                return message

    def wait_for_diagnostics(self, path: Path, seconds: float) -> list:
        timeout = self.conn.gettimeout()
        deadline = time.monotonic() + seconds
        try:
            while path not in self.published:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise TimeoutError()
                self.conn.settimeout(remaining if timeout is None else min(timeout, remaining))
                self.read_message()
            return self.published[path]
        except TimeoutError as error:
            raise ToolError(f"The language server reported nothing for {path.name} in time.") from error
        finally:
            self.conn.settimeout(timeout)

    # Documents

    def open(self, path: Path) -> str:
        """Give the server the file as it is on disk now."""
        if path not in self.texts and path.suffix in self.language_ids:
            self.texts[path] = read(path)
            self.notify("textDocument/didOpen", {"textDocument": {
                "uri": path.as_uri(), "languageId": self.language_ids[path.suffix],
                "version": 1, "text": self.texts[path],
            }})
        return self.texts.get(path, "")

    def written(self, moves: list, texts: dict) -> None:
        """Tell the server what an edit did to the disk."""
        for old, _ in moves:
            if self.texts.pop(old, None) is not None:
                self.notify("textDocument/didClose", {"textDocument": {"uri": old.as_uri()}})
        for path, text in texts.items():
            if path in self.texts:
                self.texts[path] = text
                self.notify("textDocument/didChange", {
                    "textDocument": {"uri": path.as_uri(), "version": 2},
                    "contentChanges": [{"text": text}],
                })
        changes = [(path, 2) for path in texts]
        changes += [change for old, new in moves for change in ((old, 3), (new, 1))]
        self.notify("workspace/didChangeWatchedFiles", {
            "changes": [{"uri": path.as_uri(), "type": kind} for path, kind in changes]})
