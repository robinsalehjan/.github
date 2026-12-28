"""Exercise the generated-file policy in a disposable repository."""

import importlib.util
import os
from pathlib import Path
import subprocess
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("guard", ROOT / "actions/check-wiki-changes/guard.py")
guard = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(guard)


class GuardTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.wiki = self.root / "guide"
        self.wiki.mkdir()
        self.page = self.wiki / "a.md"
        self.page.write_text("Example")
        (self.wiki / "INSTRUCTIONS.md").write_text("Brief")
        (self.root / ".gitignore").write_text("*.trace\n")
        (self.root / "source.md").write_text("Outside")
        guard.git(self.root, "init", "-q")
        guard.git(self.root, "add", ".")
        guard.git(self.root, "-c", "user.name=Example", "-c", "user.email=dev@example.invalid",
                  "commit", "-qm", "Initial")

    def check(self):
        return guard.changes(self.root, "guide")

    def test_clean_then_staged_unstaged_and_new(self):
        self.assertEqual(self.check(), {})
        self.page.write_text("Staged")
        guard.git(self.root, "add", ".")
        self.page.write_text("Updated")
        (self.wiki / "b.md").write_text("Added")
        self.assertEqual(self.check(), {"guide/a.md": b"Updated", "guide/b.md": b"Added"})

    def test_both_rename_endpoints_and_deletion(self):
        self.page.rename(self.wiki / "other.md")
        self.assertEqual(self.check(), {"guide/a.md": None, "guide/other.md": b"Example"})
        guard.git(self.root, "mv", "source.md", "guide/copied.md")
        with self.assertRaises(ValueError):
            self.check()

    def test_untracked_ignored_and_protected(self):
        for name in ("guide-old/b.md", "guide/.env", "guide/data.trace", "guide/.run.json",
                     "guide/AGENTS.md", "guide/credentials.md", "guide/.github/workflows/foo.md"):
            path = self.root / name
            path.parent.mkdir(exist_ok=True, parents=True)
            path.write_text("sensitive")
            with self.subTest(name=name), self.assertRaises(ValueError):
                self.check()
            path.unlink()
        (self.wiki / "INSTRUCTIONS.md").unlink()
        with self.assertRaises(ValueError):
            self.check()

    def test_reject_invalid_policy_and_special_files(self):
        for policy in ("", ".", "..", "/guide", "guide/", "a/../guide", ".git", "guide/*"):
            with self.subTest(policy=policy), self.assertRaises(ValueError):
                guard.changes(self.root, policy)
        self.page.chmod(0o755)
        with self.assertRaises(ValueError):
            self.check()
        self.page.unlink()
        self.page.symlink_to(self.root / "source.md")
        with self.assertRaises(ValueError):
            self.check()

    def test_index_may_not_hide_out_of_scope_edits(self):
        source = self.root / "source.md"
        source.write_text("Changed")
        guard.git(self.root, "add", ".")
        source.write_text("Outside")
        with self.assertRaises(ValueError):
            self.check()

    def test_metadata_requires_opt_in_and_completed_run(self):
        meta = self.wiki / ".last-update.json"
        meta.write_text('{"status":"interrupted"}')
        with self.assertRaises(ValueError):
            guard.changes(self.root, "guide", True)
        meta.write_text('{"status":"complete"}')
        with self.assertRaises(ValueError):
            self.check()
        with self.assertRaises(ValueError):
            guard.changes(self.root, "guide", True)
        meta.write_text('{"status":"complete","command":"update","model":"example",'
                        '"updatedAt":"2026-01-01T00:00:00Z","gitHead":"' + "a" * 40 + '"}')
        self.assertEqual(len(guard.changes(self.root, "guide", True)), 1)
        (self.wiki / ".run.json").write_text("{}")
        with self.assertRaises(ValueError):
            guard.changes(self.root, "guide", True)


class SetupTests(unittest.TestCase):
    def test_failed_setup_never_exports_a_path(self):
        for runtime, message in (("invalid", "requires Node.js"), ("linux-x64-24-137", "Unexpected OpenWiki")):
            with tempfile.TemporaryDirectory() as base:
                root = Path(base)
                for name, command in (("node", "echo " + runtime), ("curl", "echo invalid > cli.tgz")):
                    path = root / name
                    path.write_text("#!/bin/sh\n" + command + "\n")
                    path.chmod(0o755)
                env = {"RUNNER_TEMP": base, "GITHUB_PATH": str(root / "output"),
                       "PATH": base + os.pathsep + os.environ["PATH"]}
                result = subprocess.run(["bash", ROOT / "actions/setup-openwiki/install.sh"],
                                        env=env, text=True, capture_output=True, cwd=root, timeout=10)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn(message, result.stderr)
                self.assertFalse((root / "output").exists())
                self.assertFalse(list(root.glob("openwiki.*")))

    def test_only_provenance_timestamp_changes_are_bookkeeping(self):
        before = b'---\ngenerated: { by: "example", at: "2026-01-01T00:00:00Z" }\n---\nA fact'
        after = before.replace(b"2026-01", b"2026-02")
        self.assertEqual(guard.comparable_page(before), guard.comparable_page(after))
        self.assertNotEqual(guard.comparable_page(before), guard.comparable_page(after + b" changed"))
