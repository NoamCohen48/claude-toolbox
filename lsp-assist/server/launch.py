"""How a language server process is started."""
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

from jdks import installed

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


# Without it, Eclipse's own project files end up in the user's project.
KEEP_OUT = "--jvm-arg=-Djava.import.generatesMetadataFilesAtProjectRoot=false"


def java_command(command: list, state: Path) -> list:
    """Give Eclipse its own data directory and a JDK that can run the server."""
    override = os.environ.get("JDTLS_JAVA_HOME")
    home = os.environ.get("JAVA_HOME")
    candidates = [str(Path(override).expanduser() / "bin/java")] if override else [
        str(Path(home) / "bin/java") if home else None, shutil.which("java"),
        *(str(jdk / "bin/java") for jdk in reversed(installed().values()))]
    for java in filter(None, candidates):
        try:
            output = subprocess.check_output([java, "-version"], stderr=subprocess.STDOUT, text=True)
        except (OSError, subprocess.CalledProcessError):
            continue
        version = re.search(r'version "(\d+)', output)
        if version and int(version[1]) >= 21:
            return [*command, "--java-executable", java, KEEP_OUT, "-data", str(state / "workspace")]
    sys.exit("lsp-assist: JDT LS needs a JDK 21 or newer. Set JDTLS_JAVA_HOME to its installation.")


def forget(name: str) -> None:
    """Remove JDT LS's workspace. It trusts an old one without checking what
    changed since, and then leaves out usages without a warning."""
    shutil.rmtree(cache_dir(name), ignore_errors=True)


def with_cache(command: list, name: str) -> list:
    """Keep Kotlin's index and JDT LS's workspace separate for each checkout."""
    server = Path(command[0]).name
    if server == "jdtls":
        return java_command(command, cache_dir(name))
    if server != "intellij-server":
        return command
    return [*command, f"--system-path={cache_dir(name)}"]
