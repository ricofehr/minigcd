# Design

## Context

minis3ns already has OpenSpec (1.x layout: skill copies under `.claude/skills/` and
`.opencode/skills/`, `/opsx` command files), a `ci.yml` with `lint`, `test`, `conformance`,
`iac` and `image` jobs, and the `openspec-archive.yml` workflow installing a pinned OpenSpec CLI
from `.github/openspec-cli/`. It has no `CLAUDE.md`, no agents and no Dependabot. The baseline
comes from the shared new-repository template, adapted to what is here.

## Decisions

- **Rules.** `CLAUDE.md` is the template's, plus a short `Project` section (layout, the catalog
  as single source of truth, commands, the IaC fixture and examples). The style table keeps only
  Python, Shell and Terraform; the lint contract names the `lint` job of `ci.yml`.
- **Skills.** `openspec init --tools claude,opencode,antigravity --scope project` writes the
  OpenSpec skills to `.agents/skills/` and links them from `.claude/skills/`. OpenSpec 2.x reads
  `.agents/skills/` for opencode and Antigravity and removed the old duplicated copies and the
  `/opsx` command files itself; the skills replace the commands. The chain skills sit next to
  them, linked the same way. `post-impl-check` lists this repo's linters (OpenTofu, not
  Terraform, for fmt) and test suites (`pytest`, conformance, the `tests/tofu/` cycle).
- **Agents.** Rendered with the template renderer in the three formats. `terraform-ic` gains an
  "In this repository" section: OpenTofu, emulator-only configurations, provider pin is a spec
  matter. The hard no-apply rule is unchanged.
- **Settings.** Template permissions plus the languages' rules, `tofu fmt` / `tofu validate` /
  `tflint` allowed, `tofu apply` / `tofu destroy` on ask (the fixture is applied against the
  local emulator, so a deny would block legitimate work).
- **Ignore rules.** Template base and Terraform lines appended; `*.tfvars` is **not** ignored,
  because `examples/*/environments/dev/terraform.tfvars` are committed on purpose.
- **Dependabot.** Watched: `github-actions` (`/`), `pip` (`/`, `pyproject.toml`), `npm`
  (`/.github/openspec-cli`, the CLI pin of the archive workflow), `docker` (`/`, `Dockerfile`).
  Excluded: `terraform` — `tests/tofu/` is a test fixture and `examples/` are example
  configurations; both pin `hashicorp/google ~> 8.0` as part of the `supported-toolchain` spec and
  commit no lock file, so the only update Dependabot could propose is a provider major, which is
  a spec change. `docker-compose` — the compose file only builds the local `Dockerfile`.
  The `Dockerfile` base is pinned by digest (`python:3.14-slim@sha256:…`) and the docker entry
  ignores minor and major `python` updates, so Dependabot refreshes only the digest (base-image
  security rebuilds); moving off `python:3.14-slim` stays a `supported-toolchain` change. Every
  entry has a seven-day `cooldown`, so a just-published release is not proposed at once.
- **Lint.** Python is already linted by `ci.yml`'s `lint` job, so no `lint.yml` is added: a
  second job named `lint` would report a second check with the same name. Shell and Terraform
  steps join the existing job instead, SHA-pinned (`opentofu/setup-opentofu`,
  `terraform-linters/setup-tflint`), with `persist-credentials: false` on that job's checkout,
  and `shellcheck` also covers the extensionless `.claude/scripts/base-ref`. The existing tag-pinned actions of `ci.yml` are left as
  they are; Dependabot's `github-actions` entry keeps them current.
- **Personal-data rule.** `CLAUDE.md` and `security-reviewer` treat RFC 1918 ranges used as
  emulated GCP resource values (subnet and cluster CIDRs) as product data, so the rule does not
  block ordinary emulator work; real machines' and networks' addresses stay forbidden.
- **`examples/run.sh`** gets a `# shellcheck source=` directive so `shellcheck` follows the
  sourced library instead of reporting SC1091.

## Risks

- tflint runs with its default ruleset (no `.tflint.hcl`): low noise, limited depth.
- The committed skills come from OpenSpec 2.x while the archive workflow's CLI pin is 1.14.3; the
  archive workflow only runs `openspec archive`, which both lines support. The 1.x → 2.x bump
  arrives as its own major Dependabot PR. The README states the 2.x prerequisite for local use.
- The archive workflow keeps its `npm ci` from the committed lockfile, which is stricter than the
  template's `npm install`.
