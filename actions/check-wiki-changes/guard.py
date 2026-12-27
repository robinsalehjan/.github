"""Path and payload policy shared by generation and publication."""

import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys

PROTECTED = {"agents.md", "claude.md", "gemini.md", "instructions.md", "readme.md",
             "security.md", "contributing.md", "code_of_conduct.md", "license.md"}
METADATA = {".last-update.json", ".page-manifest.json"}
COMPONENT = re.compile(r"[A-Za-z0-9_][A-Za-z0-9._-]*")


def git(root, *args):
    return subprocess.check_output(
        ["git", "-c", "core.fileMode=true", *args], cwd=root, stderr=subprocess.DEVNULL,
    )


def directory(value):
    if not all(COMPONENT.fullmatch(part) and not part.endswith(".") for part in value.split("/")):
        raise ValueError("Expected a dedicated checkout-relative directory.")
    return value


def validate_name(name, scope, metadata):
    prefix = directory(scope) + "/"
    if not name.startswith(prefix):
        raise ValueError("Change outside the wiki.")
    rel = name[len(prefix):]
    if metadata and rel in METADATA:
        return
    claims = metadata and rel.startswith(".claims/")
    relative = rel.removeprefix(".claims/") if claims else rel
    directory(relative)
    if not relative.endswith(".json" if claims else ".md"):
        raise ValueError("Unexpected file type.")
    for part in relative.lower().split("/"):
        if (part in PROTECTED or part.startswith(("instructions.", "agents.", "claude."))
                or re.search(r"(^|[-_.])(credentials?|secrets?|traces?|tokens?|private[-_]key)([-_.]|$)", part)):
            raise ValueError("Protected file.")


def validate_content(name, data):
    if len(data) > 2_000_000 or b"\0" in data:
        raise ValueError("Invalid document size or content.")
    text = data.decode("utf-8")
    if re.search(r"-----BEGIN (?:[A-Z]+ )?PRIVATE KEY-----|github_pat_[\w]+|gh[pousr]_\w{20,}", text):
        raise ValueError("Potential credential in generated content.")
    if name.endswith(".json"):
        obj = json.loads(text)
        if not isinstance(obj, dict):
            raise ValueError("Invalid metadata.")
        if name.endswith("/.last-update.json") and obj.get("status") != "complete":
            raise ValueError("Incomplete update.")


def validate_path(root, name):
    """Reject symlinks in every existing component, including deletion parents."""
    path = root
    for part in name.split("/"):
        path = path / part
        if path.is_symlink():
            raise ValueError("Unexpected symbolic link.")
    return path


def changes(root, scope, metadata=False):
    directory(scope)
    if git(root, "rev-parse", "--show-toplevel").decode().rstrip("\n") != str(root):
        raise ValueError("Expected the checkout root.")
    validate_path(root, scope)
    if git(root, "ls-files", "--unmerged", "-z"):
        raise ValueError("Unmerged entries.")
    # Disable rename detection so both endpoints must independently pass.
    # Check the index separately to catch staged changes masked in the worktree.
    base = ["diff", "--raw", "-z", "--no-renames", "--no-ext-diff", "--ignore-submodules=none"]
    names = set()
    for args in (["--cached", "HEAD"], [], ["HEAD"]):
        fields = git(root, *base, *args).split(b"\0")
        for header, raw in zip(fields[::2], fields[1::2]):
            old, new, _, _, kind = header[1:].split()
            if kind not in (b"A", b"M", b"D") or {old, new} - {b"100644", b"000000"}:
                raise ValueError("Unsafe mode or change type.")
            name = raw.decode()
            validate_name(name, scope, metadata)
            if args == ["HEAD"]:
                names.add(name)
    # Include ignored files. Traces and local credentials must fail the check.
    names.update(s.decode() for s in git(root, "ls-files", "--others", "-z").split(b"\0") if s)
    result = {}
    for name in sorted(names):
        validate_name(name, scope, metadata)
        path = validate_path(root, name)
        if not path.exists():
            if path.name in METADATA:
                raise ValueError("Cannot delete checkpoints.")
            result[name] = None
            continue
        info = path.stat()
        if (not stat.S_ISREG(info.st_mode) or info.st_mode & 0o111 or info.st_nlink != 1
                or info.st_size > 2_000_000):
            raise ValueError("Expected a regular document.")
        data = path.read_bytes()
        validate_content(name, data)
        result[name] = data
    return result


def main():
    flag = os.environ["ALLOW_METADATA"]
    if flag not in ("true", "false"):
        raise ValueError("Invalid metadata switch.")
    files = changes(Path(os.environ["GITHUB_WORKSPACE"]).resolve(), os.environ["WIKI_DIRECTORY"], flag == "true")
    with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as out:
        print("changed=" + ("true" if files else "false"), file=out)
    print(f"Validated {len(files)} generated changes.")


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, RuntimeError, subprocess.SubprocessError):
        sys.exit("Unsafe wiki changes. Check the output directory, file modes, metadata and protected files.")
