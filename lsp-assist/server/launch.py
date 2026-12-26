"""How a language server process is started."""
import os
import subprocess
from pathlib import Path

from build_files import git

INSIDE = "LSP_ASSIST_INSIDE"  # set for the servers we start


def environment(kotlin_root: Path = None) -> dict:
    # Worktrees have no local.properties, and Android imports fail without an SDK.
    sdk = Path.home() / "Android/Sdk"
    android = {"ANDROID_HOME": str(sdk)} if sdk.is_dir() else {}
    env = {**android, **os.environ, INSIDE: "1"}
    if kotlin_root is None:
        return env
    try:
        configured = git(kotlin_root, "config", "--local", "--get",
                         "lsp-assist.kotlin-android-sdk").strip()
    except (OSError, subprocess.CalledProcessError):
        return env
    sdk = Path(configured).expanduser()
    if sdk.is_absolute() and sdk.is_dir():
        env.update(ANDROID_HOME=str(sdk), ANDROID_SDK_ROOT=str(sdk))
    return env


def cache_dir(name: str) -> Path:
    cache = Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache")
    return cache / "lsp-assist" / name


def with_cache(command: list, name: str) -> list:
    """Kotlin's server keeps its index in a new temporary folder unless told where."""
    if Path(command[0]).name != "intellij-server":
        return command
    return [*command, f"--system-path={cache_dir(name)}"]
