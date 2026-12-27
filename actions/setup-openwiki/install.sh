#!/usr/bin/env bash
set -euo pipefail

version=0.11.0
cli_digest=f5d2a10a026680cb4a393104242543b836b9a30adcb4403f713194cfb78ea9a0964f90f251d02621ffc177e1b4c49d64cf09b7907a32c82c0202fa652d44aa42
sqlite_version=12.11.1
sqlite_digest=99c43785639d5d3690c396ba245ee680ac8b469a46b19233a3546f0eb7f8e312

if [[ $(node -p 'process.platform+"-"+process.arch+"-"+process.versions.node.split(".")[0]+"-"+process.versions.modules') != linux-x64-24-137 ]]; then
  echo 'OpenWiki setup requires Node.js 24 on Ubuntu x64.' >&2
  exit 1
fi

root=$(mktemp -d "$RUNNER_TEMP/openwiki.XXXXXXXX")
trap 'rm -rf "$root"' EXIT
mkdir "$root/boilerplate" "$root/tool" "$root/bin" "$root/home"
cd "$root"
export HOME="$root/home" OPENWIKI_TELEMETRY_DISABLED=1
export LANGCHAIN_TRACING_V2=false LANGSMITH_TRACING=false
fetch() {
  curl -q --proto '=https' --proto-redir '=https' --fail --silent --show-error \
    --location --retry 2 --max-time 90 --output "$2" "$1"
}

fetch "https://registry.npmjs.org/openwiki/-/openwiki-$version.tgz" cli.tgz
echo "$cli_digest  cli.tgz" | sha512sum --check --status || { echo 'Unexpected OpenWiki archive.' >&2; exit 1; }
tar -xzf cli.tgz -C tool --strip-components=1
cd tool
# The published shrinkwrap covers only production dependencies.
node --input-type=commonjs - "$version" "$sqlite_version" <<'JS'
const fs = require('node:fs');
const manifest = require('./package.json');
const locked = require('./npm-shrinkwrap.json').packages;
if (manifest.name !== 'openwiki' || manifest.version !== process.argv[2] ||
    locked['node_modules/better-sqlite3'].version !== process.argv[3]) process.exit(1);
delete manifest.devDependencies;
fs.writeFileSync('package.json', JSON.stringify(manifest));
JS
npm ci --no-update-notifier --ignore-scripts --omit=dev --no-fund --no-audit --loglevel=error

# Avoid the native module's install hook and its unpinned fallback downloads.
archive="better-sqlite3-v$sqlite_version-node-v137-linux-x64.tar.gz"
fetch "https://github.com/WiseLibs/better-sqlite3/releases/download/v$sqlite_version/$archive" sqlite.tgz
echo "$sqlite_digest  sqlite.tgz" | sha256sum --check --status || { echo 'Unexpected SQLite archive.' >&2; exit 1; }
tar -xzf sqlite.tgz -C node_modules/better-sqlite3 build/Release/better_sqlite3.node
node --input-type=module - "$version" "$root/boilerplate" <<'JS'
import { OPENWIKI_VERSION } from './dist/version.js';
import Database from 'better-sqlite3';
import { ensureCodeModeRepoSetup } from './dist/ingestion/code-mode.js';
if (OPENWIKI_VERSION !== process.argv[2]) throw Error('Unexpected installed OpenWiki version');
const db = new Database(':memory:');
db.prepare('select 1').get();
db.close();
await ensureCodeModeRepoSetup(process.argv[3]);
JS
ln -s "$root/tool/dist/cli/cli.js" "$root/bin/openwiki"
"$root/bin/openwiki" --help >/dev/null
printf '%s\n' "$root/bin" >> "$GITHUB_PATH"
trap - EXIT
echo "Verified OpenWiki $version and SQLite $sqlite_version."
