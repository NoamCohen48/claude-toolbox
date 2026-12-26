import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "server"))

from gradle_model import GradleModel
from worktree_index import WorktreeIndex


class GradleModelTest(unittest.TestCase):
    def setUp(self):
        workspace = tempfile.TemporaryDirectory()
        self.addCleanup(workspace.cleanup)
        self.dir = Path(workspace.name)
        self.a, self.b = self.dir / "a", self.dir / "b"
        self.a.mkdir()
        self.git("init", "-q")
        (self.a / "settings.gradle.kts").write_text('rootProject.name = "app"')
        (self.a / ".gitignore").write_text("build/\n")
        self.git("add", ".")
        self.git("-c", "user.name=Test", "-c", "user.email=test@example.invalid",
                 "commit", "-qm", "Initial")
        self.git("worktree", "add", "-q", "--detach", str(self.b))
        for root in (self.a, self.b):
            (root / "src/main/kotlin").mkdir(parents=True)
            (root / "src/main/kotlin/App.kt").write_text("class App")
        self.saved = self.dir / "models"

    def git(self, *args):
        subprocess.run(["git", *args], cwd=self.a, check=True, capture_output=True)

    def export(self, generated=None):
        cache = GradleModel(self.a, self.dir / "state-a", self.saved, {})
        self.assertEqual(cache.options(), {})
        folder, = cache.start_export()
        root = str(self.a)
        model = {"libraries": [], "sdks": [], "modules": [{
            "externalProjectPath": root,
            "contentRoots": [{"path": root, "sourceRoots": [{"path": root + "/src/main/kotlin"}]}],
        }]}
        if generated is not None:
            model["modules"][0]["contentRoots"].append({
                "path": str(self.a / generated),
                "sourceRoots": [{"path": str(self.a / generated)}],
            })
        (Path(folder) / "workspace.json").write_text(json.dumps(model))
        cache.exported()

    def test_reuse_rebases_paths_to_the_worktree(self):
        self.export()
        cache = GradleModel(self.b, self.dir / "state-b", self.saved, {})
        (self.b / "src/main/kotlin/App.kt").write_text("class AChangedClass")
        self.assertIn("projects", cache.options())
        model = json.loads((cache.state / "import/workspace.json").read_text())
        self.assertEqual(model["modules"][0]["externalProjectPath"], str(self.b))
        self.assertFalse(cache.outdated())
        (self.b / "settings.gradle.kts").write_text('include("new-module")')
        self.assertTrue(cache.outdated())

    def test_generated_sources_make_a_distinct_model(self):
        self.export()
        (self.b / "build/generated/sources/proto").mkdir(parents=True)
        cache = GradleModel(self.b, self.dir / "state-b", self.saved, {})
        self.assertEqual(cache.options(), {})

    def test_missing_gradle_accessors_use_private_copies(self):
        generated = Path("build/generated-sources/kotlin-dsl-accessors/kotlin")
        source = self.a / generated
        source.mkdir(parents=True)
        (source / "Accessors.kt").write_text("package gradle.kotlin.dsl")
        self.export(generated)
        cache = GradleModel(self.b, self.dir / "state-b", self.saved, {})
        self.assertIn("projects", cache.options())
        model = json.loads((cache.state / "import/workspace.json").read_text())
        roots = model["modules"][0]["contentRoots"]
        copy = Path(roots[1]["sourceRoots"][0]["path"]) / "Accessors.kt"
        self.assertEqual(copy.read_text(), "package gradle.kotlin.dsl")
        self.assertTrue(copy.is_relative_to(cache.state))
        self.assertFalse((self.b / generated).exists())
        self.assertFalse(cache.outdated())
        (self.b / generated).mkdir(parents=True)
        self.assertTrue(cache.outdated())

    def test_copy_uses_a_ready_index_for_the_same_model(self):
        self.export()
        registry = self.saved / "indexes"
        source, target = (WorktreeIndex(root, registry) for root in (self.a, self.b))
        model, = self.saved.glob("*.json")
        source_index = self.dir / "source-index"
        marker = source_index / "rocks/v1/CURRENT"
        marker.parent.mkdir(parents=True)
        marker.touch()
        lockfile = marker.with_name("LOCK")
        lockfile.touch()
        source.initialized({"result": {"capabilities": {
            "experimental": {"indexDir": str(source_index)}}}})
        cache = GradleModel(self.b, self.dir / "state-b", self.saved, {}, target)
        self.assertNotIn("fromWorkspace", cache.options())

        source.ready("different-model")
        self.assertNotIn("fromWorkspace", cache.options())
        source.ready(model.stem)
        self.assertEqual(cache.options()["fromWorkspace"], self.a.as_uri())
        script = """
import fcntl, sys
with open(sys.argv[1], "r+b") as lock:
    fcntl.lockf(lock, fcntl.LOCK_EX)
    print("locked", flush=True)
    sys.stdin.read()
"""
        with subprocess.Popen([sys.executable, "-c", script, str(lockfile)],
                              stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True) as holder:
            try:
                self.assertEqual(holder.stdout.readline().strip(), "locked")
                self.assertNotIn("fromWorkspace", cache.options())
            finally:
                holder.stdin.close()

        marker.unlink()
        self.assertNotIn("fromWorkspace", cache.options())
        marker.touch()
        target.directory = self.dir / "target-index"
        target_marker = target.directory / "rocks/v1/CURRENT"
        target_marker.parent.mkdir(parents=True)
        target_marker.touch()
        target.ready(model.stem)
        self.assertNotIn("fromWorkspace", cache.options())
