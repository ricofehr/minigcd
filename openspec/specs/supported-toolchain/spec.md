# supported-toolchain Specification

## Purpose
Defines the Python runtimes, dependency floors and Terraform provider versions minis3ns is built
and verified against, so users know what they can install it with.

## Requirements

### Requirement: Supported Python runtimes
The project SHALL support Python 3.12 through 3.15. CI SHALL run the unit and conformance suites on each of those versions, and the package classifiers SHALL list each one.

#### Scenario: CI matrix
- **WHEN** CI runs on a pull request
- **THEN** the `test` and `conformance` jobs run on 3.12, 3.13, 3.14 and 3.15 and pass

### Requirement: Container image runtime
The published container image SHALL run on the `python:3.14-slim` base and pass its health check.

#### Scenario: Image health
- **WHEN** the image is built and started
- **THEN** `/_minis3ns/health` answers 200

### Requirement: Dependency floors track current releases
Runtime and extra dependency floors SHALL be at least the latest release available when the change lands, including duckdb >= 2.0.

#### Scenario: Fresh install
- **WHEN** `pip install -e ".[dev,grpc,conformance]"` runs on a supported Python
- **THEN** it resolves duckdb 2.x and the full test suite passes

### Requirement: Terraform Google provider 8.x
The OpenTofu test configuration and every example module SHALL require `hashicorp/google ~> 8.0`. Applying them against the emulator SHALL leave a plan with no changes.

#### Scenario: Examples converge on provider 8
- **WHEN** `examples/run.sh small` and `examples/run.sh large` apply against a local emulator
- **THEN** both apply, the follow-up `plan -detailed-exitcode` reports no changes, and destroy succeeds
