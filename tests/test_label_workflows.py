"""Exercise the dispatch guard offline and check the reusable workflow boundaries."""

import re
import subprocess
import textwrap
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
WORKFLOWS = ROOT / ".github/workflows"
PREVIEW = (WORKFLOWS / "preview-labels.yml").read_text()
APPLY = (WORKFLOWS / "apply-labels.yml").read_text()


class LabelWorkflows(unittest.TestCase):
    def test_dispatch_guard(self):
        # Run the workflow's own shell fragment with synthetic event values.
        authorize, writer = APPLY.split("\n  apply:\n")
        self.assertIn("permissions: {}", authorize)
        self.assertNotIn(": write", authorize)
        self.assertIn("APPLY: ${{ github.event.inputs.apply }}", authorize)
        self.assertIn("DEFAULT_BRANCH: ${{ github.event.repository.default_branch }}", authorize)
        self.assertIn("needs: authorize", writer)
        self.assertNotIn("continue-on-error", APPLY)
        self.assertNotIn("always()", writer)
        script = textwrap.dedent(authorize.split("run: |\n")[1])
        main = "refs/heads/trunk"
        for event, ref, branch, value, allowed in (
            ("workflow_dispatch", main, "trunk", "true", True),
            ("workflow_dispatch", main, "trunk", "false", False),
            ("workflow_dispatch", main, "trunk", "", False),
            ("workflow_dispatch", main, "trunk", "true ", False),
            ("workflow_dispatch", main, "", "true", False),
            ("workflow_dispatch", main, "Trunk", "true", False),
            ("workflow_dispatch", "refs/tags/trunk", "trunk", "true", False),
            ("workflow_dispatch", "refs/heads/topic", "trunk", "true", False),
            ("schedule", main, "trunk", "true", False),
            ("push", main, "trunk", "true", False),
            ("pull_request_target", main, "trunk", "true", False),
        ):
            with self.subTest(event=event, ref=ref, branch=branch, value=value):
                result = subprocess.run(
                    ["bash", "-eo", "pipefail", "-c", script], capture_output=True, text=True,
                    env={"GITHUB_EVENT_NAME": event, "GITHUB_REF": ref,
                         "APPLY": value, "DEFAULT_BRANCH": branch},
                )
                self.assertEqual(result.returncode, 0 if allowed else 1, result.stderr)
                if not allowed:
                    self.assertIn("Dispatch manually", result.stderr)

    def test_same_action_and_config_with_distinct_permissions(self):
        pins = []
        for workflow, permission, apply in ((PREVIEW, "read", "false"), (APPLY, "write", "true")):
            self.assertIn("permissions: {}", workflow)
            self.assertIn("contents: read\n      issues: " + permission, workflow)
            self.assertEqual(workflow.count(": write"), int(apply == "true"))
            self.assertNotIn("secrets:", workflow)
            self.assertIn("if: inputs.use-local-config", workflow)
            self.assertIn("sparse-checkout: /.github/local-labels.json", workflow)
            self.assertIn("persist-credentials: false", workflow)
            self.assertIn("config: ${{ inputs.use-local-config && '.github/local-labels.json' || '' }}", workflow)
            self.assertIn(f"apply: '{apply}'", workflow)
            self.assertIn("migrations: 'off'", workflow)
            uses = re.findall(r"uses: (\S+)", workflow)
            self.assertEqual(len(uses), 2)
            self.assertRegex(uses[0], r"^actions/checkout@[0-9a-f]{40}$")
            self.assertRegex(uses[1], r"^robinsalehjan/\.github/actions/sync-labels@[0-9a-f]{40}$")
            pins.append(uses)
        self.assertEqual(*pins)

    def test_example_schedules_only_read_only_previews(self):
        example = (ROOT / "examples/managed-labels.yml").read_text()
        preview, apply = example.split("\n  apply:\n")
        self.assertIn("type: boolean\n        default: false", preview)
        self.assertIn("issues: read", preview)
        self.assertNotIn(": write", preview)
        self.assertIn("if: github.event_name == 'workflow_dispatch' && inputs.apply", apply)
        self.assertIn("github.event.repository.default_branch", apply)
        self.assertIn("issues: write", apply)
        for block, name in ((preview, "preview"), (apply, "apply")):
            self.assertIn(f"/.github/workflows/{name}-labels.yml@", block)
            self.assertIn("use-local-config: true", block)
            self.assertNotIn("secrets:", block)
