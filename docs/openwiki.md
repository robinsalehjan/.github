# Incremental OpenWiki automation

The [reusable workflow](../.github/workflows/openwiki-update.yml) checks or
refreshes an existing repository wiki. A caller opts in on its default
branch. Merging the shared workflow enables no schedules, releases or
automatic merges.

## Adoption

1. Initialize the default `openwiki/` layout locally. Review and commit
   `index.md`, the generated pages, claim sidecars and a completed
   `.last-update.json` with a reachable Git revision. Keep human instructions
   in `openwiki/INSTRUCTIONS.md` and other hand-written documents outside
   the generated tree. A custom `.openwiki.json` location is unsupported.
2. Review the proposed inputs and both revisions for secrets. Start with
   the [manual inventory](../examples/openwiki-inventory.yml), replacing the
   fictional reference with a reviewed full SHA. No provider or token is
   needed. Check file counts, excluded entries, missing evidence, stale or
   unresolved claims, page consistency and broken links. A successful
   inventory means the check completed. Review any findings before proceeding.
3. Use the [generation example](../examples/openwiki-update.yml) with the
   same selection. Start with manual dispatch and leave the schedule out
   during evaluation. Set an approved model ID, per-attempt budget and
   scoped provider key. **Even with `publish: false`, generation can send
   data to the provider and incur costs.** Use `inventory-only: true` to
   avoid generation.
4. For draft publication supply a separate single-repository credential,
   reserve `automation/openwiki` and require human approval on the target
   branch. Inspect branch and PR triggers, including deployments. Test an
   ignored edit, a change in each source root, no changes, failed generation,
   a repeat draft update and a run after merging. Then enable a schedule.

## Interface

| Input or secret | Default | Meaning |
| --- | --- | --- |
| `source-paths` | Empty | One to 100 approved checkout-relative files or directories, one per line. |
| `source-directory` | Empty | Existing single-directory callers can retain this input. Choose exactly one source input. |
| `inventory-only` | `false` | Run local coverage checks without a model, draft or artifact. Overrides publication. |
| `provider` and `model` | Empty | Required for generation. Use `openai` or `anthropic` and an approved model ID. |
| `max-page-model-calls` | `100` | Integer from 1 to 100 per page attempt. One worker. Retries and planning can add costs. Set a separate provider spending limit. |
| `publish` | `false` | Hand validated changes to the separate draft job. |
| `review-graph` | `false` | Prepare a separate offline reader for a private repository when publishing a meaningful change. |
| `provider-key` | Omitted | Required for generation. Supply only to the refresh step. |
| `publication-token` | Omitted | Required to publish. Scope to one repository with contents and pull requests write. |

There are no workflow outputs. Only scheduled or manually dispatched runs
on the default branch proceed. A repository concurrency group prevents
overlap. Each job runs on a separate GitHub-hosted Ubuntu 24.04 x64 runner
with a read-only job token and a full checkout without persisted credentials.
Do not inherit secrets. No new permissions are required for existing callers.

## Source review and migration

Use explicit paths with ASCII letters, digits, dots, underscores or hyphens
in each component. Omit trailing slashes. Each selection must include an
ordinary current file after exclusions. Never select the entire checkout,
the wiki or root agent instructions. Exclude hidden files and credentials.
Remaining hidden entries, symlinks, submodules and common credential filenames
fail the run. Filename checks cannot guarantee content is safe.

The pinned [OpenWiki matcher](https://github.com/langchain-ai/openwiki/tree/v0.11.0#ignoring-paths)
filters the source list **before copying source blobs**. It supports
comments, directory rules, wildcards and ordered negation. Current rules
apply to both snapshots. Historical rules also apply to historical files.
Keep the current ignore file safe to share with the model. The wrapper
rejects malformed rules, bracket or brace patterns, removal of all active
rules and exclusions covering the wiki. Never include secrets in rules or
instructions. For example, a caller could commit the following rules.

```text
sample-src/.env
sample-src/generated/
sample-tests/*.log
!sample-tests/approved.log
```

Use inventory before the first automated refresh. Legacy local checkpoints
have no recorded scope. On a meaningful automated update the wrapper stores
a digest of the approved selection and current rules in the checkpoint.
If that policy changes, review the new inventory and reconcile the wiki
locally against the new scope. Commit a fresh local checkpoint before
resuming automation. Reconcile missing citations locally unless the deletion
is visible in the approved diff. Avoid broadening access just to pass a check.

## Validation and data flow

[Setup](../actions/setup-openwiki/) downloads pinned public dependencies.
[Refresh](../actions/refresh-wiki/) creates a temporary Git project with two
filtered snapshots, current rules, existing wiki and standard CLI instructions.
It checks evidence before skipping an unchanged selection. A changed selection
or outstanding findings can trigger `openwiki code --update --print`.
Synthetic Git revisions in JSON metadata are mapped back to real revisions.

The approved provider may receive both source snapshots, paths, diffs, rules,
pages, claims, metadata and instructions. Run only on trusted content. The
copy limits inputs but provides no OS isolation. Telemetry and tracing are
disabled. The generator receives no publication token. The wrapper suppresses
provider output. Diagnostics include counts and affected page locations.

[Path validation](../actions/check-wiki-changes/) and
[diagram validation](../actions/check-mermaid/) must pass. The wrapper
checks the proposed tree with the pinned claim resolver, manifest reader
and internal link validator, including index pages. Broken inline links,
missing Markdown heading anchors, unresolved or stale claims, inconsistent
page versions, degraded diagram markers and invalid checkpoints block
publication. External targets and the accuracy of page prose still need
review. A run producing only bookkeeping changes leaves the last reviewed
checkpoint intact. The same source diff can be reconsidered on the next run.

Publishing uploads a JSON bundle of changed documents, metadata and deletion
records with one-day retention. The optional graph adds a separate one-day
artifact containing **all generated wiki pages** in graph JSON and a local
HTML reader. It uses the pinned graph builder, escaped text and local links
without external scripts, fonts or network requests. Extract and open
`index.html` locally. Restrict artifact access accordingly. The workflow
never publishes the graph to a site. The reader is excluded from the draft job.

## Draft review and recovery

The [publisher](../actions/publish-wiki/) downloads only the update artifact
by ID with digest verification, then checks the base, checkpoint, paths,
contents and modes again. It never executes generated files. It updates one
draft using a Git lease. The managed review section lists pages, changed
sources cited by updated claims and the net change in diagram fences.
Keep human notes outside its markers. Check evidence and permissions before
marking the draft ready.

The publisher refuses a ready draft, a stale base, unexpected branch history
or a branch without a matching open draft. Inspect mismatches before retrying.
Delete the verified automation branch after merging or closing the draft.
For rollback, disable the caller schedule, restore its previous pin and
review outstanding drafts separately.

## Local workspaces and tests

Related repositories can each maintain a wiki and an independent refresh
workflow. Run `openwiki link` locally to group initialized checkouts.
Use `openwiki workspace current` to check membership and
`openwiki workspace use example` to select among multiple workspaces.
Verify search from each checkout. Pass the supplying wiki ID, page and
section anchors to `openwiki_read` and inspect provenance against source.
Keep the registry, local paths and repository relationships private.
[Linked search](https://github.com/langchain-ai/openwiki/tree/v0.11.0#create-wiki-workspaces)
requires no cross-repository CI access.

Run `./scripts/check.sh` and `bash tests/mermaid.sh` with Node 24. In the
matching setup action environment, run the installed-tool suite as well.

```sh
TEST_PINNED_OPENWIKI=true python3 -I -B -m unittest discover -s tests -p 'test_wiki*.py'
```

The suite uses a stub model invocation, a local Git remote and a draft
recorder. It tests the pinned parser, evidence resolver, links and graph
without credentials. See also the [standalone diagram example](../examples/wiki-checks.yml).
