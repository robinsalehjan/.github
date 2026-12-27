#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."

# Local and hosted checks use the same immutable tool archives.
actionlint_version=1.7.12
shellcheck_version=0.12.0
case "$(uname -s)" in
  Linux) os=linux ;;
  Darwin) os=darwin ;;
  *) echo "Expected Linux or macOS" >&2; exit 1 ;;
esac
case "$(uname -m)" in
  x86_64) go_arch=amd64; sc_arch=x86_64 ;;
  arm64|aarch64) go_arch=arm64; sc_arch=aarch64 ;;
  *) echo "Expected x86_64 or ARM64" >&2; exit 1 ;;
esac

tools=$(mktemp -d)
trap 'rm -rf "$tools"' EXIT
download() {
  local release=$1 archive=$2 expected actual
  expected=$(awk -v file="$archive" '$2 == file {print $1}' config/linters.sha256)
  if [[ ! $expected =~ ^[a-f0-9]{64}$ ]]; then
    echo "Missing or ambiguous digest for $archive" >&2
    exit 1
  fi
  curl --proto '=https' --proto-redir '=https' --fail --silent --show-error \
    --location --retry 2 --max-time 60 --output "$tools/$archive" \
    "https://github.com/$release/$archive"
  if command -v sha256sum >/dev/null; then
    actual=$(sha256sum < "$tools/$archive")
  else
    actual=$(shasum -a 256 < "$tools/$archive")
  fi
  if [[ ${actual%% *} != "$expected" ]]; then
    echo "Unexpected digest for $archive" >&2
    exit 1
  fi
}

al="actionlint_${actionlint_version}_${os}_${go_arch}.tar.gz"
sc="shellcheck-v${shellcheck_version}.${os}.${sc_arch}.tar.gz"
download "rhysd/actionlint/releases/download/v$actionlint_version" "$al"
download "koalaman/shellcheck/releases/download/v$shellcheck_version" "$sc"
tar -xzf "$tools/$al" -C "$tools" actionlint
tar -xzf "$tools/$sc" -C "$tools" --strip-components=1 "shellcheck-v$shellcheck_version/shellcheck"
export PATH="$tools:$PATH"

# Explicit file lists keep deliberately invalid fixtures out of the main checks.
shopt -s nullglob
workflows=(.github/workflows/*.yml .github/workflows/*.yaml)
(( ${#workflows[@]} )) || { echo "No workflows found" >&2; exit 1; }
actionlint -shellcheck shellcheck "${workflows[@]}" examples/*.yml
while IFS= read -r -d '' file; do
  shellcheck --format=gcc "$file"
done < <(git ls-files -z --cached --others --exclude-standard -- '*.sh' '*.bash')
bash tests/lint.sh
bash actions/check-markdown/install.sh "$tools/parser"
"$tools/parser/bin/python" -I -B -m unittest discover -s tests -p 'test_*.py'
