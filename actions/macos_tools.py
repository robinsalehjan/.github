"""macOS and Linux setup helpers. No repository files or deployment credentials required."""

import hashlib
import io
import os
from pathlib import Path
import platform
import re
import subprocess
import sys
import tempfile
import time
import zipfile


# (tool, version) -> (repository, asset, exact member, SHA-256)
MACOS_PINS = {
    ("swiftlint", "0.65.1"): ("realm/SwiftLint", "portable_swiftlint.zip", "swiftlint",
                             "c1e429b0599cf1b516f369a2d9ec04eaf0e436f3c12b637df8851fa52ff694d0"),
    ("swiftformat", "0.64.8"): ("swiftformat/SwiftFormat", "swiftformat.zip", "swiftformat",
                               "0e72c4bbd35c795723fcb1d9baf672eecac1a9569fed1bd8afc2f79f0c0ce67b"),
}
LINUX_X64_PINS = {
    ("swiftlint", "0.65.0"): ("realm/SwiftLint", "swiftlint_linux_amd64.zip", "swiftlint",
                             "79306a34e5c7cc55a220cd108cbb861dcad5f10138dcdf261e2624ae8b0a486b"),
    ("swiftlint", "0.65.1"): ("realm/SwiftLint", "swiftlint_linux_amd64.zip", "swiftlint",
                             "caeed6f4a679c35539ffaf124f6c4ab4a8416917f7d8796279dc52b74026059d"),
    ("swiftformat", "0.64.8"): ("swiftformat/SwiftFormat", "swiftformat_linux.zip", "swiftformat_linux",
                               "948ceac1e546861725c884027d67af936ceeea0e28ef52d269893e625559ce32"),
}
TRANSIENT = re.compile(
    r"timed? out|timeout|connection (?:reset|refused)|temporary failure|could not resolve host|"
    r"temporarily unavailable|another .* process has already locked|"
    r"(?:http(?:/\S+)?|error:?)\s+(?:408|429|50[0234])\b", re.I)


def record(destination, value):
    if len(value.splitlines()) != 1 or "\r" in value or "\n" in value:
        raise ValueError("Invalid runner output.")
    with open(os.environ[destination], "a", encoding="utf-8") as output:
        print(value, file=output)


def run(args, *, env=None, timeout=60):
    return subprocess.run(args, env=env, stdin=subprocess.DEVNULL, capture_output=True,
                          timeout=timeout, text=True, errors="replace")


def brew():
    names = list(dict.fromkeys(line.strip() for line in os.environ["FORMULAE"].splitlines() if line.strip()))
    if not names or any(not re.fullmatch(r"[a-z0-9][a-z0-9._+-]*(?:@[0-9]+(?:\.[0-9]+)*)?", n)
                        for n in names):
        raise ValueError("Expected Homebrew core formula names, one per line.")
    env = dict(os.environ, HOMEBREW_NO_AUTO_UPDATE="1", HOMEBREW_NO_ANALYTICS="1",
               HOMEBREW_NO_INSTALL_CLEANUP="1")
    for name in names:
        for attempt in range(3):
            try:
                result = run(["brew", "list", "--formula", "--versions", name], env=env)
                if result.returncode == 0 and result.stdout.strip():
                    print(f"{name} already installed.")
                    break
                # A missing formula normally returns 1 and no output.
                if result.returncode in (0, 1) and (not result.stderr.strip() or "No such keg:" in result.stderr):
                    result = run(["brew", "install", "--formula", name], env=env, timeout=300)
                    if result.returncode == 0:
                        print(f"Installed {name}.")
                        break
                retry = TRANSIENT.search(result.stderr + result.stdout)
            except subprocess.TimeoutExpired:
                retry = True
            if not retry or attempt == 2:
                raise ValueError(f"Homebrew setup failed for {name} after {attempt + 1} attempt(s).")
            time.sleep(2 ** attempt)


def xcode(applications=Path("/Applications")):
    request = os.environ["XCODE_VERSION"]
    metal = os.environ["CHECK_METAL"]
    if metal not in ("true", "false") or (request and not re.fullmatch(r"\d+\.\d+(?:\.\d+)?", request)):
        raise ValueError("Use an exact Xcode version or leave it empty. Metal takes true or false.")
    if request:
        preferred = applications / f"Xcode_{request}.app"
        candidates = [p / "Contents/Developer" for p in [preferred, *sorted(applications.glob("Xcode*.app"))]]
    else:
        active = os.getenv("DEVELOPER_DIR")
        if not active:
            selected = run(["xcode-select", "-p"])
            if selected.returncode:
                raise ValueError("Cannot determine the selected Xcode.")
            active = selected.stdout.strip()
        path = Path(active)
        candidates = [path / "Contents/Developer" if path.suffix == ".app" else path]

    for developer in dict.fromkeys(candidates):
        if not developer.is_absolute() or not developer.is_dir():
            continue
        env = dict(os.environ, DEVELOPER_DIR=str(developer))
        result = run(["xcodebuild", "-version"], env=env)
        match = re.search(r"^Xcode (\d+\.\d+(?:\.\d+)?)$", result.stdout, re.M)
        if result.returncode or not match or (request and match[1] != request):
            continue
        if metal == "true":
            with tempfile.TemporaryDirectory() as tmp:
                source = Path(tmp) / "sample.metal"
                obj = source.with_suffix(".air")
                source.write_text("#include <metal_stdlib>\nkernel void sample_kernel() {}\n")
                result = run(["xcrun", "--sdk", "macosx", "metal", "-c", str(source), "-o", str(obj)], env=env)
                if result.returncode or not obj.is_file() or not obj.stat().st_size:
                    raise ValueError("The selected Xcode cannot compile the Metal sample.")
        record("GITHUB_ENV", f"DEVELOPER_DIR={developer}")
        record("GITHUB_OUTPUT", f"developer-dir={developer}")
        record("GITHUB_OUTPUT", f"version={match[1]}")
        print(f"Selected Xcode {match[1]}.")
        return
    raise ValueError("Requested Xcode is unavailable or failed version verification.")


def archive(name, version, pin, temp):
    repo, asset, member, digest = pin
    cache = temp / f"{name}-{digest}.zip"
    if cache.is_symlink():
        raise ValueError("Refusing a linked tool archive.")
    if cache.exists():
        data = cache.read_bytes()
    else:
        url = f"https://github.com/{repo}/releases/download/{version}/{asset}"
        with tempfile.TemporaryDirectory(dir=temp) as work:
            target = Path(work) / "download"
            cmd = ["curl", "-q", "--proto", "=https", "--proto-redir", "=https", "--fail", "--silent",
                   "--location", "--retry", "2", "--max-time", "90", "--output", str(target), url]
            if run(cmd, timeout=300).returncode:
                raise ValueError(f"Failed to download {name}.")
            data = target.read_bytes()
    if hashlib.sha256(data).hexdigest() != digest:
        raise ValueError(f"Integrity check failed for {name}. Discard the job cache.")
    if not cache.exists():
        with cache.open("xb") as output:
            output.write(data)
    with zipfile.ZipFile(io.BytesIO(data)) as package:
        return package.read(member)


def swift(pins):
    selected = {name: os.getenv(name.upper() + "_VERSION") for name in ("swiftlint", "swiftformat")}
    selected = {name: version for name, version in selected.items() if version}
    if not selected or any(key not in pins for key in selected.items()):
        raise ValueError("Select at least one tool and use only the reviewed versions.")
    temp = Path(os.environ["RUNNER_TEMP"]).resolve(strict=True)
    directory = Path(tempfile.mkdtemp(prefix="swift-tools-", dir=temp))
    for name, version in selected.items():
        binary = directory / name
        binary.write_bytes(archive(name, version, pins[name, version], temp))
        binary.chmod(0o700)
        result = run([str(binary), "version" if name == "swiftlint" else "--version"])
        if result.returncode or result.stdout.strip() != version:
            raise ValueError(f"Unexpected {name} version.")
    record("GITHUB_PATH", str(directory))
    for name, version in selected.items():
        record("GITHUB_OUTPUT", f"{name}-path={directory / name}")
        record("GITHUB_OUTPUT", f"{name}-version={version}")
        print(f"Verified {name} {version}.")


def main(operation):
    system, machine = platform.system(), platform.machine()
    if operation == "swift" and system == "Linux" and machine == "x86_64":
        return swift(LINUX_X64_PINS)
    if system != "Darwin" or machine not in ("arm64", "x86_64"):
        raise ValueError("Expected macOS on Apple silicon or Intel, or Linux x86_64 for Swift tools only.")
    if operation == "swift":
        return swift(MACOS_PINS)
    {"brew": brew, "xcode": xcode}[operation]()


if __name__ == "__main__":
    try:
        main(sys.argv[1])
    except ValueError as error:
        sys.exit(str(error))
    except (KeyError, OSError, subprocess.SubprocessError, zipfile.BadZipFile):
        sys.exit("Tool setup failed. Check the runner, network and requested tool versions.")
