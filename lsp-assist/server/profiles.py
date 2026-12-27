"""What differs between the language servers.

Each of them answers lookups before it has loaded the project, with only part
of the results and no warning. `ready` spots the message that ends that phase.
"""
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Optional

from jdks import java_options
from source_folders import JavaCheck, KotlinCheck


@dataclass(frozen=True)
class Profile:
    command: list
    # Other names the command may have on PATH, tried after it.
    also: tuple = ()
    # Files that mark a project, for a session started inside a larger repo.
    markers: tuple = ()
    options: dict = field(default_factory=dict)
    # True: loaded, False: loading again, None: the message says neither.
    # Without `ready`, the server itself makes lookups wait.
    ready: Optional[Callable[[dict], Optional[bool]]] = None
    # The settings the server asks for, by section, for a project folder.
    settings: Callable[[Path], dict] = lambda root: {}
    # For a server that doesn't watch the disk: endings of the files to report.
    watched: tuple = ()
    # For a server that gives incomplete usages for files outside the project:
    # how to find out whether it knows a file.
    folder_check: Optional[type] = None


def pyright_ready(message: dict) -> Optional[bool]:
    if message.get("method") != "window/logMessage":
        return None
    text = message["params"]["message"]
    return True if re.match(r"(Found \d+|No) source files?", text) else None


def python_settings(root: Path) -> dict:
    """The project's own environment, where its dependencies are."""
    for folder in (".venv", "venv"):
        python = root / folder / "bin/python"
        if python.exists():
            return {"python": {"pythonPath": str(python)}}
    return {}


def rust_ready(message: dict) -> Optional[bool]:
    if message.get("method") != "experimental/serverStatus":
        return None
    return message["params"]["quiescent"]


def java_ready(message: dict) -> Optional[bool]:
    if message.get("method") == "language/status" and message["params"].get("type") == "ServiceReady":
        return True
    return None


def kotlin_ready(message: dict) -> Optional[bool]:
    return True if message.get("method") == "intellij/ready-for-test" else None


PROFILES = {
    "typescript": Profile(
        command=["typescript-language-server", "--stdio"],
        # By default a second, single-file server answers during loading.
        options={"tsserver": {"useSyntaxServer": "never"}},
    ),
    "python": Profile(
        command=["pyright-langserver", "--stdio"],
        markers=("pyrightconfig.json", "pyproject.toml"),
        ready=pyright_ready,
        settings=python_settings,
    ),
    "rust": Profile(
        command=["rust-analyzer"],
        markers=("Cargo.toml",),
        ready=rust_ready,
    ),
    "java": Profile(
        command=["jdtls"],
        markers=("pom.xml", "settings.gradle", "settings.gradle.kts",
                 "build.gradle", "build.gradle.kts", ".project"),
        options=java_options(),
        watched=(".java", ".gradle", ".gradle.kts", ".properties", ".versions.toml", "pom.xml"),
        ready=java_ready,
        folder_check=JavaCheck,
    ),
    # Its own --multi-client mode loads the project again for every client.
    "kotlin": Profile(
        command=["intellij-server", "--stdio"],
        also=("kotlin-lsp",),
        ready=kotlin_ready,
        folder_check=KotlinCheck,
    ),
}
