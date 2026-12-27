"""Check the installed entry point with real Git objects and fictional event data."""

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


SCRIPT = Path(__file__).resolve().parents[1] / "actions/check-message/check.py"


class MessageTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.event = self.root / "event.json"
        self.env = {
            "PATH": os.environ["PATH"], "HOME": str(self.root),
            "GITHUB_WORKSPACE": str(self.root), "GITHUB_EVENT_PATH": str(self.event),
            "GITHUB_EVENT_NAME": "pull_request", "MESSAGE_SOURCE": "pr-title",
            "MESSAGE_TYPES": "feat,fix,docs", "MESSAGE_GENERATED": "false",
        }

    def run_check(self, title=None, failure=None, **kwargs):
        if title is not None:
            self.event.write_text(json.dumps({"pull_request": {"title": title}}))
        result = subprocess.run(
            [sys.executable, "-I", "-B", SCRIPT], env={**self.env, **kwargs},
            cwd=self.root, capture_output=True, text=True, timeout=15,
        )
        output = result.stdout + result.stderr
        self.assertNotIn("sensitive", output)
        self.assertNotIn("Traceback", output)
        self.assertFalse((self.root / "injected").exists())
        if failure:
            self.assertNotEqual(result.returncode, 0)
            self.assertIn(failure, output)
        else:
            self.assertEqual(result.returncode, 0, output)

    def commit(self, message):
        subprocess.run(["git", "init", "-q"], cwd=self.root, env=self.env, check=True)
        subprocess.run(
            ["git", "-c", "user.name=Example", "-c", "user.email=example@example.invalid",
             "commit", "--allow-empty", "-q", "-F", "-"],
            cwd=self.root, env=self.env, input=message, text=True, check=True,
        )

    def test_title_without_checkout(self):
        for title in ("feat: add a button", "fix!: drop a flag", "docs(api)!: explain the change",
                      "fix(views/menu): handle quotes ' \" $(touch injected) & sensitive"):
            self.run_check(title)
        self.run_check("ui: improve contrast", MESSAGE_TYPES="ui, docs")

    def test_invalid_title_and_type_configuration(self):
        for title in ("sensitive", "feat:", "fix(): summary", "fix( ): summary", "docs:no space"):
            self.run_check(title, "type: summary")
        self.run_check("docs: sensitive\nfix: second line", "single printable")
        self.run_check("other: sensitive", "configured types")
        self.run_check("fix: message", "comma-separated", MESSAGE_TYPES="fix,.*")
        self.run_check("fix: message", "true or false", MESSAGE_GENERATED="yes")
        self.run_check("fix: message", "Choose", MESSAGE_SOURCE="subject")

    def test_title_requires_an_ordinary_pr_event(self):
        self.run_check(failure="Cannot read")
        self.event.write_text("{invalid sensitive")
        self.run_check(failure="Cannot read")
        self.run_check("feat: change", "pull_request event", GITHUB_EVENT_NAME="pull_request_target")
        self.run_check("Merge pull request #12 from example/topic", "type: summary", MESSAGE_GENERATED="true")

    def test_multiline_commit_uses_first_line_only(self):
        self.run_check(failure="Check out", MESSAGE_SOURCE="commit")
        self.commit('feat(api)!: "sensitive" $(touch injected)\n\nBody\n\nBREAKING CHANGE: new format')
        self.run_check(MESSAGE_SOURCE="commit")
        self.commit("sensitive\n\nfix: valid body cannot rescue subject")
        self.run_check(failure="type: summary", MESSAGE_SOURCE="commit")

    def test_generated_subjects_are_opt_in(self):
        for message in ('Revert "feat: sensitive"', "Merge branch 'topic' into main",
                        "Merge pull request #14 from example/topic"):
            self.commit(message)
            self.run_check(failure="type: summary", MESSAGE_SOURCE="commit")
            self.run_check(MESSAGE_SOURCE="commit", MESSAGE_GENERATED="true")
        self.commit("Revert sensitive")
        self.run_check(failure="type: summary", MESSAGE_SOURCE="commit", MESSAGE_GENERATED="true")
