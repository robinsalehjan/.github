# Install verified Swift tools

Use this setup step on GitHub-hosted [macOS 15](../../examples/macos-tools.yml)
(Apple silicon or Intel) or [Ubuntu 24.04](../../examples/linux-swift.yml)
(x86-64). Both need Python 3.9+ and curl. Use the runner's Swift toolchain
and system libraries. SwiftLint on Linux needs `libxml2.so.2` and Swift’s
`libsourcekitdInProc.so` for linting. Other Linux
architectures are unsupported. Xcode and Homebrew setup remain macOS-only.

No checkout, credentials or repository permissions are needed. Each version
defaults to empty. Select at least one reviewed version.

| Input | macOS | Linux x86-64 | Outputs |
| --- | --- | --- | --- |
| `swiftlint-version` | [0.65.1](https://github.com/realm/SwiftLint/releases/tag/0.65.1) | 0.65.1 or [0.65.0](https://github.com/realm/SwiftLint/releases/tag/0.65.0) | `swiftlint-path`, `swiftlint-version` |
| `swiftformat-version` | [0.64.8](https://github.com/swiftformat/SwiftFormat/releases/tag/0.64.8) | 0.64.8 | `swiftformat-path`, `swiftformat-version` |

Existing macOS callers need no changes. The runner selects the archive.
Unsupported platforms and versions fail before download. For example,
selecting SwiftLint 0.65.0 on macOS fails before either tool is installed.

The action downloads the platform archives from GitHub Releases and checks
their SHA-256 digests before extracting the named executables. Archives are
reused only inside the job's temporary directory and verified on every use.
An integrity mismatch stops setup. Discard the job cache and verify the
upstream asset before retrying. When updating a pin, compare the digest in
[the helper](../macos_tools.py) with the publisher's release metadata and
an independent download. Run the synthetic tests and both hosted smoke jobs.

Only after all requested tools report the expected version does the action
publish their paths to subsequent steps. No source files or rules are
changed. Remove the step or restore an earlier reviewed action pin to roll
back. Keep file selection, lint configuration and formatting with the caller.
