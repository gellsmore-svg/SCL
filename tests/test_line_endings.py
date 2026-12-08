"""The model revision survives checkouts that convert line endings.

The revision, receipts and trusted replay hash raw bytes. A clone with
core.autocrlf=true (usual on Windows) rewrote SCL files as CRLF, so the
revision changed and every open proposal looked stale. bootstrap_project now
writes a .gitattributes that turns conversion off for SCL-managed paths, and
leaves an adopting repository's own .gitattributes alone.
"""
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_proposal_coverage import first_proposal

from scl.service import ModelService, execute

GIT = shutil.which("git")


def git(cwd, *args):
    return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid",
                           "-c", "init.defaultBranch=main", *args],
                          cwd=cwd, check=True, capture_output=True).stdout


def revision(root):
    return ModelService(root).execute("get_model_revision")["model_revision"]


@unittest.skipIf(GIT is None, "git is not installed")
class LineEndingTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.base = Path(self.tmp.name)
        self.origin = self.base / "origin"
        self.origin.mkdir()

    def tearDown(self):
        self.tmp.cleanup()

    def publish(self, keep_attributes=True):
        made = execute(self.origin, "bootstrap_project", model="knowledge", metamodel_version="2.1.0", model_id="example")
        self.assertEqual(made["status"], "ok", made)
        if not keep_attributes:
            (self.origin / ".gitattributes").unlink()
        service = ModelService(self.origin)
        proposed = service.execute("propose_change", title="First", changes=first_proposal(),
                                   expected_revision=made["model_revision"], origin="human-authored", author="t")
        pid = proposed["data"]["proposal_id"]
        service.execute("approve_change", proposal_id=pid, identity="reviewer", expected_revision=made["model_revision"])
        self.assertEqual(service.execute("commit_change", proposal_id=pid, expected_revision=made["model_revision"])["status"], "ok")
        (self.origin / ".scl/lock").unlink(missing_ok=True)
        git(self.origin, "init", "-q")
        git(self.origin, "add", "-A")
        git(self.origin, "commit", "-qm", "model")
        return revision(self.origin)

    def converting_clone(self, name):
        target = self.base / name
        subprocess.run(["git", "-c", "core.autocrlf=true", "clone", "-q", str(self.origin), str(target)],
                       check=True, capture_output=True)
        return target

    def test_without_attributes_a_converting_clone_changes_the_revision(self):
        published = self.publish(keep_attributes=False)
        clone = self.converting_clone("clone")
        self.assertIn(b"\r\n", (clone / "imk.json").read_bytes())
        self.assertNotEqual(revision(clone), published)

    def test_with_attributes_clone_and_archive_keep_the_revision(self):
        published = self.publish()
        clone = self.converting_clone("clone")
        self.assertNotIn(b"\r\n", (clone / "imk.json").read_bytes())
        self.assertEqual(revision(clone), published)
        archived = self.base / "archive"
        archived.mkdir()
        data = subprocess.run(["git", "-c", "core.autocrlf=true", "archive", "HEAD"], cwd=self.origin,
                              check=True, capture_output=True).stdout
        subprocess.run(["tar", "-x", "-C", str(archived)], input=data, check=True)
        self.assertEqual(revision(archived), published)

    def test_an_existing_gitattributes_is_left_alone(self):
        own = b"*.png binary\n"
        (self.origin / ".gitattributes").write_bytes(own)
        made = execute(self.origin, "bootstrap_project", model="knowledge", metamodel_version="2.1.0", model_id="example")
        self.assertEqual(made["status"], "ok", made)
        self.assertEqual((self.origin / ".gitattributes").read_bytes(), own)
        advice = made["data"]["line_endings"]
        self.assertEqual(advice["gitattributes"], "unchanged")
        self.assertIn("/imk.json -text", advice["add"])
        self.assertIn("/knowledge/** -text", advice["add"])
        self.assertNotIn(".gitattributes", made["data"]["created"])


if __name__ == "__main__":
    unittest.main()
