"""Build a documentation-only commit without checking out generated files."""

import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "check-wiki-changes"))
from guard import METADATA, git, validate_content, validate_name, validate_path

BRANCH = "automation/openwiki"
REF = "refs/heads/" + BRANCH
TITLE = "docs: refresh OpenWiki pages"
CHECKPOINT = "openwiki/.last-update.json"


def command(root, *args, data=None, env=None):
    return subprocess.check_output(args, input=data, cwd=root, env=env, stderr=subprocess.DEVNULL, timeout=90)


def unique(pairs):
    result = {}
    for name, value in pairs:
        if name in result:
            raise ValueError("Duplicate JSON key.")
        result[name] = value
    return result


def read_bundle(path, base):
    if path.is_symlink() or not path.is_file() or path.stat().st_size > 20_000_000:
        raise ValueError("Missing or oversized artifact.")
    payload = json.loads(path.read_bytes(), object_pairs_hook=unique)
    if set(payload) != {"base", "files"} or payload["base"] != base or not isinstance(payload["files"], dict):
        raise ValueError("Wrong base or invalid artifact.")
    files = payload["files"]
    for name, text in files.items():
        validate_name(name, "openwiki", True)
        if text is None:
            if name.removeprefix("openwiki/") in METADATA or name == "openwiki/index.md":
                raise ValueError("Cannot delete required files.")
        elif isinstance(text, str):
            validate_content(name, text.encode())
        else:
            raise ValueError("Invalid file data.")
    if files and (not files.get(CHECKPOINT) or json.loads(files[CHECKPOINT]).get("gitHead") != base):
        raise ValueError("Expected current checkpoint.")
    return files


def build_tree(root, base, files):
    # An isolated index avoids filters, hooks and writes to the checked-out files.
    with tempfile.TemporaryDirectory() as tmp:
        env = dict(os.environ, GIT_INDEX_FILE=str(Path(tmp) / "index"))
        command(root, "git", "read-tree", base, env=env)
        entries = []
        for name, text in files.items():
            path = validate_path(root, name)
            existing = git(root, "ls-tree", base, "--", name)
            if existing and not existing.startswith(b"100644 blob "):
                raise ValueError("Unsafe existing mode.")
            if text is None:
                if not existing:
                    raise ValueError("Missing deletion target.")
                mode, oid = "0", "0" * 40
            else:
                if path.exists() and not path.is_file():
                    raise ValueError("Invalid destination.")
                mode = "100644"
                oid = command(root, "git", "hash-object", "-w", "--stdin", data=text.encode()).decode().strip()
            entries.append(f"{mode} {oid}\t{name}\0".encode())
        command(root, "git", "update-index", "-z", "--index-info", data=b"".join(entries), env=env)
        tree = command(root, "git", "write-tree", env=env).decode().strip()
        # Also catch implicit removals caused by directory/file collisions.
        actual = git(root, "diff", "--name-only", "--no-renames", "-z", base, tree)
        if any(name and name.decode() not in files for name in actual.split(b"\0")):
            raise ValueError("Unexpected tree changes.")
        return tree


def remote_git(root, *args):
    return command(root, "git", "-c", "credential.helper=", "-c",
                   "credential.helper=!gh auth git-credential", "-c", "core.hooksPath=/dev/null", *args)


def tip(root, remote, ref):
    result = remote_git(root, "ls-remote", "--refs", remote, ref).split()
    return result[0].decode() if result else ""


def draft_exists(root, repository, default):
    data = command(root, "gh", "pr", "list", "-R", repository, "--head", BRANCH,
                   "--state", "open", "--json", "isDraft,isCrossRepository,baseRefName")
    prs = [pr for pr in json.loads(data) if not pr["isCrossRepository"]]
    if len(prs) > 1 or (prs and (not prs[0]["isDraft"] or prs[0]["baseRefName"] != default)):
        raise ValueError("Unexpected PR state.")
    return bool(prs)


def publish(root, remote, repository, default, base, artifact):
    if git(root, "rev-parse", "HEAD").decode().strip() != base:
        raise ValueError("Checkout moved.")
    files = read_bundle(artifact, base)
    if not files:
        return False
    tree = build_tree(root, base, files)
    if tree == git(root, "rev-parse", "HEAD^{tree}").decode().strip():
        return False
    old = tip(root, remote, REF)
    draft = draft_exists(root, repository, default)
    if bool(old) != draft:
        raise ValueError("Branch and draft do not match.")
    if old:
        remote_git(root, "fetch", "--no-tags", remote, REF)
        identity = git(root, "show", "-s", "--format=%s%n%ae", old).decode().splitlines()
        if identity != [TITLE, "41898282+github-actions[bot]@users.noreply.github.com"]:
            raise ValueError("Unexpected manual change.")
        git(root, "merge-base", "--is-ancestor", old + "^", base)
        previous = git(root, "diff", "--no-renames", "--name-only", "-z", old + "^", old)
        for name in previous.split(b"\0"):
            if name:
                validate_name(name.decode(), "openwiki", True)
        if tree == git(root, "rev-parse", old + "^{tree}").decode().strip():
            return False
    new = git(root, "-c", "user.name=github-actions[bot]", "-c",
              "user.email=41898282+github-actions[bot]@users.noreply.github.com",
              "commit-tree", tree, "-p", base, "-m", TITLE).decode().strip()
    if tip(root, remote, "refs/heads/" + default) != base:
        raise ValueError("Stale base.")
    remote_git(root, "push", f"--force-with-lease={REF}:{old}", remote, new + ":" + REF)
    if not draft:
        try:
            command(root, "gh", "pr", "create", "-R", repository, "--draft", "--head", BRANCH,
                    "--base", default, "--title", TITLE, "--body",
                    "Review the generated pages and source references before marking this draft ready.")
        except (OSError, subprocess.SubprocessError):
            # Never delete a concurrent change or a branch we did not create.
            remote_git(root, "push", f"--force-with-lease={REF}:{new}", remote, ":" + REF)
            raise
    return True


def main():
    root = Path(os.environ["GITHUB_WORKSPACE"]).resolve()
    repo = os.environ["GITHUB_REPOSITORY"]
    base = os.environ["GITHUB_SHA"]
    default = os.environ["DEFAULT_BRANCH"]
    if (not re.fullmatch(r"[\w.-]+/[\w.-]+", repo) or not re.fullmatch("[0-9a-f]{40}", base)
            or os.environ["GITHUB_REF"] != "refs/heads/" + default or default == BRANCH):
        raise ValueError("Unexpected publishing context.")
    path = Path(os.environ["RUNNER_TEMP"]) / "incoming/wiki-update.json"
    updated = publish(root, f"https://github.com/{repo}.git", repo, default, base, path)
    print("Documentation draft updated." if updated else "No documentation changes.")


if __name__ == "__main__":
    try:
        main()
    except (OSError, KeyError, TypeError, ValueError, RuntimeError, subprocess.SubprocessError):
        sys.exit("Publication refused. Check the base, approved paths, draft branch and Actions permissions.")
