"""Gradle's Kotlin DSL sources, generated during sync in included builds."""
from pathlib import Path

ACCESSORS = {"kotlin-dsl-accessors", "kotlin-dsl-external-plugin-spec-builders",
             "kotlin-dsl-plugins"}


def snapshots(root: Path, layout: dict) -> dict:
    """Record only Gradle's own generated Kotlin sources, up to 2 MiB per root."""
    result = {}
    for name, exists in layout["roots"].items():
        parts = Path(name).parts
        if (not exists or len(parts) < 4 or parts[-4:-2] != ("build", "generated-sources")
                or parts[-2] not in ACCESSORS or parts[-1] != "kotlin"):
            continue
        base = root / name
        if not base.is_dir() or base.resolve() != base:
            continue
        files = {}
        remaining = 2 * 1024 * 1024
        for path in base.rglob("*"):
            if path.is_symlink() or (path.is_file() and path.suffix != ".kt"):
                break
            if path.is_file():
                remaining -= path.stat().st_size
                if remaining < 0:
                    break
                text = path.read_text(encoding="utf-8")
                if str(root) in text:
                    break
                files[str(path.relative_to(base))] = text
        else:
            result[name] = files
    return result


def missing_accessors(actual: dict, expected: dict, accessors: dict):
    """Only a wholly absent Gradle-generated source tree can be substituted."""
    missing = {name for name in accessors
               if expected["roots"].get(name) is True and actual["roots"].get(name) is False}
    absent_dirs = set()
    for name in missing:
        source = Path(name)
        # Include the build/generated-sources directory and the whole accessor tree.
        absent_dirs.update(path for path in expected["generated"]
                           if path == str(source.parent.parent)
                           or Path(path) == source.parent or source.parent in Path(path).parents)
    roots = {name: exists or name in missing for name, exists in actual["roots"].items()}
    generated = sorted(set(actual["generated"]) | absent_dirs)
    if roots == expected["roots"] and generated == sorted(expected["generated"]):
        return sorted(missing)
    return None


def restore(destination: Path, files: dict) -> None:
    destination.mkdir(parents=True, exist_ok=True)
    for name, text in files.items():
        relative = Path(name)
        if relative.is_absolute() or ".." in relative.parts:
            raise ValueError("Invalid Gradle accessor path")
        path = destination / relative
        if path.is_file() and path.read_text(encoding="utf-8") == text:
            continue
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
