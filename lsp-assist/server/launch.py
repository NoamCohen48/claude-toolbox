"""How a language server process is started."""
import os
from pathlib import Path

INSIDE = "LSP_ASSIST_INSIDE"  # set for the servers we start


def environment() -> dict:
    # Worktrees have no local.properties, and Android imports fail without an SDK.
    sdk = Path.home() / "Android/Sdk"
    android = {"ANDROID_HOME": str(sdk)} if sdk.is_dir() else {}
    return {**android, **os.environ, INSIDE: "1"}


def with_cache(command: list, name: str) -> list:
    """Kotlin's server keeps its index in a new temporary folder unless told where."""
    if Path(command[0]).name != "intellij-server":
        return command
    cache = Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache")
    return [*command, f"--system-path={cache / 'lsp-assist' / name}"]
