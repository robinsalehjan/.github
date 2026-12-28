# Validate wiki changes

Use a fresh checkout on GitHub-hosted Ubuntu 24.04 with Git, Bash and
Python 3.10+. Grant only `contents: read` for checkout and disable persisted
credentials. The check runs locally with no secrets or writes to the checkout.

Set `wiki-directory` to one dedicated, checkout-relative directory. Every
Markdown file inside that boundary is considered generated except protected
names. Keep other hand-written content elsewhere. Paths use ASCII letters,
digits, dots, underscores and hyphens. Do not use globs or dot components.
`allow-metadata` defaults to `"false"`. Set it to `"true"` only for OpenWiki
checkpoint and page manifest JSON plus JSON sidecars in `.claims/`.

The step checks both the index and working tree against HEAD, including
ignored files, deletions, file modes and both sides of a rename. It refuses
links, executables, unfinished state, protected instructions and unexpected
file types. Files must be UTF-8, at most 2 MB each. Filename and credential
filters are a precaution. Human review is still required to catch sensitive
prose. Run in a clean job without build outputs, caches or package installs
in the checkout. An invalid setting or unsafe change fails the step.

The string output `changed` is `true` when there is a publishable difference
and `false` when the worktree matches HEAD.

Checkpoints require a completed status, a full Git revision, command, model
and timestamp with timezone. Markdown with OpenWiki's broken-link or
converted-diagram warnings fails validation. The refresh action additionally
checks claim freshness, page versions and internal link targets in the proposed
wiki before bundling changes.
