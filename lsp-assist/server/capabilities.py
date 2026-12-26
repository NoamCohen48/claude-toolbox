"""What the hub tells every server its clients can do.

Sessions and the refactoring tools share a server, so it can't depend on which
of them happened to connect first.
"""

CAPABILITIES = {
    "workspace": {
        "configuration": True,
        "applyEdit": True,
        "workspaceEdit": {
            "documentChanges": True,
            "resourceOperations": ["create", "rename", "delete"],
        },
        "fileOperations": {"willRename": True},
    },
    "textDocument": {
        "documentSymbol": {"hierarchicalDocumentSymbolSupport": True},
        # Without it, Kotlin's server reports no errors.
        "publishDiagnostics": {},
        "rename": {"prepareSupport": True},
        "codeAction": {
            "codeActionLiteralSupport": {
                "codeActionKind": {"valueSet": ["", "quickfix", "refactor", "source"]},
            },
            "dataSupport": True,
            "resolveSupport": {"properties": ["edit"]},
        },
    },
    "experimental": {"serverStatusNotification": True},
}


def merged(theirs: dict, ours: dict) -> dict:
    result = dict(theirs)
    for name, value in ours.items():
        inner = result.get(name)
        both = isinstance(value, dict) and isinstance(inner, dict)
        result[name] = merged(inner, value) if both else value
    return result


def for_client(answer: dict) -> dict:
    """The server's answer to initialize, asking clients for whole files. An edit
    by position could land in text that another client has changed since."""
    capabilities = (answer.get("result") or {}).get("capabilities")
    if not capabilities or not capabilities.get("textDocumentSync"):
        return answer
    sync = capabilities["textDocumentSync"]
    full = {**sync, "change": 1} if isinstance(sync, dict) else 1
    return {**answer, "result": {
        **answer["result"], "capabilities": {**capabilities, "textDocumentSync": full}}}


def for_server(client: dict) -> dict:
    result = merged(client, CAPABILITIES)
    # Without this one, servers watch the disk on their own.
    result["workspace"].pop("didChangeWatchedFiles", None)
    return result
