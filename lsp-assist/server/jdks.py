"""The JDKs on this computer. Eclipse's Java server uses the one that fits a
project, and runs Gradle with one that Gradle supports, but has to be told."""
import os
import re
from pathlib import Path

HOME = Path.home()
PLACES = (
    (HOME / ".gradle/jdks", "*"),
    (HOME / ".sdkman/candidates/java", "*"),
    (HOME / ".jdks", "*"),
    (HOME / ".local/share/mise/installs/java", "*"),
    (HOME / ".asdf/installs/java", "*"),
    (Path("/usr/lib/jvm"), "*"),
    (HOME / ".gradle/jdks", "*/*/Contents/Home"),
    (Path("/Library/Java/JavaVirtualMachines"), "*/Contents/Home"),
)


def version_of(home: Path):
    """The major version of a full JDK, else None."""
    try:
        found = re.search(r'^JAVA_VERSION="(?:1\.)?(\d+)', (home / "release").read_text(), re.M)
    except OSError:
        return None
    return int(found[1]) if found and (home / "bin/javac").exists() else None


def installed(places=PLACES) -> dict:
    """One JDK for each major version, JAVA_HOME's first."""
    homes = [Path(os.environ["JAVA_HOME"])] if os.environ.get("JAVA_HOME") else []
    for folder, pattern in places:
        homes += sorted(folder.glob(pattern))
    found = {}
    for home in homes:
        if version := version_of(home):
            found.setdefault(version, home)
    return dict(sorted(found.items()))


def runtimes(jdks: dict) -> list:
    """As JDT LS wants them, under Eclipse's names for the versions."""
    return [{"name": f"JavaSE-{version}" if version > 8 else f"JavaSE-1.{version}", "path": str(home)}
            for version, home in jdks.items()]


def java_options() -> dict:
    return {"settings": {"java": {
        # Building in the background would write class files into the project.
        "autobuild": {"enabled": False},
        "configuration": {
            "updateBuildConfiguration": "automatic",
            "runtimes": runtimes(installed()),
        },
    }}}
