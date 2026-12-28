# Install verified Swift tools

Use this optional [setup step](../../examples/macos-tools.yml) on GitHub-hosted
`macos-15` with Python 3.9+, curl and an appropriate Xcode toolchain. No
checkout, credentials or repository permissions are needed. Each input
defaults to empty. Select at least one reviewed version.

| Input | Accepted version | Outputs |
| --- | --- | --- |
| `swiftlint-version` | [0.65.1](https://github.com/realm/SwiftLint/releases/tag/0.65.1) | `swiftlint-path`, `swiftlint-version` |
| `swiftformat-version` | [0.64.8](https://github.com/swiftformat/SwiftFormat/releases/tag/0.64.8) | `swiftformat-path`, `swiftformat-version` |

The action downloads universal macOS archives from GitHub Releases and checks
their SHA-256 digests before extracting the named executables. Archives are
reused only inside the job's temporary directory and verified on every use.
An integrity mismatch stops setup. Discard the job cache and verify the
upstream asset before retrying. When updating a pin, compare the digest in
[the helper](../macos_tools.py) with the publisher's release metadata and
an independent download. Run the synthetic tests and macOS smoke job.

Only after all requested tools report the expected version does the action
publish their paths to subsequent steps. No source files or rules are
changed. Remove the step or restore an earlier reviewed action pin to roll
back. Keep file selection, lint configuration and formatting with the caller.
