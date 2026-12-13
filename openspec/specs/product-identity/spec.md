# product-identity Specification

## Purpose
Fixes the names under which the emulator is installed, run, configured and probed, so users,
CI and downstream repositories can rely on one stable product name: `minigcd`.

## Requirements

### Requirement: The product is distributed and imported as minigcd
The Python distribution and its import package SHALL be named `minigcd`. The project URLs SHALL point at `https://github.com/ricofehr/minigcd`.

#### Scenario: Install and import
- **WHEN** `pip install -e .` runs in a checkout
- **THEN** `pip show minigcd` reports the package and `python -c "import minigcd"` succeeds

### Requirement: The command-line entry points
The package SHALL install a `minigcd` console script exposing the emulator's subcommands (`serve`, `catalog`, `tf-provider`, and the other generators), and an `s3nslocal` console script that runs a command against the emulator's S3NS universe. No `minis3ns` console script SHALL be installed.

#### Scenario: Server help
- **WHEN** `minigcd --help` is run after installation
- **THEN** it exits 0 and its usage names the `minigcd` program

#### Scenario: Universe wrapper unchanged
- **WHEN** `s3nslocal --help` is run
- **THEN** it exits 0 and prints its usage

### Requirement: Runtime settings use the MINIGCD_ prefix
The server SHALL read its settings from `MINIGCD_HOST`, `MINIGCD_PORT`, `MINIGCD_GRPC_PORT`, `MINIGCD_PARITY`, `MINIGCD_PERSIST`, `MINIGCD_STATE_DIR`, `MINIGCD_TRANSPARENT` and `MINIGCD_LOG_LEVEL`. The default state directory SHALL be `.minigcd`. Variables with the former `MINIS3NS_` prefix SHALL have no effect.

#### Scenario: Port from the environment
- **WHEN** `MINIGCD_PORT=4700` is set and the settings are loaded
- **THEN** the server port is 4700

#### Scenario: Former prefix ignored
- **WHEN** only `MINIS3NS_PORT=4700` is set and the settings are loaded
- **THEN** the server port is the default 4599

### Requirement: The control plane lives under /_minigcd
The emulator's own control endpoints (health, reset, catalog, routes, seed) SHALL be served under the `/_minigcd/` prefix. The former `/_minis3ns/` prefix SHALL NOT be served by the control plane.

#### Scenario: Health probe
- **WHEN** a client sends `GET /_minigcd/health`
- **THEN** the response is 200

#### Scenario: Former prefix
- **WHEN** a client sends `GET /_minis3ns/health`
- **THEN** the control plane does not answer it with a health report

### Requirement: The container image is named minigcd
The repository's container build, compose file and CI SHALL name the image `minigcd`, and the image entrypoint SHALL run `minigcd serve`.

#### Scenario: Compose service
- **WHEN** `docker compose up` runs from the repository root
- **THEN** it builds and starts the `minigcd` service from image `minigcd:local`
