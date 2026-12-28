#!/usr/bin/env bash
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
tools=$(mktemp -d)
trap 'rm -rf "$tools"' EXIT
cp "$here"/{package.json,package-lock.json,check.mjs} "$tools/"
cd "$tools"
npm ci --ignore-scripts --no-audit --no-fund --loglevel=error
# Only the file and line reports use descriptor 3. Discard parser diagnostics.
if ! node check.mjs 3>&1 >/dev/null 2>&1; then
  echo "Mermaid check failed. Verify the directory and diagram syntax." >&2
  exit 1
fi
