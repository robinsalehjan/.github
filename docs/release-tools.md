# Release preparation

These tools are optional. They do not introduce release triggers into other
repositories. Pin the reviewed full commit on GitHub-hosted Ubuntu 24.04.
Each example contains fictional references that need replacement.

## Review changes

Use [the review example](../examples/release-review.yml) for read-only
version checking and a local changelog. Set the review checkout to the
intended revision with full history. The [version action](../actions/validate-version/)
can compare a declared package version, including prerelease and build
metadata. The [changelog action](../actions/changelog/) writes a temporary
file. Review it in the caller's environment and edit it before committing
any approved notes. The publisher never consumes raw generated notes.

## Validate a tag

Use [the manual caller](../examples/release.yml) with the reusable
`release.yml` workflow. Run it from the default branch. Only manual dispatch
on that branch can proceed. No checkout, build or project script runs with
publishing credentials. Only GitHub.com is supported.

| Input | Default | Contract |
| --- | --- | --- |
| `tag` | Required | Existing tag name without `refs/tags/`. Lightweight and single-level annotated tags are supported. |
| `expected-sha` | Required | Exact 40-character lowercase SHA of the reviewed commit, including for annotated tags. |
| `prefix` | `v` | Literal prefix stripped before Semantic Versioning validation. |
| `package-file` | Empty | Optional repository-relative JSON file at the tag commit. Its version must match exactly. |
| `notes-file` | Empty | Optional reviewed Markdown file at that same commit. Omit for an empty body. |
| `prerelease` | `false` | Must exactly match the presence of a prerelease identifier. |
| `draft` | `true` | Create a draft for manual review. Set false only for immediate publication. |
| `publish` | `false` | Enable a separate creation job after successful read-only validation. |

The workflow exposes no outputs. It reads the tag, optional files and release
inventory with the read-only job token. Keep file paths simple, without dot
components, spaces, globs or traversal. Use regular files up to 1 MB and at
most 125,000 characters of notes. Review the selected revision and protect
release tags against deletion or movement. A valid tag alone does not prove
that its code was reviewed or passed checks.

## Create a draft or release

1. Run the dry run with `contents: read` and no publishing credential.
2. Check the expected SHA, review notes, existing drafts and downstream
   triggers. Configure a single-repository token with contents write access.
3. Explicitly set `publish: true` and pass that token as `release-token`.
   Keep `draft: true` for a draft. The write token goes only to the
   [creation step](../actions/github-release/) on a separate runner. Its
   validation repeats because a read-only token may not see drafts.
4. Inspect the resulting release. Matching requests are no-ops. A conflict
   fails without changing the existing release. Publish an existing draft
   through a separate manual review. This workflow never promotes drafts,
   overwrites assets or deletes releases.

The title is the tag. No notes are generated during publication. The
workflow serializes requests within each repository and checks the target
immediately before and after the create request. GitHub does not offer
atomic tag verification and release creation. If a tag changes or a network
request fails, verify the resulting state before retrying. Release inventories
of 10,000 or more entries require manual review. Restore the previous caller
pin or remove the caller to stop adoption. A rollback does not undo publication.
