# Reviewing shared automation

A reusable workflow runs in the caller’s context. A step can access the job token even if the caller never supplies a secret explicitly. Scope permissions before adding steps.

## Trust boundaries

- Start with `permissions: {}` and grant individual permissions at the job level. A checkout usually needs only `contents: read`. Set `persist-credentials: false` unless subsequent authenticated Git operations are essential.
- Use `pull_request` for untrusted checks. Keep deployment credentials, write tokens and privileged runners out of these jobs. Never combine a privileged event with execution of a pull request checkout.
- Isolate publication in a separate trusted job. Verify the triggering revision and intended destination. Pass individual secrets to the smallest possible scope and avoid `secrets: inherit`.
- Pin external actions and reusable workflows to reviewed 40-character commit SHAs. Inspect transitive calls. Verify downloaded tools against a digest stored in reviewed source.
- Keep runner state, provider selection, deployment destinations and any credentials under caller control.

## Handling untrusted input

Unsafe pattern for review only. Substitution happens before the shell parses the command.

```yaml
- run: echo "${{ github.event.pull_request.title }}"
```

Instead, pass the value through the environment and treat it as data. This example checks length without printing the title.

```yaml
- name: Check title length
  shell: bash
  env:
    TITLE: ${{ github.event.pull_request.title }}
  run: |
    if (( ${#TITLE} > 100 )); then
      echo 'Title exceeds 100 characters' >&2
      exit 1
    fi
```

Validate paths, option values and destinations before use. Quote expansions and use fixed commands. Never evaluate caller-supplied shell fragments.

## Review checklist

- [ ] Each permission and secret has a documented reason. Pull request validation works without user-provided credentials.
- [ ] Logs and summaries contain only the necessary diagnostics. Avoid environment dumps, full event payloads, private URLs and tracing sensitive commands.
- [ ] Artifact uploads use explicit paths and short retention. Exclude credentials, working copies and raw logs. Validate provenance and contents before consuming artifacts in trusted jobs.
- [ ] Cache only replaceable dependencies. Separate trust levels, include runtime and lockfile state in keys and avoid restoring untrusted executables in privileged jobs.
- [ ] Changes to downloads, runners, token scope and dependency pins have been independently reviewed. Fixtures contain only fictional data.

See [GitHub’s secure use reference](https://docs.github.com/en/actions/reference/security/secure-use) and the [reporting policy](../SECURITY.md).
