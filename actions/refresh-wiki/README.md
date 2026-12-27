# Prepare an incremental update

Use through the shared OpenWiki workflow on GitHub-hosted Ubuntu 24.04 x64
with Node 24, Git, Python 3.10+ and the matching setup action. Start with a
clean, full-history checkout at the event SHA. Grant only `contents: read`.

The required inputs are `source-directory`, `provider` and `model`. Supply
`PROVIDER_KEY` only in this step's environment. Use one trusted directory of
ordinary source files, separate from `openwiki/`. Approve its current and
previous contents, existing wiki pages, instructions and metadata for the
selected OpenAI or Anthropic model before running. Hidden source entries,
symlinks, submodules and several common credential file types are rejected.

The CLI sees a temporary Git project with two scoped snapshots, the existing
wiki and its own boilerplate instructions. This limits the content supplied
to the CLI. It is not an OS sandbox. Run only on trusted revisions. Do not
supply publication credentials. Telemetry and LangSmith tracing are disabled.
The generator's standard output and error are suppressed.

The action never initializes a repository. It requires a completed checkpoint
and an existing index. A changed source triggers an incremental update.
A failed, interrupted or invalid run produces no publishable bundle.
A completed update copies validated changes to the checkout and creates
`wiki-update.json` in runner temporary storage. The string output `changed`
indicates whether there are files to review. Validate diagrams before upload.
