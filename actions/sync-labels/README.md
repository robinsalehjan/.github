# Sync managed labels

Preview changes to the calling repository’s labels. Set `apply: 'true'` to create missing definitions and update colors and descriptions. Routine sync preserves existing names and assignments. [Migrations](#migrate-retired-labels) require a separate opt-in.

Use the [reusable workflows](../../docs/labels.md) for scheduled previews and guarded manual updates. The action remains available for custom jobs and configuration paths.

## Try a preview

Copy [the caller example](../../examples/sync-labels.yml) into a workflow in your repository. Replace both fictional references with the publisher’s action path and a full reviewed commit SHA containing the action. The all-zero SHA is a placeholder.

```yaml
permissions: {}
jobs:
  preview:
    runs-on: ubuntu-24.04
    permissions:
      issues: read
    steps:
      - uses: example-owner/automation/actions/sync-labels@0000000000000000000000000000000000000000
```

The example schedules weekly read-only checks. Manual runs default to preview. To apply, dispatch from the trusted default branch and select **apply**. The write job requires `issues: write`. Retain the default-branch guard, use a protected branch and never run apply on untrusted code. Each run recalculates its plan from live data.

## Decide which labels to manage

1. Start with the [versioned manifest](../../config/labels.json) bundled with the action. No checkout of the caller is needed for these defaults.
2. Exclude any shared names you want to keep under local control. An excluded label is never created or updated.
3. Add any local definitions you explicitly want to manage. All other names are untouched, even when they share a prefix with a managed label.

For example, excluding `priority:low` preserves its current local color and description. A custom `priority:urgent` stays untouched by default. A label with the exact same name as a shared definition is managed unless excluded. Review new names before updating the action pin.

Save a local JSON file such as [this example](../../examples/local-labels.json) in the caller’s repository.

```json
{
  "version": 1,
  "exclude": ["priority:low"],
  "labels": [
    {"name": "topic:examples", "color": "388bfd", "description": "Example updates"}
  ]
}
```

When using a local file, add `contents: read` to each job, check out the caller and pass the same `config` path to both preview and apply. The following steps show the preview variant.

```yaml
steps:
  - uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1 # v7.0.1
    with:
      persist-credentials: false
  - uses: example-owner/automation/actions/sync-labels@0000000000000000000000000000000000000000
    with:
      config: .github/local-labels.json
```

### Inputs and validation

| Input | Default | Behavior |
| --- | --- | --- |
| `apply` | `'false'` | Only the literal string `'true'` enables writes. Other spellings fail validation. |
| `config` | Empty | Optional relative path within the caller’s checkout. An explicitly requested missing file or a path escaping the workspace fails the run. |
| `migrations` | `'off'` | Use `'preview'` with writes disabled. Applying migrations requires both `'apply-<fingerprint>'` and `apply: 'true'`. |

Use integer version 1. Local `exclude` and `labels` arrays are optional. Each definition requires a printable name of 1–50 characters, a six-digit hex color without a leading hash, and a printable description of up to 100 characters. Avoid leading or trailing whitespace.

The action rejects unexpected keys, duplicate keys, unknown exclusions and case-insensitive name collisions before issuing writes. A local definition cannot replace a shared name, even if excluded. If an existing label differs from a managed name only by case, exclude it or align the spelling manually.

### Outputs and failure behavior

The job summary and four numeric step outputs describe the initial plan. `create` counts missing definitions, `update` counts metadata differences, `unchanged` counts matches and `unmanaged` counts existing labels outside the plan. Reports omit names and local values. Migration runs also return `rename`, `merge` and `delete` counts and a SHA-256 `fingerprint`. These four outputs are empty during routine sync.

The action uses Bash and Python 3.10+ on GitHub.com and reads the job’s built-in token. It reads all pages of the repository labels API before making changes. No personal token, external package, cache or artifact is required. Only the step summary and outputs are written locally.

GitHub applies updates individually. A failed write stops the run and earlier successful changes remain. Fix the cause, preview again, then reapply. A fresh plan after a successful apply should show zero changes.

## Migrate retired labels

The [migration manifest](../../config/label-migrations.json) ships empty. Removing a name from the shared definitions alone always leaves the existing label in place. To retire a label, review an explicit rule alongside the shared definitions. For example, a fictional migration might contain

```json
{
  "version": 1,
  "migrations": [
    {"operation": "rename", "from": "enhancement", "to": "feature"},
    {"operation": "delete", "name": "priority:obsolete"}
  ]
}
```

Each source must be unique and absent from the current shared definitions. Every destination must match a current shared name exactly. Missing sources are skipped. Multiple sources can point to the same destination.

| Repository state | Result after approval |
| --- | --- |
| Rename destination is missing | Rename the original label in place, keeping its ID and assignments. Apply the shared color and description. |
| Rename destination already exists | Add it to each issue and pull request that needs it. Verify coverage and recheck the source before removing the old label. Other assignments stay in place. |
| Delete source has no assignments | Recheck and delete by ID. |
| Delete source is in use | Stop before any writes. Use a rename to preserve the assignments or exclude the source. |

**GitHub Discussions** can also use labels. GitHub’s label API omits discussion assignments, so the action blocks merges and deletions when Discussions is enabled or the setting cannot be verified. Routine sync and in-place renames remain available. Exclude affected sources and review them manually. Disabling Discussions can hide existing assignments.

Review the rules before changing pins. GitHub does not track whether a matching source name was originally local. Protect such names with the caller’s `exclude` list or a local definition. Excluding either endpoint skips the migration. Excluding just the source still allows normal sync of the destination. Remove retired exclusions if a later pin drops the corresponding rules.

### Preview and approve

1. Copy the [manual workflow](../../examples/migrate-labels.yml). Replace both fictional references with the same reviewed full SHA. Pass the same local configuration used for routine sync, including the checkout and `contents: read` when needed. Keep the shared concurrency group and trusted default-branch guard.
2. Dispatch with the fingerprint blank. The preview needs `issues: read` and `pull-requests: read` to enumerate both open and closed issues and all pull requests, including merged ones. Review the normal sync plan and match each numbered operation in the summary to its rule in the pinned manifest, starting at 1.
3. To approve, dispatch again on the trusted default branch with the 64-character fingerprint from that preview. The write job needs `issues: write` and `pull-requests: write` for label changes and assignment transfers. It recalculates the plan and rejects a mismatch before writing. It runs migrations first, then applies ordinary sync. Keep approval manual. The fingerprint detects changes and anyone with workflow access can read it.
4. Preview again to verify the result. A new approval is needed for a changed plan, including a recreated source, a new assignment to it or a different set of assignments to copy.

Migrations use the calling job’s token and GitHub’s GraphQL API. Run them during a quiet period. GitHub has no atomic check-and-delete operation, so a concurrent edit after the last check could be lost. Large merges make one additive request per missing assignment and can hit rate limits. If interrupted, let limits reset and preview again. The action skips assignments already copied and leaves the source in place when verification fails.

## Maintaining the shared definitions

Propose additions or removals through review of the manifest and [approved fixture](../../tests/fixtures/labels-v1.tsv) together. Removing a definition stops managing it and leaves existing labels in place. Never generate this list by copying a repository’s entire label set. Keep local definitions in the caller.

Run `./scripts/check.sh` from the repository root to exercise the action against synthetic API responses. The hosted preview separately exercises GitHub's read-only API.
