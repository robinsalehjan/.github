# Contributing

Start with a short explanation of the problem, a minimal reproduction using fictional data and the expected result. For security concerns, follow the project’s security policy and keep sensitive details out of public discussions.

Keep changes small enough to review. Describe compatibility, tests and any extra permissions or network access. Use synthetic examples throughout the change, including commit messages, tests and pull request descriptions. Omit consumer identifiers, source excerpts, credentials and raw logs.

## Changes to the shared automation repository

1. Start a topic branch from the current default branch.
2. For a new interface or a behavior change, propose the inputs, defaults, outputs, supported runners, failure behavior and migration path. Explain each permission.
3. Update examples alongside the implementation. Include at least one passing case and a failure case that checks the intended error.
4. Run `./scripts/check.sh` from the repository root and inspect the diff with `git diff --check` and `git diff --cached --check`.
5. Open a pull request describing what changed and what you tested. Ask for review of any new privilege, dependency or public interface. Flag edits to default community files that other repositories may inherit.

### Small practice change

In a disposable checkout, edit `tests/fixtures/valid.yml` to pass a second quoted value to `printf`. Run `./scripts/check.sh`. Then remove the quotes around `$RUNNER_OS` and run the checks again. Expect a ShellCheck diagnostic for word splitting. Restore the quotes and verify the checks pass before submitting.

Read `docs/security.md` for the review checklist and `docs/releases.md` for compatibility and dependency updates.
