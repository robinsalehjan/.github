# Incremental OpenWiki automation

Use the [reusable workflow](../.github/workflows/openwiki-update.yml) to
refresh an existing repository wiki. The [example caller](../examples/openwiki-update.yml)
shows manual dispatch and a weekly schedule. It has no effect until a caller
adds its own workflow. There is no automatic rollout or merge.

## Before enabling

1. Initialize OpenWiki locally, inspect the result and commit the existing
   `openwiki/index.md`, generated pages and a completed `.last-update.json`
   with a reachable Git checkpoint. Use the default wiki layout for this
   workflow. The updater refuses a missing or interrupted checkpoint.
2. Choose one dedicated, trusted source directory. Review both its previous
   and current contents and the entire existing wiki for secrets. Confirm
   that the provider is approved to process them. Keep human instructions
   in `openwiki/INSTRUCTIONS.md`. Keep other hand-written documents outside
   the generated tree.
3. Pin the workflow to a reviewed full commit. Use the example's manual
   trigger first. Set a repository variable for the approved model and supply
   one named provider secret. Start with `publish: false`. A manual run can
   incur model costs. Add a schedule only after checking the results.
4. To publish, set `publish: true` and pass a separate repository-scoped
   publication token. Reserve the branch `automation/openwiki`. Configure
   required human review on the target branch and inspect other workflows
   that a branch push or draft PR might trigger.

## Interface

| Input or secret | Required | Meaning |
| --- | --- | --- |
| `source-directory` | Yes | One checkout-relative directory of ordinary files. No globs, traversal, hidden source entries, submodules or symlinks. |
| `provider` | Yes | `openai` or `anthropic`. No caller-supplied endpoint or command. |
| `model` | Yes | Approved ID made of letters, digits, dots, underscores and hyphens. |
| `publish` | No | Boolean, default false. Off runs validation without uploading or pushing. |
| `provider-key` | Yes | Model API key supplied only to the refresh step. |
| `publication-token` | Only to publish | Separate token scoped to a single repository with contents and pull requests write. Supply only to the draft step. |

The workflow exposes no outputs. Both jobs use GitHub-hosted Ubuntu 24.04
x64, read-only job tokens and a full checkout with credentials disabled.
Only scheduled or manually dispatched runs on the default branch can proceed.
A repository concurrency group prevents overlapping updates. Each job uses
a different runner. Do not inherit secrets or use a privileged runner.

## What leaves the runner

[Setup](../actions/setup-openwiki/) downloads pinned public dependencies.
[Generation](../actions/refresh-wiki/) compares the selected source at the
last successful commit with the current revision. If identical it skips the
model. Otherwise the temporary Git project has two scoped snapshots, the
existing wiki and standard CLI instructions. Its synthetic commit IDs are
mapped back to the real checkpoint IDs for publication.

The approved provider may receive current and previous scoped source, paths,
diffs, existing pages, claims, metadata and instructions. OpenWiki runs
`code --update --print` with telemetry and tracing disabled. It receives no
publication token. The scoped copy limits input and is not an OS sandbox.
Only use reviewed content and approved models. Do not depend on filename
filters to remove secrets. No model output is printed by the wrapper.

[Path validation](../actions/check-wiki-changes/) and [diagram validation](../actions/check-mermaid/)
must pass. Invalid changes, partial runs or an interrupted checkpoint block
publication. With publishing enabled, only a JSON bundle of changed documents,
checkpoint metadata and deletion records is uploaded to GitHub Actions. The
artifact has one-day retention and is visible to users with artifact access.
No source archive, model key or raw trace is uploaded.

## Review and recovery

The [publisher](../actions/publish-wiki/) fetches the specific artifact by ID,
verifies its digest and checks its expected base, paths, contents and modes
again. It updates a single draft using a Git lease. It never runs generated
files. No change means no push. Review the diff before marking it ready.
Once a draft is ready, further automation refuses to overwrite it.

A stale base needs a new run. For a rejected output, check the protected
paths and checkpoint status locally. If a branch and draft disagree, inspect
their history before intervening. To roll back, disable the caller schedule,
restore the previous pin and review any outstanding draft separately.
Existing automation does not require migration.

For standalone diagram checks see the [example job](../examples/wiki-checks.yml).
To test locally, run `./scripts/check.sh` and `bash tests/mermaid.sh` with Node
24. The integration tests use a stub generator, a local bare Git remote and a
draft recorder. They need no provider credentials and do not contact a model.
