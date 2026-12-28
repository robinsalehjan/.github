# Install OpenWiki

Use this composite step on a fresh GitHub-hosted Ubuntu 24.04 x64 runner
after selecting Node 24. It requires npm, Bash, curl, tar and GNU coreutils.
There are no inputs, outputs, secrets, provider settings or repository
permissions. The step installs under runner temporary storage and adds only
the CLI directory to the path for subsequent steps. No global npm install
or checkout is needed.

The installer verifies the OpenWiki 0.11.0 npm archive, removes development
dependencies from the temporary manifest to match its production shrinkwrap
and runs `npm ci` with installation scripts disabled. It separately verifies
the upstream better-sqlite3 12.11.1 Linux x64 binary for Node ABI 137.
It checks the CLI's own version module, exercises SQLite in memory, prepares
the standard agent instructions in temporary storage and runs `openwiki --help`.
This version of the CLI does not support `--version`.

If setup fails, check the runner, npm registry access and the pinned GitHub
release asset. To change the pin, inspect the npm package and shrinkwrap,
compare the archive SHA-512 with npm's published integrity, check the SQLite
version and ABI and compare the binary SHA-256 with the upstream release.
Update all pins together. Retest help, setup, a failed download and the
instruction template before adopting a new revision. Never substitute an
unverified latest version.

The refresh action imports the installed version's ignore, link, claims,
page-manifest and visualization modules. When changing the CLI pin, run the
installed-tool suite in the [workflow guide](../../docs/openwiki.md) and verify
those module paths and schemas. Incompatible modules must fail closed.
