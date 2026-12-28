"""Exercise updates with a stub CLI, a bare Git remote and a local PR recorder."""

import hashlib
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
        if os.getenv("TEST_PINNED_OPENWIKI") == "true":
            tool = Path(subprocess.check_output(["which", "openwiki"]).decode().strip()).parent.parent / "tool"
            (self.root / "tool").symlink_to(tool)
        else:
            inspection = patch.object(refresh, "inspect_tree", side_effect=self.local_inspection)
            inspection.start()
            self.addCleanup(inspection.stop)
        self.stub("openwiki", "exit 1")
        self.stub("gh", """
if [ "$1" = api ]; then cat > ../patch; exit 0; fi
case "$2" in
  list)
    if [ -f ../prs ]; then
      tip=$(git --git-dir=../origin.git rev-parse refs/heads/automation/openwiki)
      sed "s/HEAD_OID/$tip/g" ../prs
    else echo '[]'; fi ;;
  create)
    echo '[{"number":1,"headRefOid":"HEAD_OID","body":"Review note","baseRefName":"main","isDraft":true,"isCrossRepository":false}]' > ../prs ;;
  *) exit 2 ;;
esac
""")

    @staticmethod
    def local_inspection(operation, root, **data):
        # The pinned CLI is exercised separately by the documentation tools job.
        if operation == "filter":
            return {key: data[key] for key in ("old", "new")}
        return dict(stale=0, unresolved=0, broken=0, inconsistent=0, failures=[])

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
printf '{"gitHead":"%s","status":"complete","model":"example","command":"update","updatedAt":"2026-01-02T00:00:00Z"}' \\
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

    def run_generator(self, script, source="src", limit="100"):
        self.stub("openwiki", script + """
printf '{"gitHead":"%s","status":"complete","model":"example","command":"update","updatedAt":"2026-01-02T00:00:00Z"}' \\
  "$(git rev-parse HEAD)" > openwiki/.last-update.json
""")
        return refresh.prepare(self.repo, self.base, source, "openai", "example", "fictional-key", limit=limit)

    def test_inventory_needs_no_credentials_or_model_and_never_exports(self):
        os.environ.update(INVENTORY_ONLY="true", MODEL="", PROVIDER="", PROVIDER_KEY="")
        with patch.object(refresh, "generate", side_effect=AssertionError):
            refresh.main()
        self.assertFalse(self.artifact.exists())
        self.assertIn("changed=false", (self.root / "results").read_text())
        self.assertEqual((self.repo / "openwiki/index.md").read_text(), "Initial")

    def test_secondary_path_and_budget_and_checkpoint_roundtrip(self):
        (self.repo / "src/file").write_text("old")
        (self.repo / "example.txt").write_text("added")
        self.base = refresh.commit(self.repo)
        delta = self.run_generator("""
test "$OPENWIKI_MAX_PAGE_MODEL_CALLS" = 17
test "$OPENWIKI_PAGE_CONCURRENCY" = 1
test "$(cat example.txt)" = added
test "$(cat src/file)" = old
test ! -e private
echo Updated > openwiki/index.md
""", "src\nexample.txt", "17")
        self.assertEqual(refresh.checkpoint(delta[refresh.CHECKPOINT])["gitHead"], self.base)
        for name, content in delta.items():
            (self.repo / name).write_bytes(content)
        next_base = refresh.commit(self.repo)
        with patch.object(refresh, "generate", side_effect=AssertionError):
            self.assertEqual(refresh.prepare(self.repo, next_base, "example.txt\nsrc", "openai", "example", "k"), {})
            with self.assertRaises(ValueError):
                refresh.prepare(self.repo, next_base, "src", "openai", "example", "k")

    def test_no_metadata_only_draft_at_either_boundary(self):
        self.assertEqual(self.run_generator("true"), {})
        obj = json.loads(self.marker.read_text())
        obj["gitHead"] = self.base
        self.artifact.write_text(json.dumps(dict(base=self.base, files={refresh.CHECKPOINT: json.dumps(obj)})))
        self.assertFalse(self.deliver())
        self.assertFalse(self.tip())

    def test_no_partial_or_malformed_checkpoint(self):
        complete = json.loads(self.marker.read_text())
        for field, value in (("model", ""), ("command", "unexpected"), ("updatedAt", "bad"), ("status", "partial")):
            data = json.dumps({**complete, "gitHead": self.base, field: value})
            self.artifact.write_text(json.dumps(dict(base=self.base, files={refresh.CHECKPOINT: data})))
            with self.subTest(field=field), self.assertRaises(ValueError):
                self.deliver()
        self.artifact.unlink()
        self.stub("openwiki", """
echo updated >openwiki/index.md
printf '{"gitHead":"%s","status":"complete"}' "$(git rev-parse HEAD)" >openwiki/.last-update.json
""")
        with self.assertRaises(ValueError):
            refresh.main()
        self.assertFalse(self.artifact.exists())

    def test_reject_degraded_diagrams_and_stamped_links(self):
        for marker in ("mermaid parse failed", "broken internal link"):
            with self.subTest(marker=marker), self.assertRaises(ValueError):
                self.run_generator(f"echo '<!-- openwiki: {marker} -->' > openwiki/page.md")

    def test_invalid_scopes_and_model_budgets(self):
        for scope in ("src\n../x", "src\nopenwiki/index.md", "src\nAGENTS.md", ".git", "src\nmissing"):
            with self.subTest(scope=scope), self.assertRaises(ValueError):
                self.run_generator("exit 2", scope)
        for limit in ("0", "101", "-1", "1.5", "1e2"):
            with self.subTest(limit=limit), self.assertRaises(ValueError):
                self.run_generator("exit 2", limit=limit)
        os.environ["SOURCE_PATHS"] = "src"
        with self.assertRaises(ValueError):
            refresh.main()

    def test_reject_conflicting_configuration_and_hidden_entries(self):
        config = self.repo / ".openwiki.json"
        config.write_text('{"wikiDirectory":"other"}')
        self.base = refresh.commit(self.repo)
        with self.assertRaises(ValueError):
            self.run_generator("exit 2")
        config.unlink()
        (self.repo / "src/.env").write_text("example")
        self.base = refresh.commit(self.repo)
        with self.assertRaises(ValueError):
            self.run_generator("exit 2")

    def test_draft_summary_cites_changed_sources_and_preserves_notes(self):
        sidecar = {"claims": [{"evidence": [{"resource": "repo://src/file#L1"}]}]}
        files = {"openwiki/.claims/topic.json": json.dumps(sidecar), "openwiki/topic.md": "# Page"}
        summary = publish.review_summary(self.repo, self.base, files)
        self.assertIn("src/file", summary)
        self.assertIn("openwiki/topic.md", summary)
        self.assertNotIn("private", summary)
        draft = {"body": "Note\n" + summary + "\nEnd note", "number": 1}
        updated = publish.review_summary(self.repo, self.base, {"openwiki/new.md": "updated"})
        publish.update_summary(self.repo, "example/project", draft, updated)
        body = json.loads((self.root / "patch").read_text())["body"]
        self.assertEqual(body, "Note\n" + updated + "\nEnd note")

    @unittest.skipUnless(os.getenv("TEST_PINNED_OPENWIKI"), "requires installed CLI")
    def test_reject_invalid_or_removed_ignore_policy(self):
        for old, new in (("src/private", ""), ("", "!"), ("", "[abc]"), ("", "openwiki/")):
            with self.subTest(current=new), self.assertRaises(subprocess.CalledProcessError):
                refresh.inspect_tree("filter", self.repo, old=[], new=[], wiki=["openwiki/index.md"],
                                     previous=old, current=new)

    @unittest.skipUnless(os.getenv("TEST_PINNED_OPENWIKI"), "requires installed CLI")
    def test_exclusions_apply_before_reading_old_and_current_blobs(self):
        rules = self.repo / ".openwikiignore"
        rules.write_text("src/previous.txt\n")
        (self.repo / "src/previous.txt").write_text("old-only")
        (self.repo / "src/current.txt").write_text("hidden")
        previous = refresh.commit(self.repo)
        self.marker.write_text(json.dumps({**json.loads(self.marker.read_text()), "gitHead": previous}))
        rules.write_text("src/*.txt\n!src/allowed.txt\n!src/previous.txt\nsrc/.env\n")
        (self.repo / "src/.env").write_text("excluded")
        (self.repo / "src/previous.txt").write_text("approved")
        (self.repo / "src/file").write_text("changed")
        (self.repo / "src/allowed.txt").write_text("approved")
        self.base = refresh.commit(self.repo)
        with patch.object(refresh, "materialize", wraps=refresh.materialize) as copies:
            self.run_generator("""
test -e .openwikiignore
test ! -e src/current.txt
test ! -e src/.env
test -e src/allowed.txt
test "$(cat src/previous.txt)" = approved
echo Updated >openwiki/index.md
""")
            old, new = [call.args[2] for call in copies.call_args_list]
            self.assertNotIn("src/previous.txt", old)
            self.assertFalse({"src/.env", "src/current.txt"} & (old.keys() | new.keys()))

    @unittest.skipUnless(os.getenv("TEST_PINNED_OPENWIKI"), "requires installed CLI")
    def test_links_in_new_pages_index_and_anchors(self):
        create = "echo '# A topic' > openwiki/topic.md\n"
        for page, link in (("index", "absent.md"), ("second", "topic.md#missing")):
            with self.subTest(page=page), self.assertRaises(ValueError):
                self.run_generator(create + f"echo '[link]({link})' > openwiki/{page}.md")
        delta = self.run_generator(create + "echo '[link](topic.md#a-topic)' >openwiki/index.md")
        self.assertIn("openwiki/topic.md", delta)

    @unittest.skipUnless(os.getenv("TEST_PINNED_OPENWIKI"), "requires installed CLI")
    def test_inconsistent_page_version_blocks_publication(self):
        entry = {"pageVersion": "sha256:" + "0" * 64}
        manifest = {"schemaVersion": 1, "pages": {"/openwiki/topic.md": entry}}
        with self.assertRaises(ValueError):
            self.run_generator("echo Topic > openwiki/topic.md\n" +
                               f"echo '{json.dumps(manifest)}' > openwiki/.page-manifest.json")

    @unittest.skipUnless(os.getenv("TEST_PINNED_OPENWIKI"), "requires installed CLI")
    def test_offline_graph_escapes_page_content(self):
        (self.repo / "openwiki/index.md").write_text("[Topic](topic.md)\n")
        (self.repo / "openwiki/topic.md").write_text("# Test\n<script>unsafe()</script>")
        (self.repo / "openwiki/INSTRUCTIONS.md").write_text("private instructions")
        target = self.root / "reader"
        refresh.export_graph(self.repo, target)
        self.assertEqual({p.name for p in target.iterdir()}, {"graph.json", "index.html"})
        graph = json.loads((target / "graph.json").read_text())
        self.assertEqual(len(graph["edges"]), 1)
        reader = (target / "index.html").read_text()
        self.assertNotIn("private instructions", reader)
        self.assertNotIn("<script>", reader)
        self.assertIn("&lt;script&gt;", reader)
        self.assertIn("default-src 'none'", reader)

    @unittest.skipUnless(os.getenv("TEST_PINNED_OPENWIKI"), "requires installed CLI")
    def test_evidence_check_refuses_stale_missing_or_out_of_scope_citations(self):
        page = self.repo / "openwiki/topic.md"
        page.write_text("# Sample")
        claims = self.repo / "openwiki/.claims/topic.json"
        claims.parent.mkdir()
        document = {
            "schemaVersion": 1, "pageVersion": "sha256:" + hashlib.sha256(page.read_bytes()).hexdigest(),
            "claims": [{"id": "fact", "statement": "Sample fact", "evidence": [{
                "resource": "repo://src/file", "version": "repo-file-v1:sha256:" + hashlib.sha256(b"new").hexdigest()
            }]}],
        }
        for source, expected in (("src/file", (0, 0)), ("private", (1, 0)), ("absent", (0, 1))):
            document["claims"][0]["evidence"][0]["resource"] = "repo://" + source
            claims.write_text(json.dumps(document))
            names = {"openwiki/topic.md", "openwiki/.claims/topic.json", "src/file", "private"}
            state = refresh.report(self.repo, names)
            self.assertEqual((state["stale"], state["unresolved"]), expected)
            if expected != (0, 0):
                with self.assertRaises(ValueError):
                    refresh.report(self.repo, names, final=True)
        self.base = refresh.commit(self.repo)
        with patch.object(refresh, "generate", side_effect=AssertionError), self.assertRaises(ValueError):
            self.run_generator("exit 2")

    def test_retained_branch_and_ready_draft_are_never_overwritten(self):
        self.run_update()
        self.assertTrue(self.deliver())
        first = self.tip()
        for state in ("[]", '[{"isCrossRepository":false,"isDraft":false,"baseRefName":"main"}]'):
            self.prs.write_text(state)
            with self.assertRaises(ValueError):
                self.deliver()
            self.assertEqual(self.tip(), first)
