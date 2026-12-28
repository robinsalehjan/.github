# Select Xcode

Use this optional step on GitHub-hosted `macos-15` with Python 3.9+ and
preinstalled Xcode applications. No checkout, network, credentials or
repository permissions are required. See the [example](../../examples/macos-tools.yml).

Empty `version` preserves the runner's active developer directory. An explicit
version such as `16.4` must match the output of `xcodebuild -version`.
The action tries the matching bundle name first, then installed Xcode bundles
under `/Applications` in name order. It fails if no exact match is installed.
Check the runner image inventory when choosing a version.

Set `check-metal` to `"true"` for a temporary Metal compile probe. The default
is `"false"`. A requested but unavailable compiler fails before changing the
environment. There is no component download. The verified `version` and
`developer-dir` are step outputs. Later steps receive `DEVELOPER_DIR`.
No system-wide selection, scheme, signing or destination is changed.
Remove the step to return to the runner default in a new job.
