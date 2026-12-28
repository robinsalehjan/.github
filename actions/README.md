# Composite actions

Place each action in its own directory with an `action.yml`, a README and tests. Reference the directory from a job step. Use a reusable workflow instead when a component must own a job, runner or permission boundary.

Document the action’s inputs, outputs, runtime requirements, filesystem changes and network access. Resolve bundled files relative to `GITHUB_ACTION_PATH`. Resolve caller files relative to the checkout and verify that paths stay within its boundaries.

[Validate a version](validate-version/), [prepare a changelog](changelog/) or use the [release workflow](../.github/workflows/release.yml) for a read-only tag check and optional [creation step](github-release/).

**[Sync managed labels](sync-labels/)** previews and optionally applies managed label definitions. See the [review checklist](../docs/security.md) before introducing one.

[Check Markdown and links](check-markdown/) validates tracked documentation and local references. [Check messages](check-message/) validates a selected PR title or commit subject.

[OpenWiki automation](../docs/openwiki.md) combines [setup](setup-openwiki/), [generation](refresh-wiki/), [path validation](check-wiki-changes/), [Mermaid parsing](check-mermaid/) and [draft publication](publish-wiki/).

On macOS, [install formulae](setup-homebrew/), [select Xcode](select-xcode/) or [set up Swift command-line tools](setup-swift-tools/). Each step can run independently.
