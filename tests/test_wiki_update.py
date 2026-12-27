"""Exercise updates with a stub CLI, a bare Git remote and a local PR recorder."""

import importlib.util
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch


ACTIONS = Path(__file__).resolve().parents[1] / "actions"


def load(action, name):
    spec = importlib.util.spec_from_file_location(name, ACTIONS / action / (name + ".py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


refresh = load("refresh-wiki", "refresh")
publish = load("publish-wiki", "publish")
git = refresh.git


class UpdateTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.repo = self.root / "repo"
        self.repo.mkdir()
        git(self.repo, "init", "-qb", "main")
        (self.repo / "src").mkdir()
        (self.repo / "src/file").write_text("old")
        (self.repo / "private").write_text("excluded")
        self.old = refresh.commit(self.repo)
        (self.repo / "openwiki").mkdir()
        (self.repo / "openwiki/index.md").write_text("Initial")
        self.marker = self.repo / refresh.CHECKPOINT
        self.marker.write_text(json.dumps(dict(status="complete", gitHead=self.old, command="init",
                                               model="example", updatedAt="2026-01-01T00:00:00Z")))
        self.same = refresh.commit(self.repo)
        (self.repo / "src/file").write_text("new")
        self.base = refresh.commit(self.repo)
        self.env = patch.dict(os.environ, {
            "PATH": str(self.root / "bin") + os.pathsep + os.environ["PATH"],
            "GITHUB_WORKSPACE": str(self.repo), "GITHUB_SHA": self.base, "RUNNER_TEMP": str(self.root),
            "GITHUB_OUTPUT": str(self.root / "results"), "PROVIDER_KEY": "fictional-key",
            "SOURCE_DIRECTORY": "src", "PROVIDER": "openai", "MODEL": "example",
            "LANGSMITH_TRACING": "true", "GH_TOKEN": "never-forward",
        })
        self.env.start()
        self.addCleanup(self.env.stop)
        (self.root / "bin").mkdir()
        (self.root / "boilerplate").mkdir()
        (self.root / "boilerplate/AGENTS.md").write_text("Example")
        self.artifact = self.root / "wiki-update.json"
        self.remote = str(self.root / "origin.git")
        git(self.root, "clone", "-q", "--bare", str(self.repo), self.remote)
        self.prs = self.root / "prs"
        self.stub("gh", """
case "$2" in
  list) if [ -f ../prs ]; then cat ../prs; else echo '[]'; fi ;;
  create) echo '[{"baseRefName":"main","isDraft":true,"isCrossRepository":false}]' > ../prs ;;
  *) exit 2 ;;
esac
""")

    def stub(self, name, script):
        path = self.root / "bin" / name
        path.write_text("#!/bin/sh\nset -eu\n" + script + "\n")
        path.chmod(0o755)

    def run_update(self):
        self.stub("openwiki", """
test "$*" = "code --update --print"
test "$OPENAI_API_KEY" = "fictional-key"
test "$OPENWIKI_TELEMETRY_DISABLED" = 1
test "$LANGSMITH_TRACING" = false
test -z "${GH_TOKEN-}"
test ! -e private
test "$(git show HEAD^:src/file)" = old
test "$(cat src/file)" = new
test "$(cat AGENTS.md)" = Example
echo Updated > openwiki/index.md
printf '{"gitHead":"%s","status":"complete","model":"example","command":"update","updatedAt":"now"}' \\
  "$(git rev-parse HEAD)" > openwiki/.last-update.json
""")
        refresh.main()
        self.assertTrue(self.artifact.exists())

    def deliver(self):
        return publish.publish(self.repo, self.remote, "example/project", "main", self.base, self.artifact)

    def tip(self):
        return publish.tip(self.repo, self.remote, publish.REF)

    def test_no_source_changes_never_call_generator(self):
        git(self.repo, "checkout", "-q", self.same)
        with patch.object(refresh, "generate", side_effect=AssertionError):
            self.assertEqual(refresh.prepare(self.repo, self.same, "src", "openai", "example", "key"), {})
        self.assertFalse(self.artifact.exists())

    def test_interruption_or_scope_error_never_exports_partial_pages(self):
        for script in ("exit 1", "touch openwiki/.run.json", "echo bad > AGENTS.md", "true"):
            self.stub("openwiki", "echo partial > openwiki/index.md\n" + script)
            with self.subTest(script=script), self.assertRaises((ValueError, subprocess.SubprocessError)):
                refresh.prepare(self.repo, self.base, "src", "openai", "example", "key")
            self.assertFalse(self.artifact.exists())
            self.assertEqual((self.repo / "openwiki/index.md").read_text(), "Initial")

    def test_requires_approved_config_and_checkpoint(self):
        for source, provider in (("src", "unknown"), ("..", "openai"), ("openwiki", "anthropic")):
            with self.assertRaises(ValueError):
                refresh.prepare(self.repo, self.base, source, provider, "example", "key")
        self.marker.unlink()
        head = refresh.commit(self.repo)
        with self.assertRaises(ValueError):
            refresh.prepare(self.repo, head, "src", "openai", "example", "key")

    def test_draft_reuse_idempotence_and_invalid_updates(self):
        self.run_update()
        self.assertNotIn("fictional-key", self.artifact.read_text())
        self.assertTrue(self.deliver())
        first = self.tip()
        self.assertFalse(self.deliver())
        self.assertEqual(self.tip(), first)
        bundle = json.loads(self.artifact.read_text())
        bundle["files"]["openwiki/new.md"] = "Second"
        self.artifact.write_text(json.dumps(bundle))
        with patch.object(publish, "command", wraps=publish.command) as run:
            self.assertTrue(self.deliver())
            self.assertFalse(any("create" in call.args for call in run.call_args_list))
        second = self.tip()
        self.assertNotEqual(first, second)
        self.assertEqual(git(self.repo, "show", second + ":openwiki/new.md"), b"Second")
        self.assertFalse((self.repo / "openwiki/new.md").exists())
        for target in ("openwiki/../../source.md", "src/file", "openwiki/INSTRUCTIONS.md"):
            invalid = {**bundle["files"], target: "bad"}
            self.artifact.write_text(json.dumps(dict(base=self.base, files=invalid)))
            with self.assertRaises(ValueError):
                self.deliver()
            self.assertEqual(self.tip(), second)

    def test_no_change_stale_base_and_failed_creation(self):
        self.artifact.write_text(json.dumps(dict(base=self.base, files={})))
        self.assertFalse(self.deliver())
        self.artifact.unlink()
        self.run_update()
        git(self.root, "--git-dir=" + self.remote, "update-ref", "refs/heads/main", self.same)
        with self.assertRaises(ValueError):
            self.deliver()
        self.assertFalse(self.tip())
        git(self.root, "--git-dir=" + self.remote, "update-ref", "refs/heads/main", self.base)
        self.stub("gh", 'if [ "$2" = list ]; then echo "[]"; else exit 1; fi')
        with self.assertRaises(subprocess.CalledProcessError):
            self.deliver()
        self.assertFalse(self.tip())
