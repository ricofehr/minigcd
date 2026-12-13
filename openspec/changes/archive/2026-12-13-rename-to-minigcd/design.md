# Design

## Context

`minis3ns` appears in ~120 files: the package directory and its imports, the console script,
eight environment variables, the `/_minis3ns/*` control plane, a handful of emulator-made
identifiers, the image name in the Dockerfile / compose / CI, the Terraform variable
`minis3ns_endpoint` in the examples and the OpenTofu fixture, and the prose everywhere. The
emulated universe is still S3NS Cloud de Confiance: `s3nsapis.fr`, the `s3ns:` project prefix,
the `S3nsUnsupported` error and the guardrails all describe that universe, not the product.

## Goals / Non-Goals

**Goals:**
- One product name, `minigcd`, everywhere outside `openspec/changes/archive/`.
- Keep `git log --follow` working across the package move.
- Leave the emulated Google APIs byte-for-byte unchanged.

**Non-Goals:**
- Renaming S3NS-universe identifiers (`s3nslocal`, `S3NS` constants, `S3nsUnsupported`,
  `s3nsapis.fr`, `s3ns:` prefix, test names like `test_*_s3ns_*`): they name the cloud being
  emulated.
- Migrating a persisted `.minis3ns/` state directory.
- Making the emulator multi-universe.

## Decisions

- **Clean break, no aliases.** The old `MINIS3NS_*` variables, the `minis3ns` command and the
  `/_minis3ns/*` prefix go away in one step. Aliases would mean a second settings code path and
  a deprecation to remove later, for a single known consumer (`infra-modules`) that changes in
  lockstep and pins this branch's head until it merges. Alternative considered: read
  `MINIGCD_*` then fall back to `MINIS3NS_*` with a warning — rejected (KISS, nobody to serve).
- **`git mv minis3ns minigcd`, then a mechanical replace** of `minis3ns` → `minigcd` and
  `MINIS3NS` → `MINIGCD` in tracked files outside the archive, followed by a review of every
  hit for prose that needs rewording (e.g. sentences that relied on the name to say "S3NS").
  The replace is case-preserving and scoped to the product token, so `s3ns`, `S3NS` and
  `s3nsapis` are untouched by construction.
- **Emulator-made identifiers follow the product name** (`MINIGCD-EMULATOR-KEY`, API key
  prefix `MINIGCD-`, `minigcd-emulated-…` certificate text, `minigcd-kms-` derivation seed,
  `__minigcd_uploads__/`, `minigcd-ca.crt` / `minigcd-server.*`, access token `minigcd-local`).
  They are emulator artefacts, not part of any Google API, so renaming them changes no
  emulated wire behaviour.
- **The Purpose line of `supported-toolchain`** names the product; Purpose can't be changed
  through a delta, so that one line is edited in the main spec directly. Every requirement
  change goes through the deltas in this change.
- **The in-flight `agentic-baseline-dependabot` change** (base PR) refers to paths under
  `minis3ns/`; its text is updated in this stacked branch so it stays accurate after the rename.

## Risks / Trade-offs

- [A downstream script still sets `MINIS3NS_PORT`] → it silently gets the default port; the
  README states the break, and `infra-modules` is updated in the same window.
- [Persisted symmetric KMS ciphertexts from before the rename no longer decrypt, because the
  derivation seed changed] → persisted state lives in the old `.minis3ns/` directory, which the
  renamed server no longer reads by default; emulated state is disposable.
- [The old GitHub URL keeps working through GitHub's redirect, hiding stale links] → the
  grep gate below catches every stale `minis3ns` in the tree.
- [No Docker on the development host] → the image build is checked by the CI `docker` job.

## Migration Plan

1. `pip install -e ".[dev,grpc,conformance]"` again (the distribution name changed).
2. Replace `minis3ns` with `minigcd` in commands, `MINIS3NS_` with `MINIGCD_` in environments,
   `/_minis3ns/` with `/_minigcd/` in probes, `minis3ns_endpoint` with `minigcd_endpoint` in
   Terraform, and the image name.
3. Rollback: revert the commit; nothing outside the repository holds state under the new name.
