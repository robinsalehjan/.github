# Check or create a release

Use this internal step through the [manual release workflow](../../docs/release-tools.md)
on GitHub-hosted Ubuntu 24.04 with Python 3.10+. It requires GitHub.com API
access and accepts the step-scoped `RELEASE_TOKEN` environment variable.
It performs no checkout, builds, local file writes or asset uploads. It
has no outputs and does not log release content.

The workflow checks `tag`, `prefix`, `expected-sha`, optional `package-file`
and `notes-file`, `draft` and `prerelease` with a read-only token.
`publish` is false by default. Only a separate job may set it true with
a repository-scoped contents write token. The publisher repeats validation,
checks for conflicting drafts and published releases, and verifies the
remote tag again before and after creation. Matching releases are left
alone. Existing releases and assets are never modified. If a write returns
an ambiguous result, inspect the tag and release before retrying.
