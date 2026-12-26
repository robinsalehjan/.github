# Sync managed labels

Preview changes to the calling repository’s labels. Set `apply: 'true'` to create missing definitions and update colors and descriptions. The action never deletes or renames a label, edits an issue or pull request, or changes label assignments.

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

Use integer version 1. Local `exclude` and `labels` arrays are optional. Each definition requires a printable name of 1–50 characters, a six-digit hex color without a leading hash, and a printable description of up to 100 characters. Avoid leading or trailing whitespace.

The action rejects unexpected keys, duplicate keys, unknown exclusions and case-insensitive name collisions before issuing writes. A local definition cannot replace a shared name, even if excluded. If an existing label differs from a managed name only by case, exclude it or align the spelling manually.

### Outputs and failure behavior

The job summary and four numeric step outputs describe the initial plan. `create` counts missing definitions, `update` counts metadata differences, `unchanged` counts matches and `unmanaged` counts existing labels outside the plan. Reports omit names and local values.

The action uses Bash and Python 3.10+ on GitHub.com and reads the job’s built-in token. It reads all pages of the repository labels API before making changes. No personal token, external package, cache or artifact is required. Only the step summary and outputs are written locally.

GitHub applies updates individually. A failed write stops the run and earlier successful changes remain. Fix the cause, preview again, then reapply. A successful second apply with the same state makes zero writes.

## Maintaining the shared definitions

Propose additions or removals through review of the manifest and [approved fixture](../../tests/fixtures/labels-v1.tsv) together. Removing a definition stops managing it and leaves existing labels in place. Never generate this list by copying a repository’s entire label set. Keep local definitions in the caller.

Run `./scripts/check.sh` from the repository root to exercise the action against synthetic API responses. The hosted preview separately exercises GitHub's read-only API.
