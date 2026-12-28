# Install Homebrew tools

Use [the macOS example](../../examples/macos-tools.yml) on a GitHub-hosted
`macos-15` runner with Homebrew and Python 3.9+. No checkout, credentials
or repository permissions are needed. This optional action has no outputs.

Set `formulae` to a newline-separated list of trusted core formula names such
as `jq` and `openssl@3`. The complete input is validated before running brew.
Flags, taps, casks and shell fragments are rejected. Duplicates and already
installed formulae are skipped. Installation can access Homebrew servers and
upstream sources and changes the runner's Homebrew prefix. A previously
installed formula may be older than the latest version. Keg-only tools can
require separate PATH configuration by the caller.

Automatic updates, analytics and cleanup are disabled for these commands.
Recognized transient failures retry twice with one and two second delays.
A failed attempt can take five minutes. Other errors stop immediately. Check
the named formula and network access if setup fails. Remove the step to stop
installation on later jobs.
