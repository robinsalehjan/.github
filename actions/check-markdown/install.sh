#!/usr/bin/env bash
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
python3 -I -m venv "$1"
"$1/bin/python" -I -m pip --isolated --disable-pip-version-check install \
  --no-cache-dir --no-input --quiet --only-binary=:all: --require-hashes \
  --index-url https://pypi.org/simple -r "$here/requirements.txt"
