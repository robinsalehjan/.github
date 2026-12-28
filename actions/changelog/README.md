# Prepare a local changelog

Use Git, Python 3.10+ and a full checkout on GitHub-hosted Ubuntu 24.04.
Checkout needs `contents: read`. This action uses no network or credentials.
It never posts, uploads or commits the result.

Set `base` (exclusive) and `head` (inclusive, default `HEAD`) to full
40-character commit IDs, `HEAD` or simple full tag refs such as
`refs/tags/v1.2.3`. History must be complete and the baseline an ancestor
of the end. For the initial release omit `base` and set `first-release`
to `"true"`. Its default is `"false"`.

Subjects are grouped by Conventional Commit prefix. A bang before the
colon takes precedence. Features, fixes and reverts follow. Git's standard
revert subjects are also grouped as reverts. Other messages fall under
Other. Entries follow reverse topological order per group. Separate commits
with matching subjects retain their distinct abbreviated IDs. Reverts stay
visible alongside the original changes. Markup and mentions are escaped.

The `path` output points to a temporary Markdown file in the current job.
The `empty` output is true for an empty range. Review for sensitive details
before copying the file into any public release. See the
[example](../../examples/release-review.yml).
