"""Check Git-tracked Markdown. Never include a link destination in diagnostics."""

from fnmatch import fnmatchcase
import http.client
import ipaddress
import os
from pathlib import Path
import re
import socket
import ssl
import subprocess
import sys
import unicodedata
from urllib.parse import quote, unquote, urljoin, urlsplit

from markdown_it import MarkdownIt


def allowed_hosts(enabled, names):
    hosts = {line.strip().lower() for line in names.splitlines() if line.strip()}
    label = r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
    if enabled not in ("true", "false"):
        raise ValueError("check-external must be true or false.")
    if enabled == "false":
        return set()
    if not hosts or any(len(h) > 253 or not re.fullmatch(rf"(?:{label}\.)+[a-z]{{2,63}}", h)
                        for h in hosts):
        raise ValueError("Provide exact public DNS names in allowed-hosts, one per line.")
    return hosts


def head(host, path):
    # Resolve once per hop. Connect to the validated address with the original
    # hostname for certificate verification and SNI. Do not use ambient proxies.
    answers = socket.getaddrinfo(host, 443, socket.AF_INET, socket.SOCK_STREAM)
    addresses = [ipaddress.IPv4Address(a[4][0]) for a in answers]
    if not addresses or any(not a.is_global or a.is_multicast or a.is_reserved for a in addresses):
        raise ValueError("Non-public address")
    tls = ssl.create_default_context()
    with socket.create_connection((str(addresses[0]), 443), timeout=5) as raw:
        with tls.wrap_socket(raw, server_hostname=host) as stream:
            connection = http.client.HTTPSConnection(host, timeout=5, context=tls)
            connection.sock = stream
            connection.request("HEAD", path)
            with connection.getresponse() as response:
                return response.status, response.getheader("Location")


def external_ok(url, hosts):
    for _ in range(4):
        parts = urlsplit(url)
        # Compare the whole authority to reject userinfo, IP literals and ports.
        if (parts.scheme != "https" or parts.netloc.lower() not in hosts or parts.query
                or "\\" in url or any(ord(c) < 32 for c in url)):
            return False
        status, location = head(parts.hostname, parts.path or "/")
        if status not in (301, 302, 303, 307, 308):
            return 200 <= status < 300
        if not location:
            return False
        url = urljoin(url, location)
    return False


def heading_id(tokens, taken):
    text = "".join(t.content for t in tokens if t.type in ("text", "code_inline"))
    base = "".join(c for c in text.lower() if c in " -_" or
                   unicodedata.category(c)[0] in "LMN").replace(" ", "-")
    slug = base
    suffix = 0
    while slug in taken:
        suffix += 1
        slug = f"{base}-{suffix}"
    return slug


def parse(text):
    anchors, links, errors = set(), [], []
    tokens = MarkdownIt("commonmark").enable("table").parse(text)
    level = 0
    for i, token in enumerate(tokens):
        if token.type == "heading_open":
            current = int(token.tag[1:])
            line = token.map[0] + 1
            if level and current > level + 1:
                errors.append((line, "Heading skips a level."))
            level = current
            title = tokens[i + 1]
            if not title.content.strip():
                errors.append((line, "Empty heading."))
            anchors.add(heading_id(title.children, anchors))
        elif token.type == "fence":
            start, end = token.map
            if end - start < len(token.content.splitlines()) + 2:
                errors.append((start + 1, "Unclosed code fence."))
        elif token.type == "inline":
            for child in token.children:
                if child.type in ("link_open", "image"):
                    attribute = "href" if child.type == "link_open" else "src"
                    links.append((token.map[0] + 1, child.attrGet(attribute)))
    return anchors, links, errors


def link_problem(url, source, root, documents, hosts, checked):
    parts = urlsplit(url)
    if parts.netloc or parts.scheme:
        if parts.scheme != "https" or parts.netloc.lower() not in hosts or parts.query:
            return None
        target = parts._replace(fragment="").geturl()
        if target not in checked:
            if len(checked) >= 50:
                return "External link budget exceeded."
            # Count failed connections too. A repeated link must not retry them.
            checked[target] = False
            checked[target] = external_ok(target, hosts)
        if not checked[target]:
            return "External check failed or redirect was refused."
        return None

    local = unquote(parts.path, errors="strict")
    path = source
    if local:
        path = root / local.lstrip("/") if local.startswith("/") else source.parent / local
    path = path.resolve()
    if not path.is_relative_to(root) or not path.exists():
        return "Missing or unsafe local target."
    if parts.fragment:
        if path.is_dir():
            path = path / "README.md"
        if path in documents and unquote(parts.fragment, errors="strict") not in documents[path][0]:
            return "Missing heading anchor."
    return None


def check(root, files, ignore, hosts):
    documents = {}
    problems = []
    for name in files:
        if not name.lower().endswith((".md", ".markdown")) or any(fnmatchcase(name, g) for g in ignore):
            continue
        path = root / name
        if path.resolve() != path or not path.is_file():
            problems.append((name, 1, "Expected a Markdown file inside the checkout."))
            continue
        try:
            anchors, links, errors = parse(path.read_text(encoding="utf-8"))
        except (UnicodeError, OSError, RecursionError):
            problems.append((name, 1, "Cannot read Markdown as UTF-8."))
            continue
        documents[path] = (anchors, links)
        problems.extend((name, line, error) for line, error in errors)

    checked = {}
    for source, (_, links) in documents.items():
        for line, url in links:
            try:
                error = link_problem(url, source, root, documents, hosts, checked)
            except (OSError, ValueError, RuntimeError, http.client.HTTPException):
                error = "Link unavailable, invalid or outside policy."
            if error:
                problems.append((source.relative_to(root).as_posix(), line, error))
    return len(documents), problems


def main():
    try:
        hosts = allowed_hosts(os.environ["DOC_EXTERNAL"], os.environ["DOC_HOSTS"])
    except ValueError as exc:
        raise SystemExit(str(exc))
    ignore = [line.strip() for line in os.environ["DOC_IGNORE"].splitlines() if line.strip()]
    root = Path(os.environ["GITHUB_WORKSPACE"]).resolve()
    tracked = subprocess.check_output(["git", "ls-files", "-z"], cwd=root, stderr=subprocess.DEVNULL)
    files = [os.fsdecode(name) for name in tracked.split(b"\0") if name]
    count, errors = check(root, files, ignore, hosts)
    for name, line, message in errors[:50]:
        print(f"{quote(name, errors='replace')}:{line} {message}")
    print(f"Checked {count} Markdown files. Found {len(errors)} problems.")
    return int(bool(errors))


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, subprocess.CalledProcessError, RuntimeError, ValueError):
        raise SystemExit("Markdown check failed. Verify the checkout and file encoding.")
