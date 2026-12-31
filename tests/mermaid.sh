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

~~~mermaid
~~~

~~~mermaid
sequenceDiagram
  Alice->>Bob: sensitive
EOF
if check; then
  echo 'Expected an invalid diagram to fail' >&2
  exit 1
fi
for line in 3 8 11; do
  grep -Fq "docs/bad.md:$line Invalid Mermaid block." "$fixture/output"
done
grep -Fq 'Parsed 5 Mermaid blocks. Invalid blocks: 3.' "$fixture/output"
if grep -q sensitive "$fixture/output"; then
  echo 'Diagram source appeared in diagnostics' >&2
  exit 1
fi
echo 'Mermaid parsing and redaction passed.'
