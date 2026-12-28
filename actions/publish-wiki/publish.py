"""Build a documentation-only commit without checking out generated files."""

import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
from urllib.parse import quote

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "check-wiki-changes"))
from guard import (CHECKPOINT, METADATA, checkpoint, evidence, git, meaningful, unique,
                   validate_content, validate_name, validate_path)

BRANCH = "automation/openwiki"
REF = "refs/heads/" + BRANCH
TITLE = "docs: refresh OpenWiki pages"
START = "<!-- openwiki-review:start -->"
END = "<!-- openwiki-review:end -->"


def command(root, *args, data=None, env=None):
    return subprocess.check_output(args, input=data, cwd=root, env=env, stderr=subprocess.DEVNULL, timeout=90)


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
    if files:
        checkpoint(files.get(CHECKPOINT) or "{}", base)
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


def review_summary(root, base, files):
    pages, references = set(), set()
    diagrams = 0
    for name, text in files.items():
        if name.removeprefix("openwiki/") in METADATA:
            continue
        old = (git(root, "show", base + ":" + name).decode()
               if git(root, "ls-tree", base, "--", name) else "")
        if name.endswith(".md"):
            pages.add(name)
            pattern = r"(?im)^ {0,3}(?:`{3,}|~{3,})mermaid(?:\s|$)"
            diagrams += len(re.findall(pattern, text or "")) - len(re.findall(pattern, old))
        else:
            page = name.replace("/.claims/", "/").removesuffix(".json") + ".md"
            pages.add(page)
            for data in (old, text):
                if data:
                    references.update(evidence(data))
    previous = checkpoint(git(root, "show", base + ":" + CHECKPOINT))["gitHead"]
    touched = git(root, "diff", "--name-only", "--no-renames", "-z", previous, base)
    changed = references.intersection(os.fsdecode(p) for p in touched.split(b"\0") if p)

    def section(title, paths):
        # Never emit page prose, raw model strings, mentions or commands.
        lines = [f"### {title} ({len(paths)})"]
        lines.extend(f"- `{quote(name, safe='/')[:240]}`" for name in sorted(paths)[:20])
        if len(paths) > 20:
            lines.append("See the diff for additional paths.")
        return "\n".join(lines)

    return "\n\n".join([START, "Review the generated pages and verify cited sources before marking ready.",
                          section("Affected pages", pages), section("Changed sources cited by updated claims", changed),
                          f"Mermaid fence count change {diagrams:+d}. Check any removed diagrams.",
                          "Generation checks require current evidence and no broken internal links.", END])


def update_summary(root, repository, draft, summary):
    body = draft["body"] or ""
    if START in body or END in body:
        if body.count(START) != 1 or body.count(END) != 1 or body.index(END) < body.index(START):
            raise ValueError("Ambiguous draft summary.")
        updated = body[:body.index(START)] + summary + body[body.index(END) + len(END):]
    else:
        updated = (body + "\n\n" + summary).lstrip()
    if updated != body:
        command(root, "gh", "api", "--method", "PATCH", f"repos/{repository}/pulls/{int(draft['number'])}",
                "--input", "-", data=json.dumps({"body": updated}).encode())


def find_draft(root, repository, default):
    data = command(root, "gh", "pr", "list", "-R", repository, "--head", BRANCH,
                   "--state", "open", "--json", "isDraft,isCrossRepository,baseRefName,number,body,headRefOid")
    prs = [pr for pr in json.loads(data) if not pr["isCrossRepository"]]
    if len(prs) > 1 or (prs and (not prs[0]["isDraft"] or prs[0]["baseRefName"] != default)):
        raise ValueError("Unexpected PR state.")
    return prs[0] if prs else None


def publish(root, remote, repository, default, base, artifact):
    if git(root, "rev-parse", "HEAD").decode().strip() != base:
        raise ValueError("Checkout moved.")
    files = read_bundle(artifact, base)
    if not files or not meaningful(root, {n: None if d is None else d.encode() for n, d in files.items()}):
        return False
    tree = build_tree(root, base, files)
    if tree == git(root, "rev-parse", "HEAD^{tree}").decode().strip():
        return False
    old = tip(root, remote, REF)
    draft = find_draft(root, repository, default)
    summary = review_summary(root, base, files)
    if bool(old) != bool(draft) or (draft and draft["headRefOid"] != old):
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
            update_summary(root, repository, draft, summary)
            return False
    new = git(root, "-c", "user.name=github-actions[bot]", "-c",
              "user.email=41898282+github-actions[bot]@users.noreply.github.com",
              "commit-tree", tree, "-p", base, "-m", TITLE).decode().strip()
    if tip(root, remote, "refs/heads/" + default) != base:
        raise ValueError("Stale base.")
    remote_git(root, "push", f"--force-with-lease={REF}:{old}", remote, new + ":" + REF)
    if draft:
        # Re-read the body to retain notes added while the branch was updating.
        current = find_draft(root, repository, default)
        if not current or current["number"] != draft["number"] or current["headRefOid"] != new:
            raise ValueError("Draft moved during publication.")
        update_summary(root, repository, current, summary)
    else:
        try:
            command(root, "gh", "pr", "create", "-R", repository, "--draft", "--head", BRANCH,
                    "--base", default, "--title", TITLE, "--body",
                    summary)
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
    except (OSError, KeyError, AttributeError, TypeError, ValueError, RuntimeError, subprocess.SubprocessError):
        sys.exit("Publication refused. Check the base, approved paths, draft branch and Actions permissions.")
