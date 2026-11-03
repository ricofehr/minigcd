# secret-manager Specification

## Purpose
Emulates Secret Manager global and regional secrets and their versions as Cloud de Confiance
offers them, including the replication restriction from the S3NS differences page.

## Requirements

### Requirement: Global and regional secrets are emulated
The emulator SHALL serve Secret Manager v1 secrets under `projects/<p>/secrets` (global) and `projects/<p>/locations/<l>/secrets` (regional): create, get, list, patch and delete, plus getIamPolicy, setIamPolicy and testIamPermissions. Rotation, topics, labels and annotations SHALL read back as sent.

#### Scenario: Global secret round trip
- **WHEN** a client creates secret `api-key` with automatic replication, a rotation period and a Pub/Sub topic
- **THEN** `GET` on the secret returns the same replication, rotation and topics

#### Scenario: Regional secret
- **WHEN** a client creates a secret under `projects/s3ns:demo-project/locations/u-france-east1/secrets`
- **THEN** the secret is created and readable at that name

### Requirement: Regional secrets use the global endpoint
Regional secrets SHALL be reachable on the same endpoint as global ones, because Cloud de Confiance has no regional Secret Manager endpoints. The generated Terraform provider block SHALL set `secret_manager_regional_custom_endpoint` to that endpoint.

#### Scenario: Terraform provider block
- **WHEN** `minis3ns tf-provider` is run
- **THEN** `secret_manager_custom_endpoint` and `secret_manager_regional_custom_endpoint` are both present and point at the same emulated API

### Requirement: Secret versions store and return their payload
The emulator SHALL add versions to a secret, and `versions/<v>:access` SHALL return the payload the version was created with. `latest` SHALL resolve to the most recently created version, whatever its state. Versions SHALL support disable, enable and destroy, and a disabled or destroyed version SHALL refuse access.

#### Scenario: Access the latest version
- **WHEN** a client adds two versions to a secret and accesses `versions/latest`
- **THEN** the response carries the second version's payload

#### Scenario: Disabled latest version
- **WHEN** a client adds two versions, disables version 2 and accesses `versions/latest`
- **THEN** the request fails with `FAILED_PRECONDITION` rather than returning version 1

#### Scenario: Destroyed version
- **WHEN** a client destroys version 1 and then accesses it
- **THEN** the request fails with `FAILED_PRECONDITION`

### Requirement: Global secrets replicate automatically only
The emulator SHALL refuse, with the `secret-replication` rule, a global secret whose replication is user-managed. The error SHALL point to automatic replication or a regional secret.

#### Scenario: User-managed replication
- **WHEN** a secret is created with `replication.userManaged.replicas` naming `u-france-east1`
- **THEN** the request fails with rule `secret-replication`

### Requirement: Regional secrets live in the S3NS region
The emulator SHALL apply `single-region` to the location of a regional secret and `project-prefix` to every secret's project.

#### Scenario: Other region
- **WHEN** a secret is created under `locations/europe-west9`
- **THEN** the request fails with rule `single-region`
