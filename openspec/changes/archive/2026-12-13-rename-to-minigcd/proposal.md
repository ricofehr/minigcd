# Proposal

## Why

The project was named after one operator, S3NS, while what it emulates is Google Cloud as a
partner-operated sovereign universe delivers it. The GitHub repository is now `ricofehr/minigcd`
and public; the package, CLI, image, environment variables and documentation still say
`minis3ns`, so every install command, import and link points at the old name.

## What Changes

- **BREAKING** Python distribution and import package `minis3ns` → `minigcd` (the directory moves
  with `git mv`, every import follows).
- **BREAKING** Console script `minis3ns` → `minigcd` (`minigcd serve`, `minigcd catalog`,
  `minigcd tf-provider`, …). `s3nslocal` keeps its name: it names the S3NS universe it targets,
  not the product.
- **BREAKING** Environment variables `MINIS3NS_*` → `MINIGCD_*` (`HOST`, `PORT`, `GRPC_PORT`,
  `PARITY`, `PERSIST`, `STATE_DIR`, `TRANSPARENT`, `LOG_LEVEL`). Clean break, no deprecated
  aliases: the only known consumer (`infra-modules`) moves in lockstep.
- **BREAKING** Emulator control plane `/_minis3ns/*` → `/_minigcd/*` (health, reset, catalog,
  routes, seed); default state directory `.minis3ns` → `.minigcd`.
- Emulator-made identifiers that carried the product name now carry `minigcd`: the fake service
  account key marker, API key prefix, emulated Cloud SQL / GKE certificate text, the KMS key
  derivation seed, the resumable-upload staging prefix, the TLS file names and the local CA's
  name, the local access token, the token prefixes (`minigcd.`, `minigcd.sts.`,
  `minigcd.oauth2.`; old `minis3ns.` tokens introspect as inactive), the guardrail error
  `@type` (`minigcd.ParityViolation`) and domain (`minigcd.parity`), the `MINIGCD_ENDPOINT`
  line of `minigcd env`, the `/etc/hosts` marker, logger names and the default demo project
  `s3ns:minigcd-demo`. The emulated Google APIs (paths, resource names, `s3nsapis.fr` domains,
  guardrail rule names) do not change.
- Container image `minis3ns` → `minigcd` (Dockerfile, `docker-compose.yml`, CI), project URLs
  → `github.com/ricofehr/minigcd`, Terraform variable `minis3ns_endpoint` → `minigcd_endpoint` in
  the examples and the OpenTofu fixture.
- README, `documentation/`, `examples/`, tests, `CLAUDE.md`, agent and skill text say `minigcd`;
  the README explains the name, that S3NS Cloud de Confiance is the universe it emulates, and
  how to move from the old names. `.gitignore` keeps ignoring a leftover `.minis3ns/` state
  directory, since it can hold a trusted local CA's private key.
  Archived OpenSpec changes stay as written.

## Capabilities

### New Capabilities
- `product-identity`: the names under which the emulator is installed, run, configured and
  probed (package, console scripts, environment variables, control-plane prefix, image).

### Modified Capabilities
- `secret-manager`: the Terraform-provider scenario runs `minigcd tf-provider`.
- `service-catalog`: the catalog and Terraform-provider scenarios run `minigcd catalog` /
  `minigcd tf-provider`.
- `supported-toolchain`: the image health check probes `/_minigcd/health`.

## Impact

- Code: the whole `minis3ns/` package (renamed), `pyproject.toml`, `Dockerfile`,
  `docker-compose.yml`, `.github/workflows/ci.yml`, `.gitignore`, tests, examples, docs, agent files.
- Users: reinstall (`pip install -e .`), switch the command, the env vars and any
  `/_minis3ns/*` probe. Persisted state from `.minis3ns/` is not migrated; KMS key material
  derived under the old seed differs, so persisted ciphertexts from before the rename don't
  decrypt.
- Downstream: `infra-modules` pins this branch and updates its env vars, CLI calls and
  `minis3ns_endpoint` in the same window.
