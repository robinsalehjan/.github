#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/fixtures"

# Require the intended diagnostic so tool failures cannot count as a passing test.
expect_error() {
  local pattern=$1 output
  shift
  if output=$("$@" 2>&1); then
    printf 'Expected a diagnostic from %s\n' "$*" >&2
    exit 1
  fi
  if ! grep -Eq "$pattern" <<< "$output"; then
    printf 'Unexpected diagnostic from %s\n%s\n' "$*" "$output" >&2
    exit 1
  fi
}

actionlint -shellcheck shellcheck valid.yml
expect_error 'malformed.yml:[0-9]+:[0-9]+: .*\[syntax-check\]' actionlint malformed.yml
expect_error 'unquoted.yml:[0-9]+:[0-9]+: .*SC2086' actionlint -shellcheck shellcheck unquoted.yml
expect_error 'unquoted.sh.txt:[0-9]+:[0-9]+: .*SC2086' shellcheck --format=gcc unquoted.sh.txt
echo 'Passed workflow and shell regression checks.'
