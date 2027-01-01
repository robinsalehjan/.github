"""Exercise the platform actions without changing the host toolchain."""

import hashlib
import io
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "actions"))
import macos_tools as tools


class MacToolsTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.out = self.root / "output"
        self.env = self.root / "env"
        self.path = self.root / "path"
        environment = patch.dict(os.environ, dict(
            GITHUB_OUTPUT=str(self.out), GITHUB_ENV=str(self.env), GITHUB_PATH=str(self.path),
            RUNNER_TEMP=str(self.root), PATH=str(self.root) + os.pathsep + os.environ["PATH"],
            FORMULAE="jq\njq", XCODE_VERSION="", CHECK_METAL="false", DEVELOPER_DIR="",
            SWIFTLINT_VERSION="", SWIFTFORMAT_VERSION="", LOG=str(self.root / "log"),
        ))
        environment.start()
        self.addCleanup(environment.stop)

    def stub(self, name, body):
        script = self.root / name
        script.write_text("#!/bin/sh\nset -eu\n" + body)
        script.chmod(0o700)

    def test_reject_malformed_list_before_first_install(self):
        for name in ("--help", "../tool", "x; id", "tap/tool", "two names", "a$(id)", "@2"):
            with patch.dict(os.environ, FORMULAE="jq\n" + name), self.assertRaises(ValueError), \
                    patch.object(tools, "run", side_effect=AssertionError):
                tools.brew()

    def test_brew_install_then_reuse(self):
        self.stub("brew", """
if [ "$1" = list ]; then
  if [ -f "$LOG" ]; then echo "$4 1.0"; exit 0; fi
  exit 1
fi
echo "$*" >> "$LOG"
""")
        tools.brew()
        tools.brew()
        self.assertEqual((self.root / "log").read_text(), "install --formula jq\n")

    @patch.object(tools, "time")
    def test_bounded_transient_retry(self, clock):
        self.stub("brew", """
if [ "$1" = list ]; then exit 1; fi
echo 'HTTP 503' >&2
exit 1
""")
        with self.assertRaisesRegex(ValueError, "jq after 3"):
            tools.brew()
        self.assertEqual([c.args[0] for c in clock.sleep.call_args_list], [1, 2])

    @patch.object(tools, "time")
    def test_permanent_failure(self, clock):
        self.stub("brew", "exit 1")
        with self.assertRaisesRegex(ValueError, "jq after 1"):
            tools.brew()
        clock.sleep.assert_not_called()

    def developer(self):
        directory = self.root / "Xcode_16.4.app/Contents/Developer"
        directory.mkdir(parents=True)
        self.stub("xcode-select", f'echo "{directory}"')
        self.stub("xcodebuild", f'test "$DEVELOPER_DIR" = "{directory}"\necho "Xcode 16.4"')
        return directory

    def test_default_and_explicit_xcode(self):
        developer = self.developer()
        tools.xcode(self.root)
        self.assertIn(f"DEVELOPER_DIR={developer}", self.env.read_text())
        os.environ["XCODE_VERSION"] = "16.4"
        tools.xcode(self.root)
        self.assertEqual(self.out.read_text().count("version=16.4\n"), 2)

    def test_unavailable_or_mislabelled_xcode(self):
        self.developer()
        for version in ("19.0", "16", "latest", "../16.4"):
            with patch.dict(os.environ, XCODE_VERSION=version), self.assertRaises(ValueError):
                tools.xcode(self.root)
        self.stub("xcodebuild", 'echo "Xcode 16.3"')
        with patch.dict(os.environ, XCODE_VERSION="16.4"), self.assertRaises(ValueError):
            tools.xcode(self.root)
        self.assertFalse(self.env.exists())

    def test_metal_probe_precedes_environment_change(self):
        self.developer()
        os.environ["CHECK_METAL"] = "true"
        self.stub("xcrun", "exit 1")
        with self.assertRaisesRegex(ValueError, "Metal"):
            tools.xcode(self.root)
        self.assertFalse(self.env.exists())
        self.stub("xcrun", 'test -s "$5"\necho object > "$7"')
        tools.xcode(self.root)
        self.assertTrue(self.env.exists())

    def test_platform_and_version_checks(self):
        for system, machine, operation in (("Linux", "aarch64", "swift"), ("Linux", "x86_64", "xcode"),
                                           ("Linux", "x86_64", "brew"), ("Windows", "AMD64", "swift")):
            with self.subTest(system=system, machine=machine, operation=operation), \
                    patch.object(tools.platform, "system", return_value=system), \
                    patch.object(tools.platform, "machine", return_value=machine), \
                    self.assertRaisesRegex(ValueError, "macOS"):
                tools.main(operation)
        for version in ("", "latest", "0000", "../../tool"):
            with patch.dict(os.environ, SWIFTLINT_VERSION=version), self.assertRaises(ValueError):
                tools.swift(tools.MACOS_PINS)
        self.assertFalse(self.path.exists())

    def test_archive_install_reuse_and_tampering(self):
        for system, arch, pins in (("Darwin", "arm64", tools.MACOS_PINS),
                                   ("Darwin", "x86_64", tools.MACOS_PINS),
                                   ("Linux", "x86_64", tools.LINUX_X64_PINS)):
            with patch.object(tools.platform, "system", return_value=system), \
                    patch.object(tools.platform, "machine", return_value=arch):
                self.check_archives(pins, system, arch)

    def check_archives(self, pins, system, arch):
        for (name, version), (repo, asset, member, _) in pins.items():
            with self.subTest(name=name, version=version, system=system, arch=arch):
                buffer = io.BytesIO()
                with zipfile.ZipFile(buffer, "w") as archive:
                    archive.writestr(member, f"#!/bin/sh\necho {version}\n# {system} {arch}\n")
                release = self.root / asset
                release.write_bytes(buffer.getvalue())
                digest = hashlib.sha256(buffer.getvalue()).hexdigest()
                self.stub("curl", f'while [ "$1" != --output ]; do shift; done\ncp "{release}" "$2"')
                with patch.dict(pins, {(name, version): (repo, asset, member, digest)}), \
                        patch.dict(os.environ, {name.upper() + "_VERSION": version}):
                    tools.main("swift")
                    self.stub("curl", "exit 1")
                    tools.main("swift")
                    binary = Path(self.path.read_text().splitlines()[-1]) / name
                    self.assertIn(f"{name}-path={binary}", self.out.read_text())
                    self.assertEqual(subprocess.check_output([binary], text=True).strip(), version)
                    (self.root / f"{name}-{digest}.zip").write_bytes(b"bad")
                    with self.assertRaisesRegex(ValueError, "Integrity"):
                        tools.main("swift")

    def test_no_platform_fallback_or_partial_outputs(self):
        with patch.dict(os.environ, SWIFTLINT_VERSION="0.65.0", SWIFTFORMAT_VERSION="0.64.8"), \
                patch.object(tools, "archive") as archive:
            with self.assertRaisesRegex(ValueError, "reviewed"):
                tools.swift(tools.MACOS_PINS)
            archive.assert_not_called()
            archive.side_effect = [b"#!/bin/sh\necho 0.65.0", b"#!/bin/sh\necho 0.0.0"]
            with self.assertRaisesRegex(ValueError, "Unexpected swiftformat"):
                tools.swift(tools.LINUX_X64_PINS)
        self.assertFalse(self.out.exists())
        self.assertFalse(self.path.exists())

    def test_bad_download_or_version_produces_no_outputs(self):
        os.environ["SWIFTLINT_VERSION"] = "0.65.1"
        self.stub("curl", 'while [ "$1" != --output ]; do shift; done\necho bad > "$2"')
        with self.assertRaisesRegex(ValueError, "Integrity"):
            tools.swift(tools.MACOS_PINS)
        with patch.object(tools, "archive", return_value=b"#!/bin/sh\necho 0.0.0"), \
                self.assertRaisesRegex(ValueError, "Unexpected"):
            tools.swift(tools.MACOS_PINS)
        self.assertFalse(self.out.exists())
        self.assertFalse(self.path.exists())
