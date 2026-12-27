# Check a commit subject or pull request title

Choose the job that matches the project's merge policy in the
[example workflow](../../examples/check-message.yml). Replace each fictional
reference with a reviewed full commit SHA. Both modes are independent.
Adding this action is optional. Remove the step to roll back.

## Inputs

| Input | Default | Behavior |
| --- | --- | --- |
| `source` | Required | `pr-title` reads the pull request event. `commit` reads the first line of the checked-out HEAD commit. |
| `types` | `build,chore,ci,docs,feat,fix,perf,refactor,revert,style,test` | Comma-separated lowercase types, optionally containing digits and hyphens after the first letter. |
| `allow-generated` | `"false"` | In commit mode only, exempt common Git merge and revert subjects. |

For squash merges, use `pr-title` on the ordinary `pull_request` event.
Include `edited` to recheck a renamed PR. No checkout or repository permissions
are needed for that job when using a published action. The action reads the
event file directly. Never put a title in a shell command.

To validate commits, check out the desired revision with `contents: read` and
`persist-credentials: false`. A push checks its tip, not every commit in the
range. For a pull request, explicitly check out `github.event.pull_request.head.sha`
to select its tip instead of GitHub's synthetic merge commit. No project code
needs to run. Use GitHub-hosted Ubuntu 24.04 with Python 3.10+, Bash and Git.
Both modes run locally, require no secrets, write no files and have no outputs.

## Accepted syntax

Use `type: summary`, `type(scope): summary`, `type!: summary` or
`type(scope)!: summary`. A scope must contain text. Add a single space after
the colon and avoid surrounding whitespace. For example, `feat(api)!: rename
the search endpoint` marks a breaking change. Bodies and footers, including
`BREAKING CHANGE`, are allowed and are outside the subject check.

By default generated subjects are checked like any other message. With
`allow-generated: "true"`, these commit subject patterns are exempt.

- `Merge pull request #42 from example/topic`
- `Merge branch 'topic'` or `Merge remote-tracking branch 'origin/topic' into main`
- `Revert "feat: add a filter"`

These patterns match text and cannot verify authorship. They never exempt
PR titles. A malformed subject or configuration fails the step with correction
guidance. The original title and commit message are omitted from diagnostics.
