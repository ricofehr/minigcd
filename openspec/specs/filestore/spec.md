# filestore Specification

## Purpose
Emulates Filestore instances as Cloud de Confiance offers them: the regional tier only,
reached by direct peering, within the documented capacity range.

## Requirements

### Requirement: Filestore instances are emulated
The emulator SHALL serve Filestore v1 instances under `projects/<p>/locations/<l>/instances`: create, get, list, patch and delete. Mutations SHALL return a long-running operation that is already done. An instance SHALL read back with its tier, file shares, networks and labels, and be `READY`.

#### Scenario: Instance round trip
- **WHEN** a client creates a `REGIONAL` instance of 1024 GiB on a network with `DIRECT_PEERING`
- **THEN** the operation is done, and `GET` returns the instance with state `READY` and the same file share and network

### Requirement: Only the regional tier exists
The emulator SHALL refuse, with the `filestore-tier` rule, any tier other than `REGIONAL`.

#### Scenario: Basic HDD
- **WHEN** an instance is created with `tier: BASIC_HDD`
- **THEN** the request fails with rule `filestore-tier`

### Requirement: Capacity stays within the regional tier range
The emulator SHALL refuse, with the `filestore-capacity` rule, a file share whose `capacityGb` is below 1024 or above 9984 (1 TiB to 9.75 TiB), on create and on patch.

#### Scenario: Too large
- **WHEN** an instance is created with `capacityGb: 10240`
- **THEN** the request fails with rule `filestore-capacity`

### Requirement: Networks connect by direct peering only
The emulator SHALL refuse, with the `filestore-networking` rule, a network whose `connectMode` is `PRIVATE_SERVICE_ACCESS` or a Private Service Connect mode. An unset connect mode SHALL be accepted as direct peering.

#### Scenario: Private services access
- **WHEN** an instance's network sets `connectMode: PRIVATE_SERVICE_ACCESS`
- **THEN** the request fails with rule `filestore-networking`

### Requirement: Instances are regional in the S3NS region
The emulator SHALL apply `single-region` to an instance's location, refusing zones as well as other regions, because only the regional tier exists. It SHALL apply `project-prefix` to its project.

#### Scenario: Zonal location
- **WHEN** an instance is created under `locations/u-france-east1-a`
- **THEN** the request fails with rule `single-region`
