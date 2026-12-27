#!/usr/bin/env bash
set -euo pipefail
fixture=$(mktemp -d)
trap 'rm -rf "$fixture"' EXIT
export GITHUB_WORKSPACE="$fixture" DOCS_DIRECTORY=docs
mkdir "$fixture/docs"
cp tests/fixtures/diagrams/sample.md "$fixture/docs/"
check() {
  bash actions/check-mermaid/run.sh >"$fixture/output" 2>&1
}
check
grep -q 'Parsed 2 Mermaid blocks. Invalid blocks: 0.' "$fixture/output"
cat > "$fixture/docs/bad.md" <<'EOF'
# Invalid

~~~mermaid
flowchart TD
  sensitive[[
~~~
EOF
if check; then
  echo 'Expected an invalid diagram to fail' >&2
  exit 1
fi
grep -q 'docs/bad.md:3 Invalid Mermaid block' "$fixture/output"
if grep -q sensitive "$fixture/output"; then
  echo 'Diagram source appeared in diagnostics' >&2
  exit 1
fi
echo 'Mermaid parsing and redaction passed.'
