# Check Markdown and links

The [example workflow](../../examples/check-markdown.yml) checks tracked
`.md` and `.markdown` files on pull requests. Replace the fictional reference
with a reviewed full commit SHA. Use GitHub-hosted Ubuntu 24.04, Bash, Git
and Python 3.10+ with venv and pip. Grant only `contents: read` for checkout
and disable persisted credentials. The action needs no secrets and has no
outputs. It leaves the checkout unchanged.

## What gets checked

- Empty headings, skipped heading levels and unclosed code fences fail lint.
- Inline links, references and images must resolve inside the checkout.
  Leading slashes start at the repository root. Code examples are ignored.
- Fragments in checked Markdown files must match a heading. A directory
  with a tracked `README.md` uses that file for heading links. CommonMark
  headings support formatting, Unicode letters, percent escapes and numbered
  duplicates such as `#overview-1`. Custom HTML anchors, raw HTML links and
  renderer-specific slug rules are outside this check.
- Errors identify the source file and starting line of the Markdown block.
  The action reports up to 50 problems, omits destinations and fails on errors.

## Inputs and privacy

| Input | Default | Behavior |
| --- | --- | --- |
| `ignore` | Empty | One case-sensitive checkout-relative glob per line. A star matches across directories. Ignored files still count as paths, but their contents and anchors are skipped. |
| `check-external` | `"false"` | Enable requests only to approved HTTPS hosts. |
| `allowed-hosts` | Empty | Exact public DNS names, one per line. Required for external checks. No wildcards, ports or credentials. |

Setup downloads two [hash-pinned wheels](requirements.txt) from PyPI in a
temporary virtual environment. The default check makes no requests to links
found in documents. To opt in on a trusted revision, pass both inputs.

```yaml
with:
  check-external: "true"
  allowed-hosts: |
    example.org
```

An approved host receives the request path. Only list public hosts and use
non-sensitive paths. Keep external checks off for untrusted contributions.
Direct links with queries, credentials, explicit ports, non-HTTPS schemes or
unlisted hosts are skipped. A redirect to a prohibited target fails.
The checker uses HEAD with certificate verification, validates all resolved
IPv4 addresses, connects to a validated address and repeats the checks on
each redirect. No proxy credentials or cookies are supplied.

Allow up to three redirects per link and 50 unique external targets per run.
Timeouts, rejected HEAD requests, non-public addresses and non-2xx final
responses fail validation. Confirm a failing link locally before changing it.
Use a job timeout for the whole scan.

## Adoption

This step is optional. Start without a required status check, review any
existing findings and exclude generated files with `ignore`. Remove the
step to roll back. Existing callers are unchanged.
