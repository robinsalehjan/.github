# Default issue and pull request templates

These files take effect when they reach the default branch of the public
`.github` repository. A release tag or workflow installation is unnecessary.
GitHub can use them for repositories owned by the account, including private
repositories. Nothing is copied into a project’s working tree.

## What contributors see

The [issue chooser](../.github/ISSUE_TEMPLATE/) offers three short forms.
Use **Bug report** for a reproducible problem, **Feature request** for a new
capability and **Improvement** to change existing behavior. Each form asks for
two answers and offers one optional field. Projects can keep their own labels
and assignees. Blank issues remain available where the repository allows them.

The [pull request template](../.github/PULL_REQUEST_TEMPLATE.md) has two
headings. **Summary** explains what changed and why. Include compatibility,
migration or rollout details only when relevant. **Verification** describes
the checks, results and any remaining gaps. For a UI change, a short note
about the flow and device or viewport is enough. Add a redacted screenshot
or clip only when useful and allowed by the project. The template runs no
checks and grants no permissions.

Report vulnerabilities privately through the affected project’s security
policy. See the [security guidance](../SECURITY.md) for alternatives when the
private report button is unavailable.

## Local overrides

| Project choice | Effect |
| --- | --- |
| No local issue templates or configuration | GitHub can offer the shared forms. |
| A valid local form or configuration in `.github/ISSUE_TEMPLATE/` | The local directory replaces the entire shared set, including its configuration. Include every form the project needs. |
| A local `.github/PULL_REQUEST_TEMPLATE.md` | GitHub uses that project’s PR text. A short local prompt can keep the description unstructured. |
| Only one kind of template is local | The other kind can still inherit the account default. |

For a single PR template, GitHub checks the project’s `.github/` directory,
repository root and `docs/` in that order before falling back to the account
default. Local files must be on the project’s default branch. Removing an
override can restore the defaults.

Keep any text that project automation reads in the local template. Check
that an untouched template does not trigger automation and that a populated
example still works before changing a required line or its formatting.

## Verify a change

1. Review the impact on repositories without overrides before merging.
   Keep every example fictional and omit project names, credentials and links
   to private resources.
2. Validate each YAML file against the [issue form schema](https://www.schemastore.org/github-issue-forms.json).
   Check for distinct form names and field IDs, clear labels and private
   reporting guidance. Preview the PR Markdown with example answers.
3. Once the files are on the default branch, open **New issue** and the PR
   composer in a sample repository without overrides. Check the three forms,
   required fields and editable PR text without submitting anything.
4. Repeat with local overrides. Verify local forms replace the shared list and
   the local PR text appears once. Check a repository with just a PR override
   to confirm that the issue forms remain available independently.

See [GitHub’s default community health file rules](https://docs.github.com/en/communities/setting-up-your-project-for-healthy-contributions/creating-a-default-community-health-file)
for visibility and precedence.
