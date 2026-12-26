"""Simulate migrations without contacting GitHub or editing real labels."""

import io
import json
from unittest.mock import patch

from test_labels import FakeGitHub, SyncCase, label, sync


RENAME = {"operation": "rename", "from": "old", "to": "feature"}
DELETE = {"operation": "delete", "name": "retired"}
TARGET = label("feature", "00aa00")


class MigrationAPI(FakeGitHub):
    def __init__(self):
        super().__init__()
        self.assignments = {}
        self.queries = []
        self.failure = None
        self.discussions = False

    def seed(self, name, *items):
        uid = "label-id-" + name
        self.rows[name] = dict(label(name), node_id=uid)
        self.assignments[uid] = set(items)
        return uid

    def open(self, request, timeout):
        if request.full_url != "https://api.github.com/graphql":
            return super().open(request, timeout)
        assert request.get_method() == "POST"
        assert request.headers["Authorization"] == "Bearer synthetic" and timeout > 0
        body = json.loads(request.data)
        query, variables = body["query"], body["variables"]
        uid = variables["id"]
        row = next(r for r in self.rows.values() if r.get("node_id") == uid)
        items = self.assignments[uid]
        if self.failure and self.failure in query:
            return io.BytesIO(b'{"errors":[{"message":"sensitive details"}],"data":{"node":null}}')
        if query.strip().startswith("query"):
            prs = "items: pullRequests" in query
            assert ("OPEN,CLOSED,MERGED" if prs else "OPEN,CLOSED") in query
            offset = int(variables["cursor"] or 0)
            self.queries.append((uid, prs, offset))
            matches = sorted(item for item in items if item.startswith("PR") == prs)
            end = offset + 100
            page = {
                "totalCount": len(matches),
                "nodes": [{"id": item} for item in matches[offset:end]],
                "pageInfo": {"hasNextPage": len(matches) > end, "endCursor": str(end)},
            }
            repository = {"nameWithOwner": "example-owner/demo"}
            if "hasDiscussionsEnabled" in query:
                repository["hasDiscussionsEnabled"] = self.discussions
            data = {"node": {"name": row["name"], "id": uid, "items": page,
                             "repository": repository}}
        else:
            assert query.strip().startswith("mutation")
            if "updateLabel(" in query:
                operation = "updateLabel"
                del self.rows[row["name"]]
                self.rows[variables["name"]] = dict(label(variables["name"], variables["color"],
                                                          variables["description"]), node_id=uid)
            elif "addLabelsToLabelable(" in query:
                operation = "addLabelsToLabelable"
                assert variables["item"] not in items
                items.add(variables["item"])
            elif "deleteLabel(" in query:
                operation = "deleteLabel"
                del self.rows[row["name"]]
                del self.assignments[uid]
            else:
                raise AssertionError("Unexpected mutation")
            self.writes.append((operation, uid))
            data = {operation: {"clientMutationId": None}}
        return io.BytesIO(json.dumps({"data": data}).encode())


class MigrationTests(SyncCase):
    api_class = MigrationAPI

    def setUp(self):
        super().setUp()
        action = self.root / "actions/sync-labels"
        action.mkdir(parents=True)
        self.env["GITHUB_ACTION_PATH"] = str(action)
        directory = self.root / "config"
        directory.mkdir()
        (directory / "labels.json").write_text(json.dumps({"version": 1, "labels": [TARGET]}))
        self.manifest = directory / "label-migrations.json"
        self.rules(RENAME, DELETE)

    def rules(self, *rules):
        self.manifest.write_text(json.dumps({"version": 1, "migrations": rules}))

    def preview(self):
        return self.invoke(LABEL_MIGRATIONS="preview")

    def apply(self, preview):
        return self.invoke(LABEL_MIGRATIONS="apply-" + preview["fingerprint"], LABEL_APPLY="true")

    def test_off_does_not_read_assignments_or_retire_labels(self):
        self.api.seed("old", "issue-1")
        self.api.seed("retired")
        self.local({"version": 1, "exclude": ["OLD"]})
        result = self.invoke(LABEL_APPLY="true")
        self.assertEqual(result["unmanaged"], "2")
        self.assertNotIn("fingerprint", result)
        self.assertEqual(set(self.api.rows), {"old", "retired", "feature"})
        self.assertFalse(self.api.queries)

    def test_preview_rename_unused_delete_and_rerun(self):
        source = self.api.seed("old", "issue-1", "PR-7")
        retired = self.api.seed("retired")
        self.api.seed("custom", "issue-1")
        preview = self.preview()
        self.assertEqual((preview["rename"], preview["delete"], preview["merge"]), ("1", "1", "0"))
        self.assertEqual((preview["create"], preview["unmanaged"]), ("0", "1"))
        self.assertFalse(self.api.writes)
        report = (self.root / "summary").read_text()
        self.assertIn("Rule 1", report)
        self.assertIn("2 source assignments", report)
        for token in ("issue-1", "PR-7", "old", "custom", "synthetic", "example-owner"):
            self.assertNotIn(token, report)
        self.assertEqual(preview, self.apply(preview))
        self.assertEqual(self.api.writes, [("updateLabel", source), ("deleteLabel", retired)])
        self.assertEqual(self.api.rows["feature"], dict(TARGET, node_id=source))
        self.assertEqual(self.api.assignments[source], {"issue-1", "PR-7"})
        self.assertEqual(set(self.api.rows), {"feature", "custom"})
        self.api.writes.clear()
        self.apply(self.preview())
        self.assertFalse(self.api.writes)

    def test_merge_preserves_all_assignments_across_pages(self):
        items = {f"{kind}-{i}" for kind in ("issue", "PR") for i in range(101)}
        source = self.api.seed("old", *items)
        target = self.api.seed("feature", "PR-0", "another")
        unrelated = self.api.seed("custom", "PR-1")
        preview = self.preview()
        self.assertEqual(preview["merge"], "1")
        for prs in (True, False):
            self.assertIn((source, prs, 100), self.api.queries)
        self.assertFalse(self.api.writes)
        self.apply(preview)
        self.assertNotIn("old", self.api.rows)
        self.assertEqual(self.api.assignments[target], items | {"another"})
        self.assertEqual(self.api.assignments[unrelated], {"PR-1"})
        self.assertEqual(self.api.writes.count(("addLabelsToLabelable", target)), len(items) - 1)
        self.assertEqual(self.api.writes[-2], ("deleteLabel", source))

    def test_two_sources_share_a_missing_destination(self):
        self.rules(RENAME, dict(RENAME, **{"from": "other"}))
        uid = self.api.seed("old", "issue")
        self.api.seed("other", "PR")
        preview = self.preview()
        self.assertEqual((preview["rename"], preview["merge"]), ("1", "1"))
        self.apply(preview)
        self.assertEqual(self.api.assignments, {uid: {"issue", "PR"}})

    def test_excluded_target_and_locally_owned_sources(self):
        self.api.seed("old", "issue")
        self.api.seed("retired", "PR")
        self.local({"version": 1, "exclude": ["Feature"], "labels": [label("retired")]})
        self.apply(self.preview())
        self.assertFalse(self.api.writes or self.api.queries)
        self.local({"version": 1, "exclude": ["OLD", "retired"]})
        self.apply(self.preview())
        self.assertFalse(self.api.queries)
        self.assertEqual(set(self.api.rows), {"old", "retired", "feature"})

    def test_used_delete_blocks_all_writes(self):
        self.api.seed("old")
        self.api.seed("retired", "PR-9")
        for approval in ("preview", "apply-" + "0" * 64):
            with self.assertRaisesRegex(sync.SyncError, "cannot delete"):
                self.invoke(LABEL_MIGRATIONS=approval, LABEL_APPLY=str(approval != "preview").lower())
        self.assertFalse(self.api.writes)

    def test_discussions_protect_sources_but_allow_in_place_rename(self):
        self.api.discussions = True
        source = self.api.seed("old", "PR")
        self.api.seed("retired")
        with self.assertRaisesRegex(sync.SyncError, "Discussions"):
            self.preview()
        self.assertFalse(self.api.writes)
        self.rules(RENAME)
        self.apply(self.preview())
        self.assertEqual(self.api.writes, [("updateLabel", source)])
        self.rules({"operation": "rename", "from": "retired", "to": "feature"})
        with self.assertRaisesRegex(sync.SyncError, "Discussions"):
            self.preview()
        self.assertEqual(self.api.writes, [("updateLabel", source)])

    def test_discussions_rechecked_before_delete(self):
        self.api.seed("retired")
        preview = self.preview()
        original = self.api.open

        def enable_after_planning(request, timeout):
            response = original(request, timeout)
            if request.data and b"pullRequests" in request.data:
                self.api.discussions = True
            return response

        with patch.object(self.api, "open", side_effect=enable_after_planning):
            with self.assertRaisesRegex(sync.SyncError, "Discussions"):
                self.apply(preview)
        self.assertFalse(self.api.writes)

    def test_invalid_or_stale_approval(self):
        source = self.api.seed("old", "issue")
        for mode, apply in [("true", "true"), ("preview", "true"), ("apply", "true"),
                            ("", "false"), ("apply-" + "a" * 64, "false")]:
            with self.assertRaises(sync.SyncError):
                self.invoke(LABEL_MIGRATIONS=mode, LABEL_APPLY=apply)
        preview = self.preview()
        self.api.assignments[source] = {"PR"}
        with self.assertRaisesRegex(sync.SyncError, "differs"):
            self.apply(preview)
        self.api.rows["old"]["node_id"] = "replacement"
        self.api.assignments["replacement"] = {"issue"}
        with self.assertRaisesRegex(sync.SyncError, "differs"):
            self.apply(preview)
        self.assertFalse(self.api.writes)

    def test_malformed_rules_and_collisions_fail_closed(self):
        for rules in [[RENAME, RENAME], [RENAME, dict(DELETE, name="OLD")], [None],
                      [dict(RENAME, to="unknown")], [dict(RENAME, to="Feature")],
                      [dict(DELETE, name="feature")], [dict(DELETE, operation="prune")],
                      [dict(DELETE, all=True)], [dict(DELETE, name="")]]:
            with self.subTest(rules=rules), self.assertRaises(sync.SyncError):
                self.rules(*rules)
                self.preview()
        self.assertFalse(self.api.reads)
        self.rules(RENAME)
        self.api.seed("OLD")
        with self.assertRaisesRegex(sync.SyncError, "spelling"):
            self.preview()
        self.assertFalse(self.api.writes or self.api.queries)

    def test_partial_graphql_error_retains_source_and_redacts_response(self):
        self.api.seed("old", "PR")
        self.api.seed("feature")
        preview = self.preview()
        for failure in ("pullRequests", "addLabelsToLabelable"):
            self.api.failure = failure
            with self.assertRaisesRegex(sync.SyncError, "permissions") as caught:
                self.apply(preview)
            self.assertNotIn("sensitive details", str(caught.exception))
        self.assertFalse(self.api.writes)
        self.assertIn("old", self.api.rows)

    def test_incomplete_or_foreign_assignment_results_prevent_writes(self):
        source = self.api.seed("old")
        preview = self.preview()
        info = {"hasNextPage": False, "endCursor": None}
        node = {"id": source, "name": "old",
                "repository": {"nameWithOwner": "example-owner/demo", "hasDiscussionsEnabled": False},
                "items": {"totalCount": 1, "nodes": [], "pageInfo": info}}
        for invalid in [None, node, dict(node, repository={"nameWithOwner": "other/demo"}),
                        dict(node, items={"totalCount": 0, "nodes": {}, "pageInfo": info}),
                        dict(node, items={"totalCount": 2, "nodes": [{"id": "a"}] * 2, "pageInfo": info})]:
            with patch.object(sync.LabelsAPI, "request", side_effect=[
                list(self.api.rows.values()), {"data": {"node": invalid}}
            ]), self.assertRaises(sync.SyncError):
                self.apply(preview)
        self.assertFalse(self.api.writes)

    def test_changed_destination_requires_another_preview(self):
        self.api.seed("old", "PR")
        target = self.api.seed("feature", "PR")
        preview = self.preview()
        self.api.assignments[target].clear()
        with self.assertRaisesRegex(sync.SyncError, "differs"):
            self.apply(preview)
        self.assertFalse(self.api.writes)

    def test_missing_copy_or_concurrent_edit_never_deletes_source(self):
        self.api.seed("old", "issue")
        self.api.seed("feature")
        preview = self.preview()
        for checks in [[{"issue"}, set(), set(), set()],
                       [{"issue"}, set(), {"issue"}],
                       [{"issue"}, set(), set(), {"issue"}, {"new"}]]:
            with patch.object(sync.LabelsAPI, "assignments", side_effect=checks):
                self.api.assignments["label-id-feature"].clear()
                with self.assertRaises(sync.SyncError):
                    self.apply(preview)
            self.assertIn("old", self.api.rows)
        self.apply(self.preview())
        self.assertNotIn("old", self.api.rows)
