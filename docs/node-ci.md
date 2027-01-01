# Node.js package checks

Use [individual steps](../examples/node-steps.yml) to keep a custom build, check
name, order, timeout or test matrix. Replace the fictional references with full
reviewed commit SHAs. These are additive interfaces. Existing jobs and label
automation require no migration. Restore the old steps to roll back.

## Runner and trust boundary

Use a fresh GitHub-hosted Ubuntu 24.04 runner with Bash and Python 3.10+.
Check out the revision first with persisted credentials disabled. Grant only
`contents: read` for checkout. These actions require no supplied secrets, produce
no public outputs or artifacts and fail the step on error. The setup action
can use the built-in job token to obtain Node.js releases.

Run only in unprivileged jobs, including for pull requests. Never inherit secrets,
supply registry or deployment credentials, or reuse a privileged runner.
Dependency lifecycle scripts, package scripts, registry settings, the local CLI
and Worker build hooks are controlled by the checkout. They can execute code,
access the network and write logs. Review them before use. A dry run constrains
the Wrangler command and does not sandbox arbitrary project code.

All three actions accept `working-directory` (default `.`). Select a standalone
package with its own `package.json` and `package-lock.json`. A nested package
that shares a parent lockfile needs a different install strategy. Use literal
checkout-relative paths with letters, digits, dots, underscores, slashes, plus,
hyphen or @. Symlinks, traversal, globs and competing npm shrinkwrap files fail.

## Install with actions/setup-node

- Specify exactly one of `node-version` (for example `"24"`) and
  `node-version-file` (a checkout-relative plain text file such as `.nvmrc`).
  Both default to empty. Use a major, major.minor or complete version, optionally
  prefixed by `v`. Aliases and ranges are unsupported.
- `cache` defaults to `"false"`, including when the package declares npm.
  Set it to `"true"` to use upstream setup-node's npm download cache keyed
  by all selected lockfiles. Never store secrets there.
- By default the action runs `npm ci --no-audit --no-fund`. This removes existing
  `node_modules`, installs locked dependencies and runs normal lifecycle hooks.
  A missing lock or mismatch fails. Downloads can contact package registries.
  Automatic auditing during installation is disabled. Choose auditing separately.

### Several packages or a deferred install

The [multi-package example](../examples/node-packages.yml) uses two optional
inputs on the setup action. Existing callers keep the single-package install.
The reusable workflow and the audit and Worker steps still select one package.

- `additional-directories` defaults to empty. List one independent package
  per line relative to the checkout, alongside the primary `working-directory`.
  Each directory must be distinct and meet the same manifest and lockfile
  checks, even when caching or installation is disabled. Avoid blank lines.
  For npm workspaces sharing a lockfile, select just the root package.
- `install` defaults to `"true"`. Setup validates every selection before the
  first install, then installs the primary package and each additional
  package in order. The first failure stops later installs.
- Set `install: "false"` to select Node.js and optionally restore the combined
  npm download cache without running npm ci. The caller owns all later install
  steps and their conditions. This mode still checks that the files exist.
  Only an install verifies that the lockfiles match their manifests.

No additional outputs, permissions or secrets are needed. Remove both inputs
to return to the original behavior.

## Check advisories with actions/audit-npm

Use npm with a modern lockfile (tested with Node 24 and npm 11).
`enabled` defaults to `"false"`. Set it to `"true"` only if the registry may
receive dependency metadata. npm sends package names and versions to the
configured registry. A fallback audit can include the dependency tree, Node
and npm versions, platform and architecture. Review registry and proxy settings
before opting in, especially for private packages.

`severity` defaults to `high`. Choose `low`, `moderate`, `high` or `critical` as
the lowest blocking level. `omit-dev` defaults to `"false"` and includes
development dependencies. Set it to `"true"` to omit them. The action reports
only severity counts. Findings at or above the threshold, registry failures,
timeouts or unreadable responses fail the check. Inspect details locally with
`npm audit` in a trusted checkout. No fixes are applied.

## Bundle with actions/check-worker

Install Wrangler 4 locally in the selected package and commit its version 2 or 3
npm lockfile. Run setup first. If the Worker needs generated files, build them
before this step. Keep configuration, environment selection, routes and any
deployment jobs in the calling project. Use local steps for custom CLI flags.

The action compares installed and locked Wrangler versions and runs the local
entry point with fixed `deploy --dry-run --outdir` arguments. It accepts only
the package directory. No runtime download of Wrangler, extra flags, raw CLI
logs or bundle uploads are enabled. The temporary home, log and output are
removed on normal completion or failure. For errors, reproduce the dry run
locally and inspect the config and build output there.

## Call the reusable workflow

The [complete job example](../examples/node-ci.yml) calls
[Node.js CI](../.github/workflows/node-ci.yml). Choose triggers, branches and
concurrency in the caller. Grant the calling job only `contents: read` and pass
no secrets. The validation job has a 15-minute timeout on Ubuntu 24.04, checks
out the caller without persisted credentials and uses immutable references to
the published actions. Review those pins whenever updating the workflow.
There are no declared secrets, outputs or command inputs.

| Input | Type and default | Behavior |
| --- | --- | --- |
| `node-version`, `node-version-file` | Strings, empty | Choose exactly one as described above. |
| `working-directory` | String, `.` | Select the same package for every step. |
| `cache` | Boolean, false | Cache npm downloads. |
| `audit` | Boolean, false | Opt in to registry disclosure before scripts run. |
| `audit-severity` | String, `high` | Select the lowest blocking severity. |
| `omit-dev` | Boolean, false | Omit development dependencies during audit only. |
| `lint`, `build`, `test` | Booleans, false | Run the corresponding npm scripts in this order. |
| `worker` | Boolean, false | Check the Worker bundle last. |

An unchecked script appears as skipped. An enabled script must exist and
succeed, even if npm normally ignores missing scripts. For example, setting
`lint: true` on a package without a lint script fails at **Lint**. Add the
script or remove the switch. Later steps skip after a failure. Check required
status names before migrating an existing job to a reusable workflow.

Hosted CI runs the combined job on a [synthetic package](../tests/fixtures/worker/).
It checks the individual actions separately, including a missing Worker entry
point and missing or failing npm scripts. The registry audit is simulated
offline in the unit tests. To test npm script failures locally with Node 24,
run `bash tests/npm-scripts.sh`.
