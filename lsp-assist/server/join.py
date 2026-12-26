"""The per-session side: find or start the project's daemon, then copy bytes."""
import fcntl
import hashlib
import os
import socket
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

from install import InstallError, server_command
from launch import INSIDE, environment, java_command
from profiles import PROFILES, Profile

HELLO = b"ok\n"  # sent by the daemon to each client it has accepted
START_TIMEOUT = 15


def project_root(profile: Profile, cwd: Path) -> Path:
    """The outermost project folder around cwd in its git checkout, else the
    checkout (each worktree is its own). Outside git, use a project marker or cwd."""
    marked = cwd
    for folder in (cwd, *cwd.parents):
        if any((folder / name).exists() for name in profile.markers):
            marked = folder
        if (folder / ".git").exists():
            has_marker = any((marked / name).exists() for name in profile.markers)
            return marked if has_marker else folder
    return marked


def connect(path: Path):
    conn = socket.socket(socket.AF_UNIX)
    try:
        conn.settimeout(5)
        conn.connect(str(path))
        # A daemon that is shutting down accepts nobody, so gives no hello.
        if conn.recv(len(HELLO)) == HELLO:
            conn.settimeout(None)
            return conn
    except OSError:
        pass
    conn.close()
    return None


def runtime_dir() -> Path:
    base = os.environ.get("XDG_RUNTIME_DIR")
    folder = Path(base) / "lsp-assist" if base else Path.home() / ".cache/lsp-assist/run"
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    return folder


def join_or_start(language: str, root: Path, command: list) -> socket.socket:
    # A new server version gets a new daemon. A new plugin version joins the
    # running one, which keeps its loaded project.
    identity = "\0".join([language, str(root), os.path.realpath(command[0]), *command[1:]])
    name = f"{language}-{hashlib.sha256(identity.encode()).hexdigest()[:16]}"
    sock = runtime_dir() / f"{name}.sock"

    # The lock stops two sessions that open together from starting two servers.
    with open(sock.with_suffix(".lock"), "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if conn := connect(sock):
            return conn
        with open(sock.with_suffix(".log"), "w") as log:
            daemon = subprocess.Popen(
                [sys.executable, str(Path(__file__).resolve().parent / "daemon.py"), language, str(root), str(sock), *command],
                stdin=subprocess.DEVNULL, stdout=log, stderr=log,
                cwd=root, start_new_session=True,
            )
        deadline = time.monotonic() + START_TIMEOUT
        while time.monotonic() < deadline and daemon.poll() is None:
            if conn := connect(sock):
                return conn
            time.sleep(0.05)
    raise RuntimeError(f"the shared server did not start, see {sock.with_suffix('.log')}")


def bridge(conn: socket.socket) -> None:
    client_left = threading.Event()

    def to_daemon():
        try:
            while data := os.read(0, 65536):
                conn.sendall(data)
        except OSError:
            pass
        client_left.set()
        try:
            conn.shutdown(socket.SHUT_WR)
        except OSError:
            pass

    threading.Thread(target=to_daemon, daemon=True).start()
    try:
        while data := conn.recv(65536):
            while data:
                data = data[os.write(1, data):]
    except OSError:
        pass
    # Losing the server is an error the client should see.
    os._exit(0 if client_left.wait(1) else 1)


def main(language: str) -> None:
    profile = PROFILES[language]
    if os.environ.get(INSIDE):
        sys.exit("lsp-assist: the language server command leads back to lsp-assist")
    try:
        command = server_command(language)
    except InstallError as error:
        sys.exit(f"lsp-assist: {error}")
    if os.environ.get("LSP_SHARED") != "0":
        try:
            conn = join_or_start(language, project_root(profile, Path.cwd().resolve()), command)
        except (OSError, RuntimeError) as error:
            print(f"lsp-assist: not sharing: {error}", file=sys.stderr)
        else:
            bridge(conn)
    if language == "java":
        with tempfile.TemporaryDirectory(prefix="lsp-assist-jdtls-") as folder:
            sys.exit(subprocess.call(java_command(command, Path(folder)), env=environment()))
    os.execve(command[0], command, environment())
