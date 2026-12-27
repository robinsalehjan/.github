"""Prepare two scoped Git snapshots. Only the generator receives the model key."""

import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "check-wiki-changes"))
from guard import changes, directory, git, validate_content, validate_name

KEYS = {"openai": "OPENAI_API_KEY", "anthropic": "ANTHROPIC_API_KEY"}
CHECKPOINT = "openwiki/.last-update.json"


def snapshot(repo, revision, scope):
    files = {}
    records = git(repo, "ls-tree", "-rz", revision, "--", scope)
    for record in records.split(b"\0"):
        if not record:
            continue
        header, raw = record.split(b"\t", 1)
        mode, kind, oid = header.split()
        name = raw.decode()
        if kind != b"blob" or mode not in (b"100644", b"100755") or not name.startswith(scope + "/"):
            raise ValueError("Only ordinary source files are supported.")
        if scope == "openwiki":
            if name != "openwiki/INSTRUCTIONS.md":
                validate_name(name, scope, True)
        elif any(part.startswith(".") or part.lower().endswith((".key", ".p12", ".pem"))
                 or part.lower() in ("credentials.json", "secrets.json") for part in name.split("/")):
            raise ValueError("Choose a source directory without hidden or credential files.")
        files[name] = oid.decode()
    return files


def materialize(repo, target, files):
    # Read raw committed blobs, never checkout filters, export substitutions or submodules.
    for name, oid in files.items():
        path = target / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(git(repo, "cat-file", "blob", oid))


def commit(root):
    git(root, "add", "-f", ".")
    git(root, "-c", "user.name=Example", "-c", "user.email=bot@example.invalid",
        "commit", "-qm", "Scoped snapshot", "--allow-empty")
    return git(root, "rev-parse", "HEAD").decode().strip()


def generate(work, home, provider, model, key):
    env = {
        "HOME": str(home), "PATH": os.environ["PATH"], "CI": "true",
        "OPENWIKI_PROVIDER": provider, "OPENWIKI_MODEL_ID": model, KEYS[provider]: key,
        "OPENWIKI_TELEMETRY_DISABLED": "1", "LANGSMITH_TRACING": "false",
        "LANGCHAIN_TRACING_V2": "false", "OPENWIKI_PRESERVE_LAYOUT": "true",
    }
    subprocess.run(["openwiki", "code", "--update", "--print"], cwd=work, env=env,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL,
                   check=True, timeout=2400)


def boilerplate():
    binary = shutil.which("openwiki")
    if not binary:
        raise ValueError("Missing OpenWiki installation.")
    return (Path(binary).parent.parent / "boilerplate/AGENTS.md").read_bytes()


def prepare(repo, base, source, provider, model, key):
    if (not key or provider not in KEYS or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,119}", model)
            or directory(source).split("/")[0].lower() == "openwiki"):
        raise ValueError("Missing or invalid generator settings.")
    if git(repo, "rev-parse", "HEAD").decode().strip() != base or changes(repo, "openwiki", True):
        raise ValueError("Expected a clean checkout at the event commit.")
    wiki = snapshot(repo, base, "openwiki")
    if CHECKPOINT not in wiki or "openwiki/index.md" not in wiki:
        raise ValueError("Initialize the wiki first.")
    marker = json.loads((repo / CHECKPOINT).read_bytes())
    previous = marker.get("gitHead", "")
    if (marker.get("status") != "complete" or not re.fullmatch("[a-f0-9]{40}", previous)
            or marker.get("command") not in ("init", "update")
            or not all(isinstance(marker.get(k), str) for k in ("model", "updatedAt"))):
        raise ValueError("Expected a completed checkpoint.")
    git(repo, "merge-base", "--is-ancestor", previous, base)
    old, new = (snapshot(repo, rev, source) for rev in (previous, base))
    if not new:
        raise ValueError("Missing source scope.")
    if old == new:
        return {}

    with tempfile.TemporaryDirectory() as temp:
        work = Path(temp).resolve() / "project"
        work.mkdir()
        git(work, "init", "-q")
        # OpenWiki refreshes this file on every update. Start both snapshots
        # with the CLI's own boilerplate, never the caller's root instructions.
        (work / "AGENTS.md").write_bytes(boilerplate())
        materialize(repo, work, old)
        before = commit(work)
        if old:
            shutil.rmtree(work / source)
        materialize(repo, work, {**new, **wiki})
        # Only the two approved snapshots are visible in the temporary Git history.
        for name in wiki:
            if name.endswith(".json"):
                path = work / name
                path.write_bytes(path.read_bytes().replace(previous.encode(), before.encode()))
        current = commit(work)
        home = work.parent / "home"
        home.mkdir()
        generate(work, home, provider, model, key)
        if git(work, "rev-parse", "HEAD").decode().strip() != current:
            raise ValueError("Unexpected commit.")
        delta = changes(work, "openwiki", True)
        if not delta:
            return {}
        if (not delta.get(CHECKPOINT) or json.loads(delta[CHECKPOINT]).get("gitHead") != current
                or not (work / "openwiki/index.md").is_file()):
            raise ValueError("Missing completed checkpoint.")
        for name, data in delta.items():
            if data is None:
                continue
            if key.encode() in data:
                raise ValueError("Sensitive output.")
            if name.endswith(".json"):
                data = data.replace(current.encode(), base.encode()).replace(before.encode(), previous.encode())
                validate_content(name, data)
                delta[name] = data
        return delta


def main():
    key = os.environ.pop("PROVIDER_KEY", "")
    root = Path(os.environ["GITHUB_WORKSPACE"]).resolve()
    base = os.environ["GITHUB_SHA"]
    delta = prepare(root, base, os.environ["SOURCE_DIRECTORY"], os.environ["PROVIDER"], os.environ["MODEL"], key)
    if delta:
        for name, data in delta.items():
            path = root / name
            if data is None:
                path.unlink()
            else:
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(data)
        if changes(root, "openwiki", True) != delta:
            raise ValueError("Output mismatch.")
        payload = {"base": base, "files": {n: None if d is None else d.decode() for n, d in delta.items()}}
        path = Path(os.environ["RUNNER_TEMP"]) / "wiki-update.json"
        with path.open("x", encoding="utf-8") as output:
            json.dump(payload, output, ensure_ascii=False)
    with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as out:
        print("changed=" + ("true" if delta else "false"), file=out)
    print(f"Prepared {len(delta)} changes.")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, AttributeError, RuntimeError, TypeError, subprocess.SubprocessError):
        sys.exit("No update published. Check source scope, full history, completed wiki checkpoint and provider settings.")
