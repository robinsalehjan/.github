# Prepare an incremental update

Use the [shared workflow](../../docs/openwiki.md) with the matching pinned
setup action on GitHub-hosted Ubuntu 24.04 x64, Node 24, Python 3.10+ and
Git. Start from a clean full-history checkout at the event SHA. Grant
`contents: read` only.

Choose exactly one of `source-directory` or `source-paths` (one approved
directory or file per line). Set `inventory-only: "true"` to inspect
coverage without credentials or model calls. Generation is the default and
requires `provider`, `model` and a step-scoped `PROVIDER_KEY`. The optional
`max-page-model-calls` limits each attempt to 1–100 calls, default 100.
The single worker runs with tracing and telemetry disabled.

The pinned CLI's matcher filters historical and current paths before copying
source blobs into a temporary Git project. Review both revisions, the current
ignore file, wiki and instructions for provider access. The scoped copy limits
input but cannot isolate untrusted content at the OS level. Keep publishing
credentials out of this job.

Use the default `openwiki/` layout and a completed checkpoint. The action
checks evidence, internal links, page versions and output paths. The string
output `changed` is `true` only for a meaningful validated update. Such an
update changes the runner checkout and writes `wiki-update.json` under the
runner's temporary directory. The optional `review-graph` input defaults to
`"false"`. When enabled it also prepares `wiki-reader/` there. The action
itself uploads nothing. Run the path and Mermaid checks before publication.
