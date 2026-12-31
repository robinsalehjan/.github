# Check Mermaid

Pass a required checkout-relative `directory` containing Markdown files.
Use GitHub-hosted Ubuntu 24.04 x64 with Node 24, Bash and npm. This step
needs a checkout with `contents: read` and no secrets. It has no outputs
and makes no changes to documents.

The step installs the local lockfile in a temporary directory with npm
lifecycle scripts disabled. Setup uses the npm registry. During parsing,
the checker disables fetch and socket connections, uses an empty jsdom
document without resource loading or scripts, and calls Mermaid's parser.
It never renders a diagram. Only the encoded source path, opening line
and counts are reported. An invalid block, symlink or unreadable directory
fails the check.

The [locked Mermaid version](package-lock.json) determines which diagrams
pass. The OpenWiki workflow pins this action separately. When upgrading,
test representative diagrams with the new parser and update the workflow
reference to a reviewed commit containing the tested lockfile.
Inline HTML and renderer-specific features may differ on other versions. Markdown-it
extracts CommonMark backtick and tilde fences labeled `mermaid` from
`.md` and `.markdown` files, including untracked files. Dependency and
Git directories are skipped. Regenerate the npm lockfile with scripts
disabled when updating pins and rerun `bash tests/mermaid.sh`.
