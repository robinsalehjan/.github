# Shared GitHub automation

Reusable automation for GitHub Actions. Projects choose the components they need and keep control of triggers, credentials and deployment policy.

## Available on this branch

[Release preparation](docs/release-tools.md) validates version tags and declared package versions, writes a job-local changelog and offers a manual GitHub release workflow. The workflow defaults to read-only validation.

[Label workflows](docs/labels.md) let callers schedule read-only previews and opt into manual updates on the default branch. Both use the [label action](actions/sync-labels/) to reconcile shared definitions and optional local additions. Routine sync respects exclusions and leaves unmanaged labels alone.

[Label migrations](actions/sync-labels/#migrate-retired-labels) can rename labels, consolidate duplicates or delete unused labels. They require explicit rules and separate approval. The bundled migration list is empty.

[Node.js package checks](docs/node-ci.md) install locked dependencies, optionally audit them and check a Worker bundle without deploying. Use the [combined workflow](examples/node-ci.yml) or [individual steps](examples/node-steps.yml) in a custom job.

[Markdown validation](actions/check-markdown/) checks local files and headings by default. [Message validation](actions/check-message/) lets callers choose pull request titles, commit subjects or both. Neither check is enabled automatically in other projects.

[OpenWiki automation](docs/openwiki.md) checks local evidence coverage and refreshes an existing wiki from approved source files and directories. Publication is optional and uses a separate job to maintain a draft pull request.

[macOS developer tools](examples/macos-tools.yml) install selected Homebrew formulae, verify an Xcode toolchain and install pinned SwiftLint or SwiftFormat binaries independently. [Linux Swift tools](examples/linux-swift.yml) use the same setup action on Ubuntu 24.04 x86-64.

## Community templates

The [issue forms and pull request template](docs/community-templates.md) provide
defaults for repositories that lack their own templates. GitHub selects them
from the default branch independently of action versions. Review local overrides
and account-wide impact before changing these files.

## Check a change locally

From a clean checkout, run

```sh
./scripts/check.sh
```

Use Linux or macOS on x86-64 or ARM64 with Python 3.10+ including venv and pip, Bash, Git, curl, tar, awk, grep and either sha256sum or shasum. The script downloads pinned actionlint and ShellCheck releases into a temporary directory, verifies their [SHA-256 digests](config/linters.sha256) before extraction and cleans up on exit. It installs the [hash-pinned Markdown parser](actions/check-markdown/requirements.txt) in a temporary environment. It needs network access to GitHub releases and PyPI and no credentials.

The same command runs on pull requests, pushes to main and manual dispatch. It checks workflows, embedded shell, example callers and standalone shell scripts, then runs the offline regression tests. Hosted CI also checks local Markdown links, exercises the message action on a synthetic commit, previews repository labels with a read-only token and tests a fictional Worker with and without its build output.

## Find your way around

| Location | Purpose |
| --- | --- |
| [.github/workflows](.github/workflows/) | Repository CI and reusable workflows called as whole jobs |
| [actions](actions/) | Composite actions that run as steps inside the calling job |
| [config](config/) | Reviewed shared configuration and tool digests |
| [examples](examples/) | Synthetic examples for callers |
| [scripts](scripts/) | Local and CI entry points |
| [tests](tests/) | Regression checks and isolated fixtures |

## Calling a shared workflow

A reusable workflow declares `workflow_call`. Reference it under `jobs.<id>.uses`. A composite action goes under `steps[].uses` and shares the job’s workspace and permissions. Each component should document inputs, outputs, secrets, required permissions and supported runners before release.

The following is a **fictional example**. Replace both the path and all-zero SHA with a published workflow and a reviewed commit. The [complete example](examples/caller.yml) is checked for syntax only.

```yaml
permissions: {}
jobs:
  checks:
    permissions:
      contents: read
    uses: example-owner/automation/.github/workflows/check.yml@0000000000000000000000000000000000000000
```

See [how to contribute to shared automation](docs/contributing.md), [security](SECURITY.md), [workflow review](docs/security.md) and [release conventions](docs/releases.md).
