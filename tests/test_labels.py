"""Offline regression tests for the label action. All API traffic is simulated."""

import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.parse import unquote

ROOT = Path(__file__).resolve().parents[1]
ACTION = ROOT / "actions/sync-labels"
sys.path.insert(0, str(ACTION))
import sync_labels as sync

BASE = "https://api.github.com/repos/example-owner/demo/labels"


def label(name, color="abc123", description="Synthetic label"):
    return {"name": name, "color": color, "description": description}


class FakeGitHub:
    """Reject writes outside the label API, including renames and issue edits."""

    def __init__(self):
        self.rows = {}
        self.reads = []
        self.writes = []
        self.deny = None

    def open(self, request, timeout):
        method, url = request.get_method(), request.full_url
        if request.headers["Authorization"] != "Bearer synthetic" or timeout <= 0:
            raise AssertionError("Missing credentials or timeout")
        if self.deny == method:
            raise HTTPError(url, 403, "sensitive details", {}, None)
        if method == "GET":
            page = int(url.split("page=")[-1])
            if url != f"{BASE}?per_page=100&page={page}":
                raise AssertionError("Unexpected endpoint")
            self.reads.append(page)
            rows = list(self.rows.values())[(page - 1) * 100:page * 100]
            return io.BytesIO(json.dumps(rows).encode())

        payload = json.loads(request.data)
        if method == "POST" and url == BASE:
            if payload["name"] in self.rows:
                raise AssertionError("Duplicate creation")
            self.rows[payload["name"]] = payload
        elif method == "PATCH" and url.startswith(BASE + "/"):
            if set(payload) != {"color", "description"}:
                raise AssertionError("Only label metadata may be edited")
            self.rows[unquote(url[len(BASE) + 1:])].update(payload)
        else:
            raise AssertionError("Unexpected write")
        self.writes.append((method, url))
        return io.BytesIO(b"{}")


class SyncCase(unittest.TestCase):
    api_class = FakeGitHub

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.workspace = self.root / "workspace"
        self.workspace.mkdir()
        self.config = self.workspace / "local.json"
        self.env = {
            "GITHUB_WORKSPACE": str(self.workspace),
            "GITHUB_ACTION_PATH": str(ACTION),
            "GITHUB_API_URL": "https://api.github.com",
            "GITHUB_OUTPUT": str(self.root / "output"),
            "GITHUB_STEP_SUMMARY": str(self.root / "summary"),
            "GITHUB_REPOSITORY": "example-owner/demo",
            "LABEL_TOKEN": "synthetic",
        }
        self.api = self.api_class()
        opener = patch("labels_api.build_opener", return_value=self.api)
        opener.start()
        self.addCleanup(opener.stop)

    def invoke(self, **overrides):
        log = io.StringIO()
        with redirect_stdout(log):
            sync.run({**self.env, **overrides})
        self.assertIn(log.getvalue().strip(), (self.root / "summary").read_text())
        output = (self.root / "output").read_text()
        return dict(line.split("=") for line in output.splitlines())

    def local(self, data):
        self.config.write_text(json.dumps(data))
        self.env["LABEL_CONFIG"] = self.config.name


class LabelTests(SyncCase):
    def test_manifest_matches_approved_values(self):
        rows = (ROOT / "tests/fixtures/labels-v1.tsv").read_text().splitlines()
        expected = [label(*row.split("\t")) for row in rows]
        shared = sync.read_config(ROOT / "config/labels.json")
        self.assertEqual(len(expected), 20)
        self.assertEqual(shared["labels"], expected)

    def test_default_preview_and_second_apply(self):
        plan = self.invoke()
        self.assertEqual(plan, dict(create="20", update="0", unchanged="0", unmanaged="0"))
        self.assertEqual(self.api.writes, [])
        self.assertEqual(plan, self.invoke(LABEL_APPLY="true"))
        self.assertEqual(len(self.api.writes), 20)
        self.api.writes.clear()
        second = self.invoke(LABEL_APPLY="true")
        self.assertEqual(second, dict(create="0", update="0", unchanged="20", unmanaged="0"))
        self.assertEqual(self.api.writes, [])

    def test_pagination_local_additions_exclusions_and_prefixes(self):
        custom = {f"priority:custom-{i}": label(f"priority:custom-{i}") for i in range(100)}
        self.api.rows.update(custom)
        self.api.rows.update({
            "priority:high": label("priority:high"),
            "priority:low": label("priority:low", description="Keep me"),
            "feature": label("feature", "0E8A16", "New product functionality"),
        })
        self.local(json.loads((ROOT / "examples/local-labels.json").read_text()))
        preview = self.invoke(LABEL_APPLY="false")
        self.assertEqual(self.api.reads, [1, 2])
        self.assertFalse(self.api.writes)
        self.assertEqual(preview, dict(create="18", update="1", unchanged="1", unmanaged="101"))
        self.assertEqual(self.invoke(LABEL_APPLY="true"), preview)
        self.assertIn(("PATCH", BASE + "/priority%3Ahigh"), self.api.writes)
        self.assertEqual(self.api.rows["priority:low"]["description"], "Keep me")
        self.assertIn("topic:examples", self.api.rows)
        for name in custom:
            self.assertEqual(self.api.rows[name], label(name))
        self.assertEqual(self.invoke(LABEL_APPLY="true")["unchanged"], "20")
        self.assertEqual(len(self.api.writes), 19)
        self.assertNotIn("topic:examples", (self.root / "summary").read_text())

    def test_exclusion_matches_case_insensitively_even_if_missing(self):
        self.api.rows["Bug"] = label("Bug")
        self.local({"version": 1, "exclude": ["BUG", "feature"]})
        self.invoke(LABEL_APPLY="true")
        self.assertEqual(self.api.rows["Bug"], label("Bug"))
        self.assertNotIn("bug", self.api.rows)
        self.assertNotIn("feature", self.api.rows)

    def test_encoded_local_names_and_null_description(self):
        name = "topic/docs #1"
        self.api.rows[name] = label(name)
        self.api.rows["notes"] = label("notes", description=None)
        self.local({"version": 1, "labels": [label(name, "654321"), label("notes", description="")]})
        self.invoke(LABEL_APPLY="true")
        self.assertIn(("PATCH", BASE + "/topic%2Fdocs%20%231"), self.api.writes)
        self.assertEqual(self.api.rows[name]["color"], "654321")
        self.assertEqual(self.api.rows["notes"]["description"], None)

    def test_remote_collision_aborts_entire_apply(self):
        self.api.rows = {"bug": label("bug"), "Feature": label("Feature")}
        with self.assertRaises(sync.SyncError):
            self.invoke(LABEL_APPLY="true")
        self.assertFalse(self.api.writes)

    def test_invalid_config_never_reaches_api(self):
        for invalid in [
            None, [], {}, {"version": True}, {"version": 2}, {"extra": True},
            {"exclude": "bug"}, {"exclude": ["missing"]}, {"exclude": ["BUG", "bug"]},
            {"exclude": ["bug"], "labels": [label("bug")]},
            {"labels": [label("FEATURE")]}, {"labels": [label("new"), label("New")]},
            {"labels": [dict(label("new"), extra=True)]}, {"labels": [{"name": "new"}]},
            {"labels": [{}, None]}, {"labels": {}}, {"labels": [label("bad", "#abcdef")]},
            {"labels": [label("bad", "xyzxyz")]}, {"labels": [label("bad", 123456)]},
            {"labels": [label(" ")]}, {"labels": [label("bad\nname")]},
            {"labels": [label("long", description="x" * 101)]},
        ]:
            with self.subTest(invalid=invalid):
                if isinstance(invalid, dict) and invalid:
                    invalid = {"version": 1, **invalid}
                self.local(invalid)
                with self.assertRaises(sync.SyncError):
                    self.invoke(LABEL_APPLY="true")
        for raw in ['{"version":1,"version":1}', 'not JSON']:
            self.config.write_text(raw)
            with self.assertRaises(sync.SyncError):
                self.invoke(LABEL_APPLY="true")
        self.assertFalse(self.api.reads or self.api.writes)

    def test_missing_and_external_files_fail_closed(self):
        outside = self.root / "other.json"
        outside.write_text('{"version":1}')
        self.config.symlink_to(outside)
        for path in ["missing.json", str(outside), "../other.json", self.config.name, "."]:
            with self.subTest(path=path), self.assertRaises(sync.SyncError):
                self.invoke(LABEL_CONFIG=path, LABEL_APPLY="true")
        self.assertFalse(self.api.reads or self.api.writes)

    def test_permissions_and_error_redaction(self):
        for method, scope in [("GET", "read"), ("POST", "write"), ("PATCH", "write")]:
            self.api.deny = method
            if method == "PATCH":
                self.api.rows["feature"] = label("feature")
            with self.assertRaisesRegex(sync.SyncError, "issues: " + scope) as caught:
                self.invoke(LABEL_APPLY="true")
            self.assertNotIn("sensitive details", str(caught.exception))
            self.assertNotIn("synthetic", str(caught.exception))

    def test_later_page_failure_prevents_partial_writes(self):
        with patch.object(sync.LabelsAPI, "request", side_effect=[
            [label(f"custom-{i}") for i in range(100)], sync.SyncError("missing page")
        ]):
            with self.assertRaisesRegex(sync.SyncError, "missing page"):
                self.invoke(LABEL_APPLY="true")
        self.assertFalse(self.api.writes)

    def test_removed_local_definition_is_preserved(self):
        self.local({"version": 1, "labels": [label("experimental")]})
        self.invoke(LABEL_APPLY="true")
        self.api.writes.clear()
        counts = self.invoke(LABEL_APPLY="true", LABEL_CONFIG="")
        self.assertEqual(counts["unmanaged"], "1")
        self.assertEqual(self.api.rows["experimental"], label("experimental"))
        self.assertEqual(self.api.writes, [])

    def test_invalid_execution_inputs(self):
        for env in [{"LABEL_APPLY": "yes"}, {"GITHUB_REPOSITORY": "../other"},
                    {"LABEL_TOKEN": ""}, {"GITHUB_API_URL": "https://example.invalid"}]:
            with self.assertRaises(sync.SyncError):
                self.invoke(**env)
        self.assertFalse(self.api.reads or self.api.writes)
