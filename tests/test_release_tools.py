"""Synthetic Git history and an in-memory GitHub release endpoint."""

import base64
import importlib.util
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ACTIONS = Path(__file__).resolve().parents[1] / "actions"
sys.path.insert(0, str(ACTIONS))
import release_tools as tools

spec = importlib.util.spec_from_file_location("github_release", ACTIONS / "github-release/publish.py")
publisher = importlib.util.module_from_spec(spec)
spec.loader.exec_module(publisher)


class VersionTests(unittest.TestCase):
    def test_identifiers_and_metadata(self):
        for prefix, value, pre in [("", "0.0.0", False), ("v", "1.2.3+001.prod", False),
                                   ("build-", "3.0.0-rc.0.01a+build.24", True)]:
            self.assertEqual(tools.version(prefix + value, prefix, value), (value, pre))

    def test_invalid_versions(self):
        invalid = ["1.0.0", "v1", "v1.0", "v1.2.03", "v1.01.2", "v01.2.3", "v1.2.3-00",
                   "v1.2.3-rc..1", "v1.2.3-a.01", "v1.2.3+", "v1.2.3_1", "v1.2.3\nname=v2",
                   "v1.2.3; echo", "v1.2.3+build.", "v1.2.3-λ"]
        for tag in invalid:
            with self.subTest(tag=tag), self.assertRaises(ValueError):
                tools.version(tag)
        with self.assertRaises(ValueError):
            tools.version("v1.0.0+1", expected="1.0.0+2")

    def test_package_comparison_and_outputs(self):
        with tempfile.TemporaryDirectory() as name:
            root = Path(name)
            manifest = root / "sample.json"
            output = root / "output"
            with patch.dict(os.environ, GITHUB_WORKSPACE=name, GITHUB_OUTPUT=str(output),
                            PACKAGE_FILE=manifest.name, TAG_PREFIX="v", RELEASE_TAG="v1.2.3",
                            EXPECTED_VERSION=""):
                for data in ('{}', '{"version":4}', '{"version":"1.2.2"}',
                             '{"version":"1.2.3","version":"1.2.3"}'):
                    manifest.write_text(data)
                    with self.assertRaises(ValueError):
                        tools.validate()
                manifest.write_text('{"version":"1.2.3"}')
                (root / "alias").symlink_to(manifest)
                for path in ("alias", "../sample.json", "/tmp/example"):
                    with patch.dict(os.environ, PACKAGE_FILE=path), self.assertRaises(ValueError):
                        tools.validate()
                self.assertFalse(output.exists())
                tools.validate()
                self.assertEqual(output.read_text(), "version=1.2.3\nprerelease=false\n")


class NotesTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        tools.git(self.root, "init", "-qb", "main")
        self.base = self.commit("Initial")
        tools.git(self.root, "tag", "v1.0.0")

    def commit(self, title):
        tools.git(self.root, "-c", "user.name=Example", "-c", "user.email=test@example.invalid",
                  "commit", "--allow-empty", "-qm", title)
        return tools.revision(self.root, "HEAD")

    def test_explicit_history_and_escaping(self):
        first = self.commit("feat: add <a> @sample #5")
        second = self.commit("feat: add <a> @sample #5")
        self.commit('Revert "feat: add <a> @sample #5"')
        self.commit("fix(parser): handle [input](https://example.invalid)")
        self.commit("feat(api)!: change")
        self.commit("docs: describe")
        notes = tools.changes(self.root, "refs/tags/v1.0.0", "HEAD", False)
        self.assertEqual(notes, tools.changes(self.root, self.base, "HEAD", False))
        self.assertLess(notes.index(first[:12]), notes.index(second[:12]))
        self.assertIn("&#64;&#8203;sample", notes)
        self.assertIn("&#35;5", notes)
        for raw in ("<a>", "@sample", " #5", "https://", "Initial"):
            self.assertNotIn(raw, notes)
        self.assertEqual([s for s in notes.splitlines() if s.startswith("## ")],
                         ["## Breaking changes", "## Features", "## Fixes", "## Reverts", "## Other"])

    def test_empty_and_first_release(self):
        self.assertEqual(tools.changes(self.root, self.base, "HEAD", False), "")
        self.assertIn("Initial", tools.changes(self.root, "", "HEAD", True))
        with patch.dict(os.environ, BASE_REVISION="", HEAD_REVISION="HEAD", FIRST_RELEASE="true",
                        RUNNER_TEMP=str(self.root), GITHUB_WORKSPACE=str(self.root),
                        GITHUB_OUTPUT=str(self.root / "output")):
            tools.changelog()
        output = (self.root / "output").read_text().splitlines()
        self.assertIn("Initial", Path(output[0].removeprefix("path=")).read_text())
        self.assertEqual(output[1], "empty=false")

    def test_bad_ranges_fail_closed(self):
        for base, head, first in [("", "HEAD", False), (self.base, "HEAD", True),
                                  ("", "--all", True), ("", "HEAD~2", True)]:
            with self.assertRaises(ValueError):
                tools.changes(self.root, base, head, first)
        newer = self.commit("Other")
        with self.assertRaises(subprocess.CalledProcessError):
            tools.changes(self.root, newer, self.base, False)


class FakeGitHub:
    def __init__(self):
        self.commit = "a" * 40
        self.tag = "v1.0.0"
        self.releases = []
        self.writes = []
        self.denied = False
        self.annotated = False
        self.move = False

    def __call__(self, path, payload=None):
        if path == "/git/ref/tags/" + self.tag:
            obj = {"type": "tag", "sha": "b" * 40} if self.annotated else {"type": "commit", "sha": self.commit}
            return {"ref": "refs/tags/" + self.tag, "object": obj}
        if path == "/git/tags/" + "b" * 40:
            return {"object": {"type": "commit", "sha": self.commit}}
        if path.startswith("/contents/"):
            file = path.split("?")[0].removeprefix("/contents/")
            body = b'{"version":"1.0.0"}' if file == "package.json" else b"Reviewed notes"
            return dict(type="file", path=file, encoding="base64", size=len(body),
                        content=base64.b64encode(body).decode())
        if path.startswith("/releases?"):
            if self.move:
                self.commit = "c" * 40
            return self.releases
        if path != "/releases" or payload is None:
            raise AssertionError("Unexpected API request")
        self.writes.append(payload)
        if self.denied:
            raise PermissionError
        self.releases.append(payload)
        return payload


class ReleaseTests(unittest.TestCase):
    def setUp(self):
        self.api = FakeGitHub()
        self.inputs = dict(RELEASE_TAG=self.api.tag, EXPECTED_SHA=self.api.commit, TAG_PREFIX="v",
                           DRAFT="true", PRERELEASE="false", PUBLISH="true")

    def test_read_only_then_create_and_repeat(self):
        self.api.annotated = True
        self.inputs.update(NOTES_FILE="docs/notes.md", PACKAGE_FILE="package.json")
        publisher.release(self.api, dict(self.inputs, PUBLISH="false"))
        self.assertEqual(self.api.writes, [])
        publisher.release(self.api, self.inputs)
        self.api.releases[0]["assets"] = [{"name": "keep"}]
        publisher.release(self.api, self.inputs)
        self.assertEqual(len(self.api.writes), 1)
        self.assertTrue(self.api.writes[0]["draft"])
        self.assertEqual(self.api.writes[0]["body"], "Reviewed notes")
        self.assertEqual(self.api.releases[0]["assets"], [{"name": "keep"}])
        with self.assertRaises(ValueError):
            publisher.release(self.api, dict(self.inputs, DRAFT="false"))
        self.assertEqual(len(self.api.writes), 1)

    def test_symbolic_target_and_conflicting_commit(self):
        publisher.release(self.api, self.inputs)
        self.api.releases[0]["target_commitish"] = "main"
        publisher.release(self.api, self.inputs)
        self.api.releases[0]["target_commitish"] = "f" * 40
        with self.assertRaises(ValueError):
            publisher.release(self.api, self.inputs)
        self.assertEqual(len(self.api.writes), 1)

    def test_explicit_prerelease(self):
        self.api.tag = "v1.0.0-rc.1"
        self.inputs["RELEASE_TAG"] = self.api.tag
        with self.assertRaises(ValueError):
            publisher.release(self.api, self.inputs)
        self.assertFalse(self.api.writes)
        publisher.release(self.api, dict(self.inputs, DRAFT="false", PRERELEASE="true"))
        self.assertTrue(self.api.writes[0]["prerelease"])
        self.assertFalse(self.api.writes[0]["draft"])

    def test_wrong_or_changed_tag_and_invalid_options(self):
        for change in (dict(EXPECTED_SHA="d" * 40), dict(EXPECTED_SHA="a"), dict(RELEASE_TAG="v01.0.0"),
                       dict(PUBLISH="yes"), dict(NOTES_FILE="../notes.md"), dict(PRERELEASE="true")):
            with self.assertRaises(ValueError):
                publisher.release(self.api, dict(self.inputs, **change))
        self.api.move = True
        with self.assertRaises(ValueError):
            publisher.release(self.api, self.inputs)
        self.assertFalse(self.api.writes)

    def test_denied_write_is_not_retried(self):
        self.api.denied = True
        with self.assertRaises(PermissionError):
            publisher.release(self.api, self.inputs)
        self.assertEqual(len(self.api.writes), 1)
        self.assertFalse(self.api.releases)

    def test_untrusted_event_never_initializes_client(self):
        for event, ref in (("pull_request", "refs/heads/main"), ("workflow_dispatch", "refs/heads/other")):
            with patch.dict(os.environ, GITHUB_EVENT_NAME=event, GITHUB_REF=ref, DEFAULT_BRANCH="main"), \
                    patch.object(publisher, "GitHub", side_effect=AssertionError), self.assertRaises(ValueError):
                publisher.main()
