# cloud-quotas Specification

## Purpose
Emulates Cloud Quotas quota preferences as Cloud de Confiance exposes them, keeping their
region and zone dimensions inside the single S3NS region.

## Requirements

### Requirement: Quota preferences are emulated
The emulator SHALL serve Cloud Quotas v1 quota preferences under `projects/<p>/locations/global/quotaPreferences` (and the folder and organization equivalents): create, get, list and patch. A preference SHALL read back with its service, quota id, dimensions, preferred value, justification and contact email, and a `grantedValue` equal to the preferred value.

#### Scenario: Preference round trip
- **WHEN** a client creates preference `cpus` for `CPUS-per-project-region` with `preferredValue: 64` and dimension `region: u-france-east1`
- **THEN** `GET` returns the same fields and `grantedValue: 64`

### Requirement: Quota dimensions stay in the S3NS region
The emulator SHALL apply `single-region` to the `region` and `zone` dimensions of a quota preference, and `project-prefix` to its project. No other Cloud Quotas rule SHALL apply: an increase needs an S3NS support ticket, which the API cannot express.

#### Scenario: Other region dimension
- **WHEN** a preference sets dimension `region: europe-west9`
- **THEN** the request fails with rule `single-region`

#### Scenario: Zone dimension in the S3NS region
- **WHEN** a preference sets dimension `zone: u-france-east1-b`
- **THEN** the preference is created
