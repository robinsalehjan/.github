"""Validate caller-controlled release inputs and produce a local changelog."""

import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

NUMBER = r"(?:0|[1-9][0-9]*)"
IDENTIFIER = r"[0-9A-Za-z-]+"
VERSION = re.compile(
    rf"{NUMBER}\.{NUMBER}\.{NUMBER}"
    rf"(?:-(?P<pre>{IDENTIFIER}(?:\.{IDENTIFIER})*))?"
    rf"(?:\+{IDENTIFIER}(?:\.{IDENTIFIER})*)?"
)
SHA = re.compile("[0-9a-f]{40}")


def flag(value):
    if value not in ("true", "false"):
        raise ValueError("Expected true or false.")
    return value == "true"


def version(tag, prefix="v", expected=None):
    if (len(tag) > 255 or not re.fullmatch("[A-Za-z0-9_+-]*", prefix)
            or prefix.startswith("-") or not tag.startswith(prefix)):
        raise ValueError("Unexpected tag prefix or length.")
    value = tag[len(prefix):]
    match = VERSION.fullmatch(value)
    if not match:
        raise ValueError("Expected a Semantic Versioning 2.0 tag.")
    pre = match["pre"]
    if pre and any(s.isdigit() and s.startswith("0") and len(s) > 1 for s in pre.split(".")):
        raise ValueError("Invalid numeric prerelease identifier.")
    if expected is not None and value != expected:
        raise ValueError("Declared version does not match the tag.")
    return value, bool(pre)


def relative(name):
    if not all(re.fullmatch("[A-Za-z0-9_][A-Za-z0-9_.-]*", part) and not part.endswith(".")
               for part in name.split("/")):
        raise ValueError("Expected a relative file path.")
    return name


def declared_version(text):
    def unique(pairs):
        obj = dict(pairs)
        if len(obj) != len(pairs):
            raise ValueError("Duplicate package property.")
        return obj

    obj = json.loads(text, object_pairs_hook=unique)
    if not isinstance(obj, dict) or not isinstance(obj.get("version"), str) or not obj["version"]:
        raise ValueError("Missing package version.")
    return obj["version"]


def validate():
    package = os.getenv("PACKAGE_FILE", "")
    expected = os.getenv("EXPECTED_VERSION", "") or None
    if package:
        if expected is not None:
            raise ValueError("Choose a single version comparison.")
        path = Path(os.environ["GITHUB_WORKSPACE"]).resolve() / relative(package)
        if path.resolve(strict=True) != path or not path.is_file() or path.stat().st_size > 1_000_000:
            raise ValueError("Expected a regular package file within the checkout.")
        expected = declared_version(path.read_bytes())
    value, pre = version(os.environ["RELEASE_TAG"], os.environ["TAG_PREFIX"], expected)
    with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as output:
        print(f"version={value}", file=output)
        print(f"prerelease={str(pre).lower()}", file=output)
    print("Release version validated.")


def git(root, *args):
    return subprocess.check_output(["git", *args], cwd=root, stdin=subprocess.DEVNULL,
                                   stderr=subprocess.DEVNULL, timeout=120)


def revision(root, ref):
    if not SHA.fullmatch(ref) and ref != "HEAD" and not re.fullmatch(
            r"refs/tags/[A-Za-z0-9_][A-Za-z0-9_.+-]*", ref):
        raise ValueError("Use a full commit SHA, HEAD or an explicit tag ref.")
    commit = git(root, "rev-parse", "--verify", "--end-of-options", ref + "^{commit}").decode().strip()
    if not SHA.fullmatch(commit):
        raise ValueError("Missing commit.")
    return commit


def changes(root, base, head, first):
    if bool(base) == first:
        raise ValueError("Supply a baseline or explicitly select first release.")
    if git(root, "rev-parse", "--is-shallow-repository").strip() != b"false":
        raise ValueError("Fetch full history before preparing release notes.")
    end = revision(root, head)
    if first:
        span = end
    else:
        start = revision(root, base)
        git(root, "merge-base", "--is-ancestor", start, end)
        span = start + ".." + end
    fields = git(root, "log", "--topo-order", "--reverse", "--no-show-signature",
                 "-z", "--format=%H%x00%s", span, "--").split(b"\0")
    if fields.pop() or len(fields) % 2:
        raise ValueError("Invalid history record.")
    groups = {k: [] for k in ("Breaking changes", "Features", "Fixes", "Reverts", "Other")}
    for oid, subject in zip(fields[::2], fields[1::2]):
        if not SHA.fullmatch(oid.decode()):
            raise ValueError("Invalid revision.")
        title = " ".join(subject.decode("utf-8", errors="replace").split()) or "(untitled)"
        match = re.match(r"^([a-z]+)(?:\([^)]+\))?(!)?:\s+", title)
        group = "Reverts" if title.startswith('Revert "') else "Other"
        if match:
            group = "Breaking changes" if match[2] else {
                "feat": "Features", "fix": "Fixes", "revert": "Reverts"
            }.get(match[1], "Other")
        # Split automatic mentions even in renderers that decode entities first.
        safe = "".join("&#64;&#8203;" if c == "@" else c if c.isalnum() or c in " :-(),!"
                       else f"&#{ord(c)};" for c in title if c.isprintable())
        groups[group].append(f"- {safe} ({oid.decode()[:12]})")
    sections = ["## " + k + "\n\n" + "\n".join(items) for k, items in groups.items() if items]
    return "\n\n".join(sections) + "\n" if sections else ""


def changelog():
    notes = changes(Path(os.environ["GITHUB_WORKSPACE"]), os.environ["BASE_REVISION"],
                    os.environ["HEAD_REVISION"], flag(os.environ["FIRST_RELEASE"]))
    with tempfile.NamedTemporaryFile(mode="w", dir=os.environ["RUNNER_TEMP"], encoding="utf-8",
                                     prefix="changes-", suffix=".md", delete=False) as dest:
        dest.write(notes)
    with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as output:
        print(f"path={dest.name}", file=output)
        print(f"empty={str(not notes).lower()}", file=output)
    print("Local changelog prepared.")


if __name__ == "__main__":
    try:
        {"version": validate, "changelog": changelog}[sys.argv[1]]()
    except (OSError, KeyError, ValueError, subprocess.SubprocessError):
        sys.exit("Check the release tag, declared version, revision range and checkout history.")
