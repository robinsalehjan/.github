# Releases and dependency updates

## Compatibility

Version the repository as a unit with [Semantic Versioning](https://semver.org/). A release tag has the form `vMAJOR.MINOR.PATCH` and identifies one reviewed commit. Never move or reuse a published tag. Publish a new patch to correct a faulty release.

| Change | Version |
| --- | --- |
| Remove or rename an input or output, require a new secret or permission, change a behavioral default, or drop a supported runtime | Major |
| Add a backward-compatible option or output, or mark an interface deprecated | Minor |
| Correct a defect while preserving the public contract | Patch |

During initial development, flag breaking changes in the release notes and bump the minor version for them. After 1.0, announce deprecations in a minor release, keep the previous interface working for at least one minor release and remove it only in a major release. Document urgent security exceptions and safe alternatives immediately.

## Publish, adopt and roll back

The optional [release tooling guide](release-tools.md) covers tag checks, local notes and the separate creation job.

1. Review the diff, public examples and dependency changes. Require passing validation on the release commit. Write notes covering compatibility, permissions, migration and known limitations.
2. Tag the reviewed commit and publish matching notes. Verify the tag points to the reviewed revision. A release does not automatically update any caller.
3. In a trusted checkout of the publisher, fetch tags with `git fetch origin --tags`. For example, `git rev-parse --verify 'v1.2.0^{commit}'` resolves a fictional tag to its full commit, including for an annotated tag. Compare it with the approved commit before use.
4. Review the changes since the last pin. Update the caller’s full SHA and adjacent version comment together. Test the new revision on a branch with minimal permissions.
5. To roll back, restore the previous reviewed SHA and comment in the caller and rerun validation. Check for persistent changes that require separate recovery.

### Example release note (fictional)

**v1.2.0** adds an optional `format` input to a sample report action. Existing callers retain text output and the same read-only permissions. To opt in, set `format: json` and update the downstream parser. To revert, remove the input and restore the previous pin.

## Reviewing updates

[Dependabot](../.github/dependabot.yml) checks the workflow directory and the Node setup composite on Mondays. The Actions queue allows up to three open version updates. The diagram checker has a separate weekly npm group with one open version update at a time. Both ecosystems group minor and patch version updates and leave major updates for individual review. Security updates follow the default security update policy. Review the lockfile and run the diagram tests when it changes.

The root Actions entry covers workflow files and a root action manifest. When a new composite adds a remote `uses` reference, include its directory in the Actions list. Add a separate npm entry for any new installed package. Confirm each directory appears in the next Dependabot job log. Review local references, examples and downloaded tools separately.

Check downloaded tool versions in [the check script](../scripts/check.sh) and verify every [platform digest](../config/linters.sha256) against the upstream release before updating.

A sample checkout update preserves the full pin on both sides of the diff.

```diff
- uses: actions/checkout@9c091bb21b7c1c1d1991bb908d89e4e9dddfe3e0 # v7.0.0
+ uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1 # v7.0.1
```

Verify the upstream owner, tag and resolved commit, review the [changes](https://github.com/actions/checkout/compare/v7.0.0...v7.0.1) and inspect any permission or runtime changes. Run the checks before merging. Reject updates that replace a full pin with a branch or tag.
