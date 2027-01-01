"""Shared validation and fixed commands for the Node.js composite actions."""

import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile


def flag(name):
    value = os.environ[name]
    if value not in ("true", "false"):
        raise SystemExit(f"{name} must be true or false.")
    return value == "true"


def checked(root, name, *, directory=False):
    # The lockfile also goes to a glob input and a single-line runner output.
    path = root / name
    if (not re.fullmatch(r"[a-zA-Z0-9_./@+-]+", name) or name.startswith("/")
            or ".." in Path(name).parts or path.resolve() != path):
        raise SystemExit("Use a checkout-relative path without symlinks, globbing or traversal.")
    if not (path.is_dir() if directory else path.is_file()):
        raise SystemExit("Missing package directory or required file. Check the selected paths.")
    return path


def package(name=None):
    root = Path(os.environ["GITHUB_WORKSPACE"]).resolve()
    directory = checked(root, os.environ["PACKAGE_DIR"] if name is None else name, directory=True)
    checked(directory, "package.json")
    lock = checked(directory, "package-lock.json")
    if (directory / "npm-shrinkwrap.json").exists():
        raise SystemExit("npm-shrinkwrap.json overrides the selected package-lock.json.")
    return root, directory, lock


def packages():
    names = [os.environ["PACKAGE_DIR"]]
    names.extend(os.environ["EXTRA_DIRS"].splitlines())
    selected = [package(name) for name in names]
    if len({directory for _, directory, _ in selected}) != len(selected):
        raise SystemExit("Each package directory must be distinct.")
    return selected


def setup():
    selected = packages()
    root, directory, _ = selected[0]
    flag("INSTALL")
    version, filename = os.environ["NODE_SPEC"], os.environ["NODE_FILE"]
    if bool(version) == bool(filename):
        raise SystemExit("Specify exactly one of node-version and node-version-file.")
    if filename:
        version = checked(root, filename).read_text(encoding="utf-8").strip()
    if not re.fullmatch(r"v?[0-9]+(?:\.[0-9]+){0,2}", version):
        raise SystemExit("Expected a numeric Node.js version such as 24 or 24.1.0.")
    cache = "npm" if flag("CACHE_NPM") else ""
    with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as output:
        print(f"version={version.removeprefix('v')}", file=output)
        print(f"directory={directory.relative_to(root)}", file=output)
        locks = [str(lock.relative_to(root)) for _, _, lock in selected]
        if len(locks) == 1:
            print(f"lockfile={locks[0]}", file=output)
        else:
            # Each line is a validated path ending in /package-lock.json.
            print("lockfile<<LOCKFILES", *locks, "LOCKFILES", sep="\n", file=output)
        print(f"cache={cache}", file=output)


def install_additional():
    # The first package was installed by the original shell step. Check later
    # paths again in case a previous lifecycle hook changed the checkout.
    for root, directory, _ in packages()[1:]:
        package(str(directory.relative_to(root)))
        result = subprocess.run(["npm", "ci", "--no-audit", "--no-fund"], cwd=directory)
        if result.returncode:
            raise SystemExit("Locked dependency installation failed.")


def audit():
    levels = ("low", "moderate", "high", "critical")
    threshold = os.environ["AUDIT_LEVEL"]
    if threshold not in levels:
        raise SystemExit("Choose low, moderate, high or critical as the audit severity.")
    mode = "--omit=dev" if flag("OMIT_DEV") else "--include=dev"
    if not flag("AUDIT_ENABLED"):
        print("Registry audit skipped. Set enabled to true to opt in.")
        return
    _, directory, _ = package()
    result = subprocess.run(
        ["npm", "audit", "--json", "--package-lock-only", f"--audit-level={threshold}", mode],
        cwd=directory, stdin=subprocess.DEVNULL, capture_output=True, timeout=180,
    )
    # npm can exit 1 for findings and for registry failures. Never echo the report.
    try:
        report = json.loads(result.stdout)
        counts = report["metadata"]["vulnerabilities"]
        values = [counts[level] for level in levels]
        if ("error" in report or result.returncode not in (0, 1)
                or any(type(n) is not int or n < 0 for n in values)):
            raise ValueError
        blocked = any(values[levels.index(threshold):])
        if result.returncode and not blocked:
            raise ValueError
    except (KeyError, TypeError, ValueError):
        raise SystemExit("Audit unavailable. Check registry connectivity and npm configuration.")
    print("npm audit counts " + ", ".join(f"{level}={counts[level]}" for level in levels))
    if blocked:
        raise SystemExit(f"Findings meet the {threshold} threshold. Review npm audit locally.")


def worker():
    _, directory, lock = package()
    local = checked(directory, "node_modules/wrangler", directory=True)
    manifest = json.loads(checked(local, "package.json").read_bytes())
    metadata = json.loads(lock.read_bytes()).get("packages", {}).get("node_modules/wrangler", {})
    if (manifest.get("name") != "wrangler" or not metadata.get("version")
            or metadata["version"] != manifest.get("version") or metadata.get("link")):
        raise SystemExit("Wrangler must match the local lockfile. Run npm ci with dev dependencies.")
    entry = checked(local, "bin/wrangler.js")
    env = {k: v for k, v in os.environ.items() if not k.startswith(("CF_", "CLOUDFLARE_", "WRANGLER_"))}
    with tempfile.TemporaryDirectory() as temporary:
        env.update(HOME=temporary, XDG_CONFIG_HOME=temporary, WRANGLER_SEND_METRICS="false",
                   WRANGLER_LOG_PATH=f"{temporary}/wrangler.log")
        result = subprocess.run(
            ["node", str(entry), "deploy", "--dry-run", "--outdir", f"{temporary}/bundle"],
            cwd=directory, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL, timeout=300,
        )
        if result.returncode:
            raise SystemExit("Worker dry run failed. Check the entry point, build output and Wrangler configuration locally.")
    print("Worker dry run passed.")


if __name__ == "__main__":
    try:
        {"setup": setup, "install-additional": install_additional, "worker": worker, "audit": audit}[sys.argv[1]]()
    except subprocess.TimeoutExpired:
        raise SystemExit("Check timed out. Verify the tool and network availability.")
    except (OSError, ValueError, AttributeError, RuntimeError):
        raise SystemExit("Unable to read package files or run the required tool. Check paths, JSON and tool installation.")
