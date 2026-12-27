"""Routes messages between many clients and one server."""
import asyncio
import os
from dataclasses import dataclass
from pathlib import Path

from capabilities import for_client, for_server
from disk_changes import DiskChanges
from documents import Documents, key
from gradle_model import GradleModel
from profiles import Profile
from source_folders import Probe, SourceFolders
from wire import send

HOLD_LIMIT = 50  # Claude Code drops a request after 60 seconds
CONTENT_MODIFIED = -32801
CANCELLED = -32800
REQUEST_FAILED = -32803
# These need one file, so are right before the project has loaded.
SINGLE_FILE = ("textDocument/documentSymbol",)
EVENTS_LIMIT = 10  # seconds for the server to take in changed files
STILL_LOADING = "The project is still loading. Retry this request."
GRADLE_RELOAD = "lsp-assist/gradle-reload"
GRADLE_EXPORT = "lsp-assist/gradle-export"


def index_folder(answer: dict):
    """Where Kotlin's server says it keeps its index."""
    experimental = ((answer.get("result") or {}).get("capabilities") or {}).get("experimental")
    index = experimental.get("indexDir") if isinstance(experimental, dict) else None
    return index if isinstance(index, str) else None


@dataclass(eq=False)
class Client:
    writer: asyncio.StreamWriter


@dataclass(eq=False)
class Request:
    client: Client
    id: object  # the client's own id
    method: str
    params: object
    retries: int = 3
    sent_as: int = None
    timer: asyncio.TimerHandle = None
    probe: Probe = None  # what the server is asked first


class Hub:
    def __init__(self, profile: Profile, root: Path, server: asyncio.StreamWriter,
                 gradle: GradleModel = None):
        self.profile = profile
        self.root = root
        self.server = server
        self.gradle = gradle
        self.on_index = None  # called with the folder of the server's index
        self.import_tool = None
        self.reloading = False
        self.index_initialize = None
        self.clients = set()
        self.documents = Documents(self.notify)
        self.disk = DiskChanges(root, profile.watched) if profile.watched else None
        self.folders = SourceFolders(profile.folder_check) if profile.folder_check else None
        self.is_ready = profile.ready is None
        self.held = []
        self.sent = {}  # our id -> Request
        self.last_id = 0
        self.initialize = None  # the server's answer, for later clients
        self.awaiting_initialize = []
        self.is_initialized = False
        self.early = []  # messages for the server before it is initialized

    def join(self, writer) -> Client:
        client = Client(writer)
        self.clients.add(client)
        return client

    def leave(self, client: Client) -> None:
        self.clients.discard(client)
        self.documents.left(client)
        self.awaiting_initialize = [r for r in self.awaiting_initialize if r.client is not client]
        for request in [r for r in [*self.held, *self.sent.values()] if r.client is client]:
            self.cancel(request)

    # From a client

    def from_client(self, client: Client, message: dict) -> None:
        method, params = message.get("method"), message.get("params")
        if method is None:
            return  # an answer to a request we never pass on
        if "id" in message:
            self.on_request(Request(client, message["id"], method, params))
        elif method == "textDocument/didOpen":
            document = self.documents.opened(client, params)
            if document.diagnostics:
                send(client.writer, document.diagnostics)
        elif method == "textDocument/didChange":
            self.documents.changed(params)
        elif method == "textDocument/didClose":
            self.documents.closed(client, params["textDocument"]["uri"])
        elif method == "$/cancelRequest":
            for request in [*self.held, *self.sent.values()]:
                if request.client is client and request.id == params["id"]:
                    self.cancel(request)
                    self.answer(request, error=(CANCELLED, "cancelled"))
        elif method == "workspace/didChangeWatchedFiles" and self.disk:
            self.send_disk_changes(self.disk.ended(params["changes"]))
        elif method not in ("initialized", "$/setTrace"):
            self.notify(method, params)

    def on_request(self, request: Request) -> None:
        if request.method == "initialize":
            self.on_initialize(request)
        elif request.method == "shutdown":
            self.answer(request, result=None)
        else:
            self.refresh_gradle()
            self.report_disk_changes()
            if self.can_look_up() or request.method in SINGLE_FILE:
                self.documents.refresh()
                self.pass_on(request)
            else:
                self.hold(request)

    def can_look_up(self) -> bool:
        return self.is_ready and not (self.disk and self.disk.awaited)

    def report_disk_changes(self) -> None:
        if not self.disk or not self.can_look_up():
            return
        if events := self.disk.batch():
            self.send_disk_changes(events)

    def send_disk_changes(self, events: list) -> None:
        self.notify("workspace/didChangeWatchedFiles", {"changes": events})
        asyncio.get_running_loop().call_later(EVENTS_LIMIT, self.disk_changes_done, self.disk.awaited)

    def disk_changes_done(self, uri: str) -> bool:
        """Whether this ends the wait for the server to take in changed files."""
        if not self.disk or not self.disk.is_answer(uri):
            return False
        self.report_disk_changes()  # there may be more by now
        if self.can_look_up():
            self.release()
        return True

    def on_initialize(self, request: Request) -> None:
        if self.initialize:
            send(request.client.writer, {"id": request.id, **self.initialize})
            return
        self.awaiting_initialize.append(request)
        if len(self.awaiting_initialize) > 1 or self.last_id:
            return
        params = request.params
        options = params.get("initializationOptions") or {}
        if self.gradle:
            if options:
                self.gradle = None  # explicit editor configuration takes precedence
            else:
                options = self.gradle.options()
        self.last_id += 1
        uri = self.root.as_uri()
        message = {"id": self.last_id, "method": "initialize", "params": {
            **params,
            "processId": os.getpid(),
            "rootPath": str(self.root),
            "rootUri": uri,
            "workspaceFolders": [{"uri": uri, "name": self.root.name}],
            "initializationOptions": {
                **options, **self.profile.options},
            "capabilities": for_server(params.get("capabilities") or {}),
        }}
        if self.gradle and "fromWorkspace" in options:
            self.index_initialize = message
        send(self.server, message)

    def restart_without_index_copy(self, server: asyncio.StreamWriter) -> None:
        message, self.index_initialize = self.index_initialize, None
        message["params"]["initializationOptions"].pop("fromWorkspace")
        self.server = server
        send(self.server, message)

    # To the server

    def notify(self, method: str, params) -> None:
        self.to_server({"method": method, "params": params})

    def to_server(self, message: dict) -> None:
        if self.is_initialized:
            send(self.server, message)
        else:
            self.early.append(message)

    def pass_on(self, request: Request) -> None:
        request.probe = self.folders.probe_for(request.method, request.params) if self.folders else None
        if request.probe:
            self.start_probe(request)
        else:
            self.ask(request, request.method, request.params)

    def ask(self, request: Request, method: str, params) -> None:
        self.last_id += 1
        request.sent_as = self.last_id
        self.sent[self.last_id] = request
        self.to_server({"id": self.last_id, "method": method, "params": params})

    def start_probe(self, request: Request) -> None:
        if request.probe.document:
            self.notify("textDocument/didOpen", {"textDocument": request.probe.document})
        self.ask(request, request.probe.method, request.probe.params)

    def end_probe(self, request: Request) -> None:
        if request.probe.document:
            self.notify("textDocument/didClose", {"textDocument": {"uri": request.probe.document["uri"]}})

    def on_probed(self, request: Request, answer) -> None:
        if not self.can_look_up():  # the project is loading again
            self.hold(request)
        elif refusal := self.folders.learned(request.probe, answer):
            self.answer(request, error=(REQUEST_FAILED, refusal))
        elif request.probe.answer:
            send(request.client.writer, {"id": request.id, **request.probe.answer})
        else:
            self.pass_on(request)

    def hold(self, request: Request) -> None:
        self.held.append(request)
        request.timer = asyncio.get_running_loop().call_later(HOLD_LIMIT, self.give_up, request)

    def give_up(self, request: Request) -> None:
        if request in self.held:
            self.held.remove(request)
            self.answer(request, error=(REQUEST_FAILED, STILL_LOADING))

    def release(self) -> None:
        held, self.held = self.held, []
        if held:
            self.documents.refresh()
        for request in held:
            request.timer.cancel()
            self.pass_on(request)

    def cancel(self, request: Request) -> None:
        if request in self.held:
            self.held.remove(request)
            request.timer.cancel()
        elif self.sent.pop(request.sent_as, None):
            self.notify("$/cancelRequest", {"id": request.sent_as})
            if request.probe:
                self.end_probe(request)

    # From the server

    def from_server(self, message: dict) -> None:
        method = message.get("method")
        if self.gradle and self.gradle_message(message):
            return
        if self.profile.ready and (ready := self.profile.ready(message)) is not None:
            self.is_ready = ready
            self.report_disk_changes()
            if self.can_look_up():
                self.release()
        if method is None:
            self.on_answer(message)
        elif "id" in message:
            self.answer_server(message)
        elif method == "textDocument/publishDiagnostics":
            self.on_diagnostics(message)
        # Progress, logs and popups concern no client in particular.

    def refresh_gradle(self) -> None:
        if self.is_ready and self.gradle and self.gradle.cached is not None:
            if self.gradle.outdated():
                self.reload_gradle()

    def reload_gradle(self) -> None:
        self.is_ready = False
        self.reloading = True
        self.import_tool = None
        self.gradle.cached = None
        self.folders = SourceFolders(self.profile.folder_check)
        self.gradle.key = self.gradle.fingerprint()
        for document in self.documents.open_files.values():
            document.diagnostics = None
        self.to_server({"id": GRADLE_RELOAD, "method": "intellij/reloadWorkspace",
                        "params": {"initializationOptions": {}}})

    def gradle_message(self, message: dict) -> bool:
        method = message.get("method")
        if method == "intellij/workspaceImportState":
            params = message["params"]
            if params.get("phase") == "FINISHED":
                folders = params.get("folders", [])
                if folders and all(folder.get("status") == "SUCCESS" for folder in folders):
                    tools = {folder.get("tool") for folder in folders}
                    self.import_tool = next(iter(tools)) if len(tools) == 1 else None
        elif method == "intellij/ready-for-test":
            if self.reloading:
                return True
            if self.gradle.cached is not None:
                if self.import_tool != "json" or self.gradle.outdated():
                    self.reload_gradle()
                    return True
                if self.gradle.index:
                    self.gradle.index.ready(self.gradle.cached_model)
            elif self.import_tool == "gradle":
                self.export_gradle()
        elif method is None and message.get("id") == GRADLE_RELOAD:
            self.reloading = False
            if "error" not in message and self.import_tool == "gradle":
                self.is_ready = True
                self.release()
                self.export_gradle()
            else:
                print("Kotlin: Gradle reload failed. Restart the language server to retry.", flush=True)
            return True
        elif method is None and message.get("id") == GRADLE_EXPORT:
            if "error" not in message:
                try:
                    self.gradle.exported()
                except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
                    print(f"Kotlin: could not save Gradle model: {error}", flush=True)
            return True
        return False

    def export_gradle(self) -> None:
        if not self.gradle.key:
            return
        try:
            arguments = self.gradle.start_export()
        except OSError as error:
            print(f"Kotlin: could not prepare Gradle model export: {error}", flush=True)
            return
        self.to_server({"id": GRADLE_EXPORT, "method": "workspace/executeCommand",
                        "params": {"command": "exportWorkspace", "arguments": arguments}})

    def on_answer(self, message: dict) -> None:
        body = {k: message[k] for k in ("result", "error") if k in message}
        if not self.is_initialized:
            self.on_initialized(body)
            return
        request = self.sent.pop(message["id"], None)
        if not request:
            return
        if request.probe:
            self.end_probe(request)
        # A file changed while the server was working on it.
        if body.get("error", {}).get("code") == CONTENT_MODIFIED and request.retries:
            request.retries -= 1
            asyncio.get_running_loop().call_later(0.3, self.retry, request)
            return
        if request.probe and "error" not in body:
            self.on_probed(request, body.get("result"))
            return
        if self.folders and not request.probe:
            request.probe = self.folders.probe_after(request.method, request.params, body)
            if request.probe:
                self.start_probe(request)
                return
        send(request.client.writer, {"id": request.id, **body})

    def retry(self, request: Request) -> None:
        if request.client in self.clients:
            self.on_request(request)

    def on_initialized(self, body: dict) -> None:
        self.initialize = body = for_client(body)
        self.index_initialize = None
        if self.on_index and (index := index_folder(body)):
            self.on_index(index)
        if self.gradle and self.gradle.index:
            self.gradle.index.initialized(body)
        self.is_initialized = True
        for request in self.awaiting_initialize:
            send(request.client.writer, {"id": request.id, **body})
        self.awaiting_initialize = []
        self.notify("initialized", {})
        early, self.early = self.early, []
        for message in early:
            self.to_server(message)

    def on_diagnostics(self, message: dict) -> None:
        params = message["params"]
        if self.disk_changes_done(params["uri"]):
            return
        params.pop("version", None)  # ours, unknown to clients
        if document := self.documents.open_files.get(key(params["uri"])):
            document.diagnostics = {"method": message["method"], "params": params}
            for client in document.clients:
                send(client.writer, document.diagnostics)

    def answer_server(self, message: dict) -> None:
        result = None
        if message["method"] == "workspace/configuration":
            settings = self.profile.settings(self.root)
            result = [settings.get(item.get("section")) for item in message["params"]["items"]]
        elif message["method"] == "workspace/applyEdit":
            result = {"applied": self.hand_over_edit(message["params"])}
        send(self.server, {"id": message["id"], "result": result})

    def hand_over_edit(self, params: dict) -> bool:
        """Give an edit that a command makes to the client that ran the command."""
        for request in self.sent.values():
            if request.method == "workspace/executeCommand":
                send(request.client.writer, {"method": "workspace/applyEdit", "params": params})
                return True
        return False

    # To a client

    def answer(self, request: Request, result=None, error=None) -> None:
        body = {"error": {"code": error[0], "message": error[1]}} if error else {"result": result}
        send(request.client.writer, {"id": request.id, **body})
