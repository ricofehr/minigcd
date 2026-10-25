# parity-guardrails Specification

## Purpose
Reproduces the documented S3NS Cloud de Confiance restrictions locally, so a request S3NS would
refuse fails at development time with an error naming the rule, and a request S3NS accepts is
never refused.

## Requirements

### Requirement: Machine series follow the S3NS compute differences page
The emulator SHALL accept exactly the machine types the S3NS Compute Engine differences page lists:
- C4 up to 288 vCPUs, excluding bare metal and local-SSD variants
- C3 up to 176 vCPUs
- M3 up to 128 vCPUs
- A3 Edge `a3-edgegpu-8g-nolssd`
- A3 High `a3-highgpu-{1,2,4,8}g-nolssd`

It SHALL refuse any other type with the `machine-type` rule. Arm types SHALL be refused with
the `architecture` rule.

#### Scenario: C4 machine type is accepted
- **WHEN** an instance is inserted with machine type `c4-standard-8`
- **THEN** the request succeeds and `machineTypes` lists `c4-standard-8`

#### Scenario: C4 bare metal is refused
- **WHEN** an instance is inserted with machine type `c4-standard-288-metal`
- **THEN** the request fails with rule `machine-type`

#### Scenario: A3 High machine type is accepted
- **WHEN** an instance is inserted with machine type `a3-highgpu-2g-nolssd`
- **THEN** the request succeeds

#### Scenario: Refusal names the replacement series
- **WHEN** an instance is inserted with machine type `n2-standard-4`
- **THEN** the request fails with rule `machine-type` and the message lists C4, C3, M3 and A3 and recommends C3 or C4

### Requirement: H100 GPUs attach to both A3 families
The emulator SHALL accept `nvidia-h100-80gb` on A3 Edge and A3 High machine types. It SHALL refuse the accelerator with the `accelerator` rule on any other machine type, and SHALL refuse every other accelerator.

#### Scenario: H100 on A3 High
- **WHEN** an instance with machine type `a3-highgpu-8g-nolssd` requests `nvidia-h100-80gb`
- **THEN** the request succeeds

#### Scenario: H100 on C4
- **WHEN** an instance with machine type `c4-standard-8` requests `nvidia-h100-80gb`
- **THEN** the request fails with rule `accelerator` naming both A3 families

### Requirement: Spot provisioning is available, preemptible is not
The emulator SHALL accept `scheduling.provisioningModel = SPOT` on every available Compute Engine machine series. It SHALL refuse `scheduling.preemptible = true` with the `cost-optimization` rule.

#### Scenario: Spot VM is accepted
- **WHEN** an instance is inserted with `provisioningModel: SPOT` on `c3-standard-4`
- **THEN** the request succeeds and the instance reports `provisioningModel: SPOT`

#### Scenario: Preemptible VM is refused
- **WHEN** an instance is inserted with `preemptible: true`
- **THEN** the request fails with rule `cost-optimization` and the message points to Spot VMs

### Requirement: Dedicated and Partner Interconnect are available
The emulator SHALL accept the `DEDICATED` and `PARTNER` interconnect types. It SHALL refuse every other type, including Cross-Cloud Interconnect, with the `interconnect-type` rule, citing `https://documentation.s3ns.fr/network-connectivity/docs/interconnect/tpc-differences`.

#### Scenario: Partner interconnect attachment is accepted
- **WHEN** an interconnect attachment of type `PARTNER` is created
- **THEN** the request succeeds

#### Scenario: Cross-Cloud Interconnect is refused
- **WHEN** an interconnect of a Cross-Cloud type is created
- **THEN** the request fails with rule `interconnect-type`

### Requirement: Artifact Registry formats and modes follow the S3NS matrix
The emulator SHALL accept Docker, NPM, Apt and Yum repositories. Docker and NPM SHALL accept the standard, remote and virtual modes. Apt and Yum SHALL accept only the standard mode. Any other format SHALL fail with the `artifact-format` rule, and a mode a format does not allow SHALL fail with the `artifact-mode` rule.

#### Scenario: NPM remote repository is accepted
- **WHEN** a repository is created with format `NPM` and mode `REMOTE_REPOSITORY`
- **THEN** the request succeeds

#### Scenario: Apt virtual repository is refused
- **WHEN** a repository is created with format `APT` and mode `VIRTUAL_REPOSITORY`
- **THEN** the request fails with rule `artifact-mode` naming the modes Apt allows

#### Scenario: Maven repository is refused
- **WHEN** a repository is created with format `MAVEN`
- **THEN** the request fails with rule `artifact-format`

### Requirement: VPC-SC perimeters restrict only the documented services
The emulator SHALL accept exactly the twenty services the S3NS VPC Service Controls differences page lists as restrictable in a service perimeter. These include Access Approval and Essential Contacts, and exclude Service Usage. It SHALL refuse any other service with the `vpc-sc-service` rule.

#### Scenario: Essential Contacts in a perimeter
- **WHEN** a perimeter restricts `essentialcontacts.s3nsapis.fr`
- **THEN** the request succeeds

#### Scenario: Service Usage in a perimeter
- **WHEN** a perimeter restricts `serviceusage.s3nsapis.fr`
- **THEN** the request fails with rule `vpc-sc-service`

### Requirement: A product's own differences page is authoritative
When S3NS pages disagree, the emulator SHALL follow the product's own differences page and the products list, over mentions of that product on other pages.

#### Scenario: Load-balancing page still calls Partner Interconnect unavailable
- **WHEN** a `PARTNER` interconnect attachment is created
- **THEN** it is accepted, because the Interconnect differences page lists it as available
