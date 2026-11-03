# managed-airflow Specification

## Purpose
Emulates Managed Service for Apache Airflow (Composer) environments as Cloud de Confiance
offers them: Gen 3 images, the Large size and high resilience only.

## Requirements

### Requirement: Airflow environments are emulated
The emulator SHALL serve Composer v1 environments under `projects/<p>/locations/<l>/environments`: create, get, list, patch and delete. Mutations SHALL return a long-running operation that is already done. An environment SHALL read back with its config as sent, state `RUNNING`, and an Airflow URI. No Airflow SHALL run.

#### Scenario: Environment round trip
- **WHEN** a client creates an environment with image `composer-3-airflow-2.11.1-build.22`, size `ENVIRONMENT_SIZE_LARGE` and `HIGH_RESILIENCE`
- **THEN** the operation is done, and `GET` returns state `RUNNING` with the same software and workloads config

### Requirement: Only Composer 3 images exist
The emulator SHALL refuse, with the `composer-version` rule, an `imageVersion` that does not start with `composer-3-`.

#### Scenario: Composer 2 image
- **WHEN** an environment is created with `imageVersion: composer-2.9.7-airflow-2.9.3`
- **THEN** the request fails with rule `composer-version`

### Requirement: Only the Large size exists
The emulator SHALL refuse, with the `composer-size` rule, an `environmentSize` other than `ENVIRONMENT_SIZE_LARGE`. An unset size SHALL read back as `ENVIRONMENT_SIZE_LARGE`.

#### Scenario: Small environment
- **WHEN** an environment is created with `environmentSize: ENVIRONMENT_SIZE_SMALL`
- **THEN** the request fails with rule `composer-size`

### Requirement: Only high resilience exists
The emulator SHALL refuse, with the `composer-resilience` rule, a `resilienceMode` other than `HIGH_RESILIENCE`, on create and on patch. An unset mode SHALL read back as `HIGH_RESILIENCE`.

#### Scenario: Standard resilience
- **WHEN** an environment is created with `resilienceMode: STANDARD_RESILIENCE`
- **THEN** the request fails with rule `composer-resilience`

### Requirement: Environments live in the S3NS region
The emulator SHALL apply `single-region` to an environment's location and `project-prefix` to its project.

#### Scenario: Other region
- **WHEN** an environment is created under `locations/europe-west1`
- **THEN** the request fails with rule `single-region`
