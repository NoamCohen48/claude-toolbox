"""Downloads language servers that aren't on PATH, at pinned versions."""
import fcntl
import gzip
import hashlib
import json
import os
import platform
import shutil
import subprocess
import sys
import tarfile
import tempfile
import urllib.request
from pathlib import Path

from profiles import PROFILES

HERE = Path(__file__).resolve().parent
NODE_PACKAGES = HERE / "node"
OLDEST_NODE = 22
SYSTEMS = {"Linux": "linux", "Darwin": "darwin"}
MACHINES = {"x86_64": "x64", "amd64": "x64", "aarch64": "arm64", "arm64": "arm64"}


class InstallError(Exception):
    pass


def home() -> Path:
    data = os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share"
    return Path(data) / "lsp-assist"


def say(text: str) -> None:
    print(f"lsp-assist: {text}", file=sys.stderr, flush=True)


def install(name: str, version: str, fill) -> Path:
    """The folder of one version, made by fill(folder) the first time."""
    target = home() / f"{name}-{version}"
    home().mkdir(parents=True, exist_ok=True)
    with open(home() / f"{name}.lock", "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if not target.is_dir():
            say(f"installing {name} {version} in {home()}")
            # Moved into place when complete, so a failure leaves nothing half done.
            with tempfile.TemporaryDirectory(dir=home(), prefix=".new-") as folder:
                new = Path(folder) / "files"
                new.mkdir()
                fill(new)
                new.rename(target)
    return target


def download(name: str, unpack) -> Path:
    entry = json.loads((HERE / "downloads.json").read_text())[name]
    system = f"{SYSTEMS.get(platform.system())}-{MACHINES.get(platform.machine())}"
    if system not in entry["platforms"]:
        raise InstallError(f"there is no {name} download for {system}, install it yourself")
    label, expected = entry["platforms"][system]

    def fill(folder: Path) -> None:
        archive = folder.parent / "archive"
        digest = hashlib.sha256()
        url = entry["url"].replace("{platform}", label)
        with urllib.request.urlopen(url, timeout=60) as answer, open(archive, "wb") as out:
            while block := answer.read(1 << 20):
                digest.update(block)
                out.write(block)
        if digest.hexdigest() != expected:
            raise InstallError(f"{url} doesn't match its checksum")
        unpack(archive, folder)

    return install(name, entry["version"], fill)


def untar(archive: Path, folder: Path, strip_components: int = 1) -> None:
    subprocess.run(["tar", "-xzf", archive, "-C", folder, f"--strip-components={strip_components}"],
                   check=True)


def gunzip(archive: Path, folder: Path) -> None:
    binary = folder / "rust-analyzer"
    with gzip.open(archive) as packed, open(binary, "wb") as out:
        shutil.copyfileobj(packed, out)
    binary.chmod(0o755)


def node_folder() -> Path:
    """The bin folder of a recent enough Node.js."""
    node = shutil.which("node")
    if node and shutil.which("npm"):
        version = subprocess.run([node, "--version"], capture_output=True, text=True).stdout
        if version.startswith("v") and int(version[1:].split(".")[0]) > OLDEST_NODE:
            return Path(node).parent
    return download("node", untar) / "bin"


def node_server(command: str) -> list:
    def fill(folder: Path) -> None:
        for file in ("package.json", "package-lock.json"):
            shutil.copy(NODE_PACKAGES / file, folder)
        subprocess.run(
            ["npm", "ci", "--ignore-scripts", "--no-audit", "--no-fund"],
            cwd=folder, check=True, stdout=sys.stderr,
            env={**os.environ, "PATH": f"{node_folder()}:{os.environ.get('PATH', '')}"},
        )

    lock = (NODE_PACKAGES / "package-lock.json").read_bytes()
    folder = install("node-servers", hashlib.sha256(lock).hexdigest()[:12], fill)
    return [str(node_folder() / "node"), str(folder / "node_modules/.bin" / command)]


INSTALLERS = {
    "typescript": lambda: node_server("typescript-language-server"),
    "python": lambda: node_server("pyright-langserver"),
    "rust": lambda: [str(download("rust-analyzer", gunzip) / "rust-analyzer")],
    "java": lambda: [str(download("jdtls", lambda archive, folder:
                                 untar(archive, folder, strip_components=0)) / "bin/jdtls")],
    "kotlin": lambda: [str(download("kotlin", untar) / "bin/intellij-server")],
}


def server_command(language: str) -> list:
    """The command to run: the one on PATH, else our own copy."""
    profile = PROFILES[language]
    name, *arguments = profile.command
    found = next(filter(None, map(shutil.which, (name, *profile.also))), None)
    if found and os.environ.get("LSP_ASSIST_MANAGED") != "1":
        return [found, *arguments]
    try:
        return [*INSTALLERS[language](), *arguments]
    except (OSError, subprocess.CalledProcessError) as error:
        raise InstallError(f"{name} could not be installed: {error}") from error
