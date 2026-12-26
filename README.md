# Shared GitHub automation

Reusable automation for GitHub Actions. Projects choose the components they need and keep control of triggers, credentials and deployment policy.

**Current status** — This repository has a working validation suite. There are no released workflows or actions for callers yet.

## Check a change locally

From a clean checkout, run

```sh
./scripts/check.sh
```

Use Linux or macOS on x86-64 or ARM64 with Bash, Git, curl, tar, awk, grep and either sha256sum or shasum. The script downloads pinned actionlint and ShellCheck releases into a temporary directory, verifies their [SHA-256 digests](config/linters.sha256) before extraction and cleans up on exit. It needs network access to GitHub releases and no credentials.

The same command runs on pull requests, pushes to main and manual dispatch. It checks workflows, embedded shell, example callers and standalone shell scripts, then exercises positive and negative test cases.

## Find your way around

| Location | Purpose |
| --- | --- |
| [.github/workflows](.github/workflows/) | Repository CI and future workflows called as whole jobs |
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
