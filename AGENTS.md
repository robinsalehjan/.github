# Working on shared automation

- Read CONTRIBUTING.md, docs/contributing.md and docs/security.md before editing. Check docs/releases.md before changing an interface, version pin or dependency.
- Keep published files, history, issues and PR descriptions generic. Use synthetic fixtures. Never copy consumer names, private paths, source, tokens or raw logs.
- For interface changes, describe inputs, outputs, defaults, permissions, secrets, supported runners and migration impact. Add a focused example and test both the happy path and refusal or failure behavior.
- Keep workflows in .github/workflows and composite actions in actions. Pin external actions to reviewed full commit SHAs. Keep privileged jobs separate from pull request validation.
- Run ./scripts/check.sh and git diff --check before proposing changes. Use git diff --cached --check for staged files. Report any untested platform or permission boundary.
- Review the exact staged content and commit identity before publication. Keep account-wide template or policy changes explicit in the review.
