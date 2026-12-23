# ReleaseParity roadmap

## Alpha acceptance

- [x] Compare local gzip bytes, tar streams and npm file contents with mode bits.
- [x] Return machine-readable differences and policy exits. Support separate SHA-256 pins.
- [x] Exercise changed bytes, changed permissions, gzip metadata, reordered members, invalid inputs, size limits and duplicate paths.

## Next milestone

1. Compare the GitHub and npm artifacts for the next SunsetScan and ClaimGuard releases. Preserve the exact downloaded hashes and policy result with the release record.
2. Exercise more packers and platforms. Record rejected archive shapes before broadening the regular-file policy. Add a failing fixture for every supported exception.
3. Add an optional Markdown summary for release notes if maintainers request it. Keep the JSON path lists and nonzero policy failures stable.

## Release decision

Keep this as a single-file helper while the two projects refine their release checks. If an independent maintainer wants the report on every release, evaluate a versioned distribution with a documented JSON schema. Require offline tests on supported Python versions and replay of the pinned pair before tagging. Revert to the last verified script and policy if comparison semantics change.
