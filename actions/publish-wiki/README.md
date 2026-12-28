# Publish an OpenWiki draft

Use through the shared workflow in a separate job on GitHub-hosted Ubuntu
24.04 with Git, Python 3.10+, Bash and GitHub CLI. This action has no inputs
or outputs. It expects a clean checkout of the default branch at the event
SHA, `DEFAULT_BRANCH` from the event and a single `incoming/wiki-update.json`
file under the runner's temporary directory. Keep the model key out of this job.

Pass a repository-scoped `GH_TOKEN` with contents and pull request write access
only to this step. It checks the artifact base, paths, data and modes, builds
a tree in a separate index without executing generated files and checks
the remote default branch again before pushing. It refuses unexpected
branches, manually changed commit identities and PRs already marked ready.

The reserved branch `automation/openwiki` belongs to this workflow. Each run
replaces the previous generated commit using a lease. A matching draft is
reused. If draft creation fails, the action tries to remove only the new
branch while it still points to the commit it created. Empty changes perform
no writes. The publisher rechecks the complete checkpoint and skips bookkeeping-only changes. A default branch update after the final check can still make the
draft stale. Check its base during review.

Reviewers must inspect the diff and mark the draft ready. The workflow
never approves or merges. Use required reviews in branch rules for enforcement.
Delete the generated branch after closing or merging a draft before starting
a new one. If publication fails, check permissions, the base and existing
draft ownership before retrying.

The draft body lists affected pages, changed source paths referenced by the
updated claims and the net change in Mermaid fences. Each list is limited to
20 paths. Keep review notes outside the managed HTML comments. Refreshes
preserve text outside those markers. If the summary update fails after a
push, inspect the branch and retry to reconcile the body.
