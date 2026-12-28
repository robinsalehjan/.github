# Validate a release version

Use this optional action with Python 3.10+ on GitHub-hosted Ubuntu 24.04.
No network, credentials or repository permissions are required. Supply
`tag` without `refs/tags/`. The literal `prefix` defaults to `v`, accepts
ASCII letters, digits, underscores, plus and hyphen and may be empty.
The first character cannot be a hyphen. The entire tag is limited to
255 characters. The remaining text must match [Semantic Versioning 2.0](https://semver.org/).

Optionally set either `expected-version` or a checkout-relative `package-file`
with a top-level JSON string property named `version`. A package comparison
requires a checkout of the intended revision. Use a regular file under
1 MB and simple path components. Comparison includes build metadata.
Missing or conflicting versions fail before writing outputs.

The outputs are `version` without its prefix and `prerelease` as true or
false. This action validates strings only. Use the [release workflow](../../docs/release-tools.md)
for verification against an actual GitHub tag.
