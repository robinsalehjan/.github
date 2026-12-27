#!/usr/bin/env bash
set -euo pipefail

# A caller may have configured npm to ignore missing scripts.
export npm_config_if_present=true
directory=$(mktemp -d)
trap 'rm -rf "$directory"' EXIT
cd "$directory"
printf '%s\n' '{"name":"example","private":true,"scripts":{"build":"exit 7"}}' > package.json
if npm --if-present=false run lint > missing.log 2>&1; then
  echo 'Expected a missing lint script to fail' >&2
  exit 1
fi
grep -qi 'missing script' missing.log
status=0
npm --if-present=false run build || status=$?
if [[ $status != 7 ]]; then
  echo 'Expected a failing build to propagate its exit code' >&2
  exit 1
fi
echo 'Missing and failing scripts were rejected.'
