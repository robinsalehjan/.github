# Reusable label workflows

Start with [preview](../.github/workflows/preview-labels.yml). It works with a read-only token. Add [apply](../.github/workflows/apply-labels.yml) when a maintainer is ready to manage labels. Separate entry points let a caller schedule previews without granting issue writes.

## Set up a caller

1. Copy the [example](../examples/managed-labels.yml) to `.github/workflows/sync-labels.yml`. Replace both fictional references with the same reviewed full commit SHA containing the workflows. Keep the schedule, branch name and path filters in your repository.
2. For preview only, omit the apply job and the manual `apply` input. Remove the preview job's `if` condition as well. Keep `permissions: {}` at the top and the read permissions on the job.
3. Copy the [local configuration example](../examples/local-labels.json) to `.github/local-labels.json` and adapt it, or set `use-local-config: false` on both calls for shared definitions only. Review exact name matches and exclusions before enabling writes.
4. Run a preview. Check the counts against the [shared manifest](../config/labels.json) at the **action revision pinned inside the workflow** and your local definitions. Review the files to identify individual changes. Summaries omit label names.
5. To apply, enable the example’s guarded write job and boolean dispatch input. Run the caller manually from the trusted default branch and select **apply**. Preview again to confirm that no changes remain.

## Interface

Both workflows run on GitHub-hosted Ubuntu 24.04 on GitHub.com. They accept one optional boolean, `use-local-config`, defaulting to `false`. The example enables it. When enabled, checkout selects only the caller's `.github/local-labels.json` at the triggering revision and disables credential persistence. A missing or invalid file fails before writes. With the default setting no checkout runs.

| Workflow | Job token permissions | Behavior |
| --- | --- | --- |
| `preview-labels.yml` | `contents: read`, `issues: read` | Reports counts for creation, metadata updates, matches and unmanaged labels. |
| `apply-labels.yml` | `contents: read`, `issues: write` | Recomputes the plan and creates missing labels or updates managed colors and descriptions. |

The caller grants `contents: read` for the optional checkout. The pinned action uses the built-in token to read or update labels in the caller. Both workflows write a job summary and expose no workflow outputs. They accept no user secrets, repository targets or migration inputs. Do not inherit secrets.

Apply first checks the original event in a job with no token permissions. It requires `workflow_dispatch`, an explicit `apply` selection in the **original dispatch inputs**, and the exact default branch ref. A failed check blocks the write job. Scheduled runs and configuration pushes in the example only call preview. Keep the shared concurrency group in the caller to serialize runs with any existing migration workflow.

## Compatibility and recovery

Keep the same local settings on both calls. An existing custom label whose name matches a shared definition is managed unless excluded. Use `exclude` for names that should retain local metadata. Other custom labels and existing assignments stay untouched. Both workflows force migrations off. Removing a definition leaves the label in place.

Existing [action callers](../examples/sync-labels.yml) continue to work. Keep using the [action](../actions/sync-labels/) for other file paths, step outputs or separately reviewed migrations. When migrating, preserve the old triggers and exclusions, compare preview counts, then replace the old jobs. Avoid running two writers.

GitHub writes one label at a time. After a failure, preview again and review any partial changes before retrying. To roll back, restore the prior caller and pin. Restore any previously applied metadata separately.
