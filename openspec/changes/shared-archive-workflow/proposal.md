## Why

`openspec-archive.yml` becomes a verbatim copy of the shared workflow again, which now runs on
the cluster's self-hosted runners. The shared copy installs the pinned OpenSpec CLI with
`npm install`, so the repository's own lockfile for it (`.github/openspec-cli/`) and its
Dependabot entry no longer serve anything.

## What Changes

- `.github/workflows/openspec-archive.yml` is the shared workflow, copied verbatim.
- `release.yml` and `release-notes.yml` are synced to the shared copies too: all three run on the
  cluster's self-hosted runners (`runs-on: yakir`) and install a pinned, checksum-verified `gh`;
  `.github/actionlint.yaml` declares the runner label.
- `.github/openspec-cli/` and Dependabot's `npm` entry are removed.
- The Dependabot coverage scenario no longer lists an `npm` manifest.

## Capabilities

### Modified Capabilities

- `agent-tooling`: the manifest coverage scenario drops the npm manifest.

## Impact

Branch: `ci/release-on-merge`. Accepted trade-off: the CLI's own dependencies are no longer
pinned by a lockfile in this repository, and the CLI now has network access; the archive job runs the CLI as an unprivileged user
on a copy of `openspec/`, and the publish job checks every commit of its patch.
