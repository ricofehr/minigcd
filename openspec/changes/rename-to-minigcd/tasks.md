# Tasks

## 1. Package and entry points

- [x] 1.1 `git mv minis3ns minigcd` and rewrite every import, `__init__` docstring and module reference; verify `git status` shows renames and `python -c "import minigcd"` works
- [x] 1.2 Update `pyproject.toml` (name, URLs, console script `minigcd`, `s3nslocal` target, wheel package, pytest filterwarnings, coverage source); verify `pip install -e ".[dev,grpc,conformance]"` and `minigcd --help` exit 0 and no `minis3ns` script is installed
- [x] 1.3 Rename the settings to `MINIGCD_*` and the default state dir to `.minigcd`; add tests that `MINIGCD_PORT` is read and `MINIS3NS_PORT` is ignored; verify with pytest

## 2. Control plane and emulator identifiers

- [x] 2.1 Move the control plane to `/_minigcd/*` (gateway, CLI health check, Dockerfile health check, CI probes) and add a test that `/_minis3ns/health` is no longer a health endpoint; verify with pytest
- [x] 2.2 Rename the emulator-made identifiers (IAM key marker, API key prefix, Cloud SQL / GKE certificate text, KMS seed, upload staging prefix, TLS file names, local access token); verify the existing tests that assert them pass with the new values

## 3. Image, CI and IaC fixtures

- [x] 3.1 Rename the image and service in `Dockerfile`, `docker-compose.yml` and `.github/workflows/ci.yml`, and the `.gitignore` entries; verify `docker compose config` parses (or YAML-lint it) and the CI job names the `minigcd` image
- [x] 3.2 Rename `minis3ns_endpoint` → `minigcd_endpoint` and prose in `tests/tofu/` and `examples/` (incl. `examples/run.sh`); verify `tofu fmt -check -recursive` and `shellcheck examples/run.sh`

## 4. Documentation, agent files and specs

- [x] 4.1 Rewrite README (title, install/run commands, env vars, control plane, an explanation of the name and of S3NS as the emulated universe) and `documentation/`; verify `tests/test_documentation.py` passes
- [x] 4.2 Update `CLAUDE.md`, `.agents/`, `.claude/agents/`, `.opencode/agents/`, `.agents/skills/post-impl-check`, the in-flight `agentic-baseline-dependabot` change text, and the `supported-toolchain` Purpose line; verify `openspec validate --all` passes
- [x] 4.3 Run `grep -rniI minis3ns` outside `.git` and `openspec/changes/archive/`; verify the only hits are the intentional ones: the README's former-name and migration notes, the `.minis3ns/` line in `.gitignore`, the "former prefix" tests, and the four scenarios in `openspec/specs/` that the delta specs replace at archive time

## 5. Integration

- [x] 5.1 Run the full unit suite with coverage and the conformance suite (`pytest -m conformance`); verify both green
- [x] 5.2 Run `black --check`, `isort --check`, `flake8`; verify clean

## Workflow follow-up

- CI's `docker` job builds and health-checks the renamed image (no Docker on the development host).
- The change is archived after the PR merges.
