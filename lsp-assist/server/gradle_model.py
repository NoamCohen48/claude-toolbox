"""Reuse a Gradle import in the same checkout or a matching git worktree."""
import hashlib
import json
import os
import re
import subprocess
from pathlib import Path

from build_files import fingerprint, generated_roots, git
from gradle_accessors import missing_accessors, restore, snapshots
from worktree_index import WorktreeIndex, write_json

ROOT = "<LSP_ASSIST_PROJECT>"
KEEP = 30


def replace_paths(value, pattern, replacement):
    if isinstance(value, str):
        return pattern.sub(lambda _: replacement, value)
    if isinstance(value, list):
        return [replace_paths(item, pattern, replacement) for item in value]
    if isinstance(value, dict):
        return {key: replace_paths(item, pattern, replacement) for key, item in value.items()}
    return value


def path_pattern(path: str):
    return re.compile(re.escape(path) + r'(?=/|$)')


def roots(model: dict) -> set:
    paths = {entry["path"] for lib in model["libraries"] for entry in lib["roots"]}
    paths.update(sdk["homePath"] for sdk in model["sdks"])
    for module in model["modules"]:
        for content in module["contentRoots"]:
            paths.add(content["path"])
            paths.update(folder["path"] for folder in content.get("sourceRoots", []))
    return paths


def layout(model: dict, root: Path) -> dict:
    paths = roots(model)
    local = {path[len(ROOT):].lstrip("/") for path in paths
             if path == ROOT or path.startswith(ROOT + "/")}
    modules = {module["externalProjectPath"][len(ROOT):].lstrip("/")
               for module in model["modules"]
               if module.get("externalProjectPath") == ROOT
               or (module.get("externalProjectPath") or "").startswith(ROOT + "/")}
    return {"roots": {name: (root / name).exists() for name in sorted(local)},
            "generated": generated_roots(root, modules)}


class GradleModel:
    @classmethod
    def open(cls, root: Path, state: Path, command: list, env: dict):
        if Path(command[0]).name != "intellij-server":
            return None
        if not any((root / name).is_file() for name in ("settings.gradle", "settings.gradle.kts")):
            return None
        try:
            if git(root, "config", "--local", "--bool", "--get",
                   "lsp-assist.kotlin-model-cache").strip() != "true":
                return None
            common = (root / git(root, "rev-parse", "--git-common-dir").strip()).resolve()
            server = Path(command[0]).resolve()
            stat = server.stat()
            build_file = server.parent.parent / "build.txt"
            build = build_file.read_text() if build_file.is_file() else ""
        except (OSError, subprocess.CalledProcessError):
            return None
        identity = f"2:{common}:{server}:{build}:{stat.st_mtime_ns}:{stat.st_size}"
        saved = state.parent / "kotlin-models" / hashlib.sha256(os.fsencode(identity)).hexdigest()
        try:
            copy_index = git(root, "config", "--local", "--bool", "--get",
                             "lsp-assist.kotlin-index-copy").strip() == "true"
        except (OSError, subprocess.CalledProcessError):
            copy_index = False
        index = WorktreeIndex(root, saved / "indexes") if copy_index else None
        return cls(root, state / "gradle-model", saved, env, index)

    def __init__(self, root: Path, state: Path, saved: Path, env: dict, index: WorktreeIndex = None):
        self.root = root
        self.state = state
        self.saved = saved
        self.env = env
        self.index = index
        self.cached_model = None
        self.key = None
        self.cached = None

    def fingerprint(self):
        try:
            return fingerprint(self.root, self.env)
        except (OSError, subprocess.CalledProcessError):
            return None

    def options(self) -> dict:
        self.key = self.fingerprint()
        if not self.key:
            return {}
        for candidate in self.saved.glob(f"{self.key}-*.json"):
            try:
                entry = json.loads(candidate.read_text())
                model = entry["model"]
                current = layout(model, self.root)
                accessors = entry.get("accessors", {})
                missing = missing_accessors(current, entry["layout"], accessors)
                if missing is None:
                    continue
                if any(not Path(path).exists() for path in roots(model)
                       if path != ROOT and not path.startswith(ROOT + "/")):
                    continue
                expanded = model
                for name in missing:
                    path = Path(name)
                    if path.is_absolute() or ".." in path.parts:
                        raise ValueError("Invalid Gradle accessor root")
                    destination = self.state / "accessors" / candidate.stem / path
                    restore(destination, accessors[name])
                    expanded = replace_paths(expanded, path_pattern(f"{ROOT}/{name}"), str(destination))
                expanded = replace_paths(expanded, path_pattern(ROOT), str(self.root))
                write_json(self.state / "import" / "workspace.json", expanded)
                os.utime(candidate)
            except (OSError, ValueError, KeyError, TypeError, AttributeError):
                continue
            self.cached = model
            self.cached_layout = current
            print("Kotlin: using a saved Gradle model", flush=True)
            self.cached_model = candidate.stem
            options = {"projects": [{"type": "json", "path":
                                     (self.state / "import" / "workspace.json").as_uri()}]}
            if self.index and (source := self.index.source(self.cached_model)):
                print(f"Kotlin: requesting an index copy from {source}", flush=True)
                options["fromWorkspace"] = source
            return options
        return {}

    def outdated(self) -> bool:
        return self.key != self.fingerprint() or layout(self.cached, self.root) != self.cached_layout

    def start_export(self) -> list:
        folder = self.state / "export"
        folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        (folder / "workspace.json").unlink(missing_ok=True)
        return [str(folder)]

    def exported(self) -> None:
        if not self.key or self.key != self.fingerprint():
            return
        folder = self.state / "export"
        model = json.loads((folder / "workspace.json").read_text())
        model = replace_paths(model, path_pattern("<HOME>"), str(Path.home()))
        model = replace_paths(model, path_pattern("<WORKSPACE>"), str(folder))
        model = replace_paths(model, path_pattern(str(self.root)), ROOT)
        footprint = layout(model, self.root)
        variant = hashlib.sha256(json.dumps(footprint, sort_keys=True).encode()).hexdigest()[:16]
        model_id = f"{self.key}-{variant}"
        write_json(self.saved / f"{model_id}.json",
                   {"model": model, "layout": footprint, "accessors": snapshots(self.root, footprint)})
        if self.index:
            self.index.ready(model_id)
        print("Kotlin: saved the Gradle model", flush=True)
        for old in sorted(self.saved.glob("*.json"), key=os.path.getmtime)[:-KEEP]:
            old.unlink(missing_ok=True)
