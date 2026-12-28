"""Prepare two scoped Git snapshots. Only the generator receives the model key."""

import hashlib
from html import escape
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "check-wiki-changes"))
from guard import CHECKPOINT, changes, checkpoint, directory, evidence, git, meaningful, validate_content, validate_name

KEYS = {"openai": "OPENAI_API_KEY", "anthropic": "ANTHROPIC_API_KEY"}
IGNORE = ".openwikiignore"


def installation():
    binary = shutil.which("openwiki")
    if not binary:
        raise ValueError("Missing OpenWiki installation.")
    return Path(binary).parent.parent


def inspect_tree(operation, root, **data):
    # Read the reviewed modules directly from setup, never from the checkout.
    script = Path(__file__).resolve().with_name("inspect.mjs")
    result = subprocess.run(
        ["node", str(script), str(installation() / "tool/dist"), operation],
        env={"PATH": os.environ["PATH"], "OPENWIKI_TELEMETRY_DISABLED": "1", "LANGSMITH_TRACING": "false"},
        cwd=root, input=json.dumps(data).encode(), stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
        timeout=180, check=True,
    )
    return json.loads(result.stdout)


def selection(value):
    paths = sorted({directory(line.strip()) for line in value.splitlines() if line.strip()})
    if not paths or len(paths) > 100:
        raise ValueError("Expected one to 100 source paths.")
    for name in paths:
        if name.split("/")[0].lower() in ("openwiki", "agents.md", "claude.md"):
            raise ValueError("Reserved source path.")
    return paths


def entries(repo, revision, paths):
    records = git(repo, "--literal-pathspecs", "ls-tree", "-rz", revision, "--", *paths)
    files = {}
    for record in records.split(b"\0"):
        if not record:
            continue
        header, raw = record.split(b"\t", 1)
        mode, kind, oid = header.split()
        name = raw.decode()
        if (not any(name == p or name.startswith(p + "/") for p in paths)
                or any(p in ("", ".", "..") for p in name.split("/"))
                or "\\" in name or not name.isprintable()):
            raise ValueError("Unsafe input path.")
        files[name] = (mode, kind, oid.decode())
    return files


def snapshot(files, names, wiki=False):
    approved = {}
    for name in names:
        mode, kind, oid = files[name]
        if kind != b"blob" or mode not in (b"100644", b"100755"):
            raise ValueError("Only ordinary files are supported.")
        if wiki:
            if name != "openwiki/INSTRUCTIONS.md":
                validate_name(name, "openwiki", True)
        elif any(part.startswith(".") or part.lower().endswith((".key", ".p12", ".pem", ".pfx"))
                 or part.lower() in ("credentials.json", "secrets.json") for part in name.split("/")):
            raise ValueError("Exclude hidden and credential files.")
        approved[name] = oid
    return approved


def policy(repo, revision):
    files = entries(repo, revision, [IGNORE, ".openwiki.json"])
    content = {}
    for name, (mode, kind, oid) in files.items():
        if mode != b"100644" or kind != b"blob" or name not in (IGNORE, ".openwiki.json"):
            raise ValueError("Invalid policy file.")
        data = git(repo, "cat-file", "blob", oid)
        if len(data) > 65536 or b"\0" in data:
            raise ValueError("Invalid policy data.")
        content[name] = data.decode()
    if ".openwiki.json" in content and json.loads(content[".openwiki.json"]) != {"wikiDirectory": "openwiki"}:
        raise ValueError("Unsupported wiki layout.")
    return content.get(IGNORE, "")


def sources(repo, previous, base, paths, wiki):
    old, new = (entries(repo, rev, paths) for rev in (previous, base))
    prior, rules = (policy(repo, rev) for rev in (previous, base))
    allowed = inspect_tree("filter", repo, previous=prior, current=rules, wiki=list(wiki),
                           old=list(old), new=list(new))
    filtered = (len(old) + len(new)) - len(allowed["old"]) - len(allowed["new"])
    before = snapshot(old, allowed["old"])
    after = snapshot(new, allowed["new"])
    if any(not any(name == p or name.startswith(p + "/") for name in after) for p in paths):
        raise ValueError("Empty source selection.")
    print(f"Approved files: {len(before)} previous, {len(after)} current. Excluded entries: {filtered}.")
    return before, after, rules


def materialize(repo, target, files):
    # Read only approved committed blobs, bypassing checkout filters.
    for name, oid in files.items():
        path = target / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(git(repo, "cat-file", "blob", oid))


def commit(root):
    git(root, "add", "-f", ".")
    git(root, "-c", "user.name=Example", "-c", "user.email=bot@example.invalid",
        "commit", "-qm", "Scoped snapshot", "--allow-empty")
    return git(root, "rev-parse", "HEAD").decode().strip()


def generate(work, home, provider, model, key, limit):
    env = {
        "HOME": str(home), "PATH": os.environ["PATH"], "CI": "true",
        "OPENWIKI_PROVIDER": provider, "OPENWIKI_MODEL_ID": model, KEYS[provider]: key,
        "OPENWIKI_TELEMETRY_DISABLED": "1", "LANGSMITH_TRACING": "false",
        "LANGCHAIN_TRACING_V2": "false", "OPENWIKI_PRESERVE_LAYOUT": "true",
        "OPENWIKI_PAGE_CONCURRENCY": "1", "OPENWIKI_MAX_PAGE_MODEL_CALLS": limit,
    }
    subprocess.run(["openwiki", "code", "--update", "--print"], cwd=work, env=env,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL,
                   check=True, timeout=2400)


def report(work, names, final=False):
    state = inspect_tree("inspect", work, files=sorted(names))
    print("Claims: {stale} stale, {unresolved} unresolved. Inconsistent pages: {inconsistent}. "
          "Broken links: {broken}.".format(**state))
    for page, line in state["failures"][:20]:
        print(f"{page}:{line} Broken internal link.")
    if final and any(state[k] for k in ("stale", "unresolved", "inconsistent", "broken")):
        raise ValueError("Unverified wiki.")
    return state


def prepare(repo, base, source, provider, model, key, inventory=False, limit="100"):
    paths = selection(source)
    if (not re.fullmatch(r"[1-9][0-9]?|100", limit)
            or (not inventory and (not key or provider not in KEYS
                                   or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,119}", model)))):
        raise ValueError("Missing or invalid generator settings.")
    if git(repo, "rev-parse", "HEAD").decode().strip() != base or changes(repo, "openwiki", True):
        raise ValueError("Expected a clean checkout at the event commit.")
    raw = entries(repo, base, ["openwiki"])
    wiki = snapshot(raw, raw, wiki=True)
    if CHECKPOINT not in wiki or "openwiki/index.md" not in wiki:
        raise ValueError("Initialize the wiki first.")
    marker = checkpoint(git(repo, "cat-file", "blob", wiki[CHECKPOINT]))
    previous = marker["gitHead"]
    git(repo, "merge-base", "--is-ancestor", previous, base)
    old, new, rules = sources(repo, previous, base, paths, wiki)
    scope = hashlib.sha256(json.dumps([paths, rules]).encode()).hexdigest()
    changed_scope = marker.get("automationScope", scope) != scope
    if changed_scope:
        print("Source policy changed. Establish a new reviewed local baseline.")

    with tempfile.TemporaryDirectory() as temp:
        work = Path(temp).resolve() / "project"
        work.mkdir()
        git(work, "init", "-q")
        # Keep the current policy active even when reading historical inputs.
        if rules:
            (work / IGNORE).write_text(rules, encoding="utf-8")
        (work / "AGENTS.md").write_bytes((installation() / "boilerplate/AGENTS.md").read_bytes())
        materialize(repo, work, old)
        before = commit(work)
        for name in {n.split("/")[0] for n in old}:
            path = work / name
            if path.is_dir():
                shutil.rmtree(path)
            else:
                path.unlink()
        materialize(repo, work, {**new, **wiki})
        cited = set()
        for name in wiki:
            if name.endswith(".json"):
                path = work / name
                data = path.read_bytes()
                if name.startswith("openwiki/.claims/"):
                    cited.update(evidence(data))
                path.write_bytes(data.replace(previous.encode(), before.encode()))
        current = commit(work)
        names = set(new) | set(wiki)
        missing = cited - names
        print(f"Cited paths: {len(cited)}. Missing: {len(missing)}.")
        state = report(work, names)
        if inventory:
            return {}
        # A deletion in the approved diff can be reconciled. Other missing
        # evidence needs human review before a provider sees this projection.
        if changed_scope or missing - set(old):
            raise ValueError("Review scope and missing evidence.")
        if old == new and not any(state[k] for k in ("stale", "unresolved", "inconsistent", "broken")):
            return {}
        home = work.parent / "home"
        home.mkdir()
        generate(work, home, provider, model, key, limit)
        if git(work, "rev-parse", "HEAD").decode().strip() != current:
            raise ValueError("Unexpected commit.")
        delta = changes(work, "openwiki", True)
        if not delta:
            return {}
        if not delta.get(CHECKPOINT) or not (work / "openwiki/index.md").is_file():
            raise ValueError("Missing completed checkpoint.")
        marker = checkpoint(delta[CHECKPOINT], current)
        for name, data in delta.items():
            if data is None:
                names.discard(name)
                continue
            names.add(name)
            if key.encode() in data:
                raise ValueError("Sensitive output.")
        report(work, names, final=True)
        if not meaningful(work, delta):
            print("Only bookkeeping changed. Keeping the reviewed checkpoint.")
            return {}
        marker["automationScope"] = scope
        delta[CHECKPOINT] = (json.dumps(marker, indent=2) + "\n").encode()
        for name, data in delta.items():
            if data is not None and name.endswith(".json"):
                data = data.replace(current.encode(), base.encode()).replace(before.encode(), previous.encode())
                validate_content(name, data)
                delta[name] = data
        return delta


def export_graph(root, destination):
    # The upstream HTML viewer loads third-party assets. Render text only,
    # with local fragment links, so reading a private graph needs no network.
    graph = inspect_tree("graph", root)
    nodes = graph["nodes"]
    ids = {node["id"]: f"page-{i}" for i, node in enumerate(nodes)}

    def links(names):
        return " · ".join(f'<a href="#{ids[name]}">{escape(name)}</a>' for name in names) or "None"

    html = [
        '<!doctype html><html lang="en"><meta charset="utf-8">',
        """<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'">""",
        '<title>Wiki review</title><style>body{max-width:72ch;margin:auto;padding:2rem;font:17px/1.5 system-ui}'
        'pre{white-space:pre-wrap;overflow-wrap:anywhere}article{border-top:1px solid;padding:1rem 0}</style>',
        f'<h1 id="index">Wiki review</h1><nav>{links(ids)}</nav>',
    ]
    for node in nodes:
        html.extend([f'<article id="{ids[node["id"]]}"><h2>{escape(node["title"])}</h2>',
                     f'<p>Links · {links(node["links"])}</p><p>Backlinks · {links(node["backlinks"])}</p>',
                     f'<pre>{escape(node["body"])}</pre><a href="#index">All pages</a></article>'])
    destination.mkdir(mode=0o700)
    (destination / "index.html").write_text("\\n".join(html) + "</html>", encoding="utf-8")
    (destination / "graph.json").write_text(json.dumps(graph), encoding="utf-8")


def main():
    key = os.environ.pop("PROVIDER_KEY", "")
    root = Path(os.environ["GITHUB_WORKSPACE"]).resolve()
    base = os.environ["GITHUB_SHA"]
    inventory = os.environ.get("INVENTORY_ONLY", "false")
    inputs = [os.environ.get(k, "") for k in ("SOURCE_DIRECTORY", "SOURCE_PATHS")]
    if (inventory not in ("true", "false") or sum(bool(i) for i in inputs) != 1
            or len(inputs[0].splitlines()) > 1):
        raise ValueError("Choose a single source input.")
    delta = prepare(root, base, "".join(inputs), os.getenv("PROVIDER", ""), os.getenv("MODEL", ""), key,
                    inventory == "true", os.getenv("MAX_PAGE_MODEL_CALLS", "100"))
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
        if os.getenv("REVIEW_GRAPH") == "true":
            export_graph(root, Path(os.environ["RUNNER_TEMP"]) / "wiki-reader")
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
    except (OSError, KeyError, ValueError, AttributeError, RuntimeError, TypeError, subprocess.SubprocessError):
        sys.exit("No update published. Check source exclusions, evidence, history, checkpoint and provider settings.")
