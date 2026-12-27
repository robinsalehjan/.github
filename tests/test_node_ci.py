"""Exercise the action entry point without network requests or npm packages."""

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "actions/node_ci.py"


class NodeChecks(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.bin = self.root / "bin"
        self.bin.mkdir()
        self.output = self.root / "outputs"
        self.make_package(self.root)
        self.env = {
            "PATH": str(self.bin) + os.pathsep + os.environ["PATH"],
            "GITHUB_WORKSPACE": str(self.root), "GITHUB_OUTPUT": str(self.output),
            "PACKAGE_DIR": ".", "NODE_SPEC": "24", "NODE_FILE": "", "CACHE_NPM": "false",
            "AUDIT_LEVEL": "high", "OMIT_DEV": "false", "AUDIT_ENABLED": "true",
        }
        # Even an unexpected call cannot fall back to a networked tool.
        self.stub("npm", "exit 9")
        self.stub("node", "exit 9")

    def stub(self, name, content):
        tool = self.bin / name
        tool.write_text("#!/bin/sh\nset -eu\n" + content + "\n")
        tool.chmod(0o755)

    def make_package(self, path):
        path.mkdir(exist_ok=True)
        (path / "package.json").write_text("{}")
        (path / "package-lock.json").write_text(json.dumps({
            "packages": {"node_modules/wrangler": {"version": "4.0.0"}},
        }))

    def check(self, operation, error=None, **overrides):
        result = subprocess.run(
            [sys.executable, "-I", "-B", SCRIPT, operation], cwd=self.root,
            env={**self.env, **overrides}, text=True, capture_output=True, timeout=15,
        )
        output = result.stdout + result.stderr
        self.assertNotIn("sensitive", output)
        if error:
            self.assertNotEqual(result.returncode, 0, output)
            self.assertIn(error, output)
        else:
            self.assertEqual(result.returncode, 0, output)
        return output

    def test_root_no_cache(self):
        self.check("setup")
        self.assertEqual(self.output.read_text(),
                         "version=24\ndirectory=.\nlockfile=package-lock.json\ncache=\n")

    def test_nested_cache_with_root_version_file(self):
        self.make_package(self.root / "web")
        (self.root / ".nvmrc").write_text("v22.14.0\n")
        self.check("setup", NODE_SPEC="", NODE_FILE=".nvmrc", PACKAGE_DIR="./web", CACHE_NPM="true")
        self.assertEqual(self.output.read_text(),
                         "version=22.14.0\ndirectory=web\nlockfile=web/package-lock.json\ncache=npm\n")

    def test_invalid_version_and_cache(self):
        self.check("setup", "exactly one", NODE_FILE=".nvmrc")
        self.check("setup", "exactly one", NODE_SPEC="")
        self.check("setup", "numeric", NODE_SPEC="24\ncache=npm")
        self.check("setup", "Missing", NODE_SPEC="", NODE_FILE=".nvmrc")
        self.check("setup", "true or false", CACHE_NPM="yes")
        self.assertFalse(self.output.exists())

    def test_reject_unsafe_path_or_ambiguous_lockfile(self):
        (self.root / "shortcut").symlink_to(self.root)
        for name in ("", "..", str(self.root), "shortcut", "*", ".\ncache=npm", "a/../b"):
            with self.subTest(name=name):
                self.check("setup", "checkout-relative", PACKAGE_DIR=name)
        self.check("setup", "checkout-relative", NODE_SPEC="", NODE_FILE="../node")
        shrinkwrap = self.root / "npm-shrinkwrap.json"
        shrinkwrap.touch()
        self.check("setup", "overrides")
        shrinkwrap.unlink()
        lock = self.root / "package-lock.json"
        lock.unlink()
        self.check("setup", "Missing")
        lock.symlink_to(self.root / "package.json")
        self.check("setup", "checkout-relative")

    def test_audit_disabled_or_invalid_never_runs(self):
        self.stub("npm", "touch called")
        self.assertIn("skipped", self.check("audit", AUDIT_ENABLED="false"))
        self.check("audit", "Choose", AUDIT_LEVEL="low --fix")
        self.check("audit", "true or false", OMIT_DEV="yes")
        self.check("audit", "true or false", AUDIT_ENABLED="yes")
        self.assertFalse((self.root / "called").exists())

    def report(self, status, **counts):
        data = dict(low=0, moderate=0, high=0, critical=0)
        data.update(counts)
        response = {"metadata": {"vulnerabilities": data}, "vulnerabilities": {"sensitive": {}}}
        (self.root / "result").write_text(json.dumps(response))
        self.stub("npm", f'echo "$*" > args\ncat result\necho sensitive >&2\nexit {status}')

    def test_audit_below_threshold(self):
        self.report(0, moderate=2)
        self.assertIn("moderate=2", self.check("audit", OMIT_DEV="true"))
        self.assertEqual((self.root / "args").read_text().strip(),
                         "audit --json --package-lock-only --audit-level=high --omit=dev")

    def test_audit_blocking_and_malformed(self):
        self.report(1, high=1)
        self.check("audit", "high threshold")
        self.assertIn("--include=dev", (self.root / "args").read_text())
        self.report(0, critical=1)
        self.check("audit", "moderate threshold", AUDIT_LEVEL="moderate")
        self.report(0, low=-1)
        self.check("audit", "unavailable")
        self.report(1)
        self.check("audit", "unavailable")
        self.stub("npm", "echo sensitive >&2\nexit 1")
        self.check("audit", "unavailable")

    def test_fixed_worker_command_and_cleanup(self):
        self.check("worker", "Missing")
        local = self.root / "node_modules/wrangler"
        (local / "bin").mkdir(parents=True)
        (local / "bin/wrangler.js").touch()
        manifest = local / "package.json"
        manifest.write_text('{"name":"wrangler","version":"5.0.0"}')
        self.check("worker", "must match")
        manifest.write_text('{"name":"wrangler","version":"4.0.0"}')
        self.stub("node", """
test -z "${CLOUDFLARE_API_TOKEN-}"
test "$WRANGLER_SEND_METRICS" = false
printf '%s\\n' "$@" > args
mkdir "$5"
echo sensitive
echo sensitive >&2
exit "$STATUS"
""")
        for status in ("0", "1"):
            self.check("worker", "dry run failed" if status == "1" else None,
                       STATUS=status, CLOUDFLARE_API_TOKEN="sensitive", EXTRA_ARGS="--live")
            *args, bundle = (self.root / "args").read_text().splitlines()
            self.assertEqual(args, [str(local / "bin/wrangler.js"), "deploy", "--dry-run", "--outdir"])
            self.assertFalse(Path(bundle).parent.exists())
