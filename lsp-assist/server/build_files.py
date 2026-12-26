"""Build inputs used by the opt-in Kotlin Gradle model cache."""
import hashlib
import os
import shutil
import subprocess
from pathlib import Path, PurePosixPath

NAMES = {"gradle.properties", "gradle-wrapper.properties", "gradle-daemon-jvm.properties"}
SETTINGS = {"settings.gradle", "settings.gradle.kts"}
SUFFIXES = (".gradle", ".gradle.kts", ".versions.toml", ".lockfile")
ENV = {"JAVA_HOME", "ANDROID_HOME", "ANDROID_SDK_ROOT", "GRADLE_USER_HOME",
       "GRADLE_OPTS", "JAVA_OPTS", "JAVA_TOOL_OPTIONS", "JDK_JAVA_OPTIONS"}


def git(root: Path, *args: str) -> str:
    return subprocess.run(["git", *args], cwd=root, capture_output=True,
                          check=True, text=True, errors="surrogateescape").stdout


def fingerprint(root: Path, env: dict) -> str:
    listed = git(root, "ls-files", "-z", "--cached", "--others", "--exclude-standard")
    files = sorted({PurePosixPath(name) for name in listed.split("\0")
                    if name and (root / name).exists()})
    inside = {path.parent for path in files if path.name in SETTINGS} - {PurePosixPath(".")}
    inside.update(map(PurePosixPath, ("buildSrc", "gradle")))
    digest = hashlib.sha256()

    def add(name: str, value: bytes) -> None:
        digest.update(os.fsencode(name) + b"\0" + str(len(value)).encode() + b"\0" + value)

    def add_file(name: str, path: Path) -> None:
        if path.is_file():
            add(name, path.read_bytes())

    source_folders = set()
    for path in files:
        if (path.name in NAMES or path.suffix == ".toml" or str(path).endswith(SUFFIXES)
                or inside.intersection(path.parents)):
            add_file(str(path), root / path)
        parts = path.parts
        if "src" in parts[:-3]:
            source_folders.add("/".join(parts[:parts.index("src") + 3]))
    for name in sorted(source_folders):
        add("source", os.fsencode(name))

    home = Path(env.get("GRADLE_USER_HOME") or Path.home() / ".gradle")
    for path in [home / "gradle.properties", home / "init.gradle", home / "init.gradle.kts",
                 *sorted((home / "init.d").glob("*"))]:
        add_file(str(path), path)
    add_file("local.properties", root / "local.properties")
    for name, value in sorted(env.items()):
        if name in ENV or name.startswith("ORG_GRADLE_PROJECT_"):
            add(name, os.fsencode(value))
    java = shutil.which("java", path=env.get("PATH"))
    if java:
        add("java", os.fsencode(Path(java).resolve()))
    return digest.hexdigest()


def generated_roots(root: Path, modules: set) -> list:
    """Gradle may omit generated sources that don't exist in an unbuilt checkout."""
    found = []
    for module in sorted(modules):
        for name in ("generated", "generated-sources"):
            folder = root / module / "build" / name
            if folder.is_dir():
                for current, dirs, _ in os.walk(folder):
                    dirs.sort()
                    found.append(str(Path(current).relative_to(root)))
    return found
