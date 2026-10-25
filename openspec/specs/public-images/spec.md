# public-images Specification

## Purpose
Serves the public OS images S3NS provides, under the image-project names S3NS documents, without
breaking configurations that still use the bare Google Cloud project names.

## Requirements

### Requirement: Public images resolve under the documented S3NS project names
The emulator SHALL serve the Debian, Ubuntu, Rocky Linux and Container-Optimized OS public images under `s3ns-system:debian-cloud`, `s3ns-system:ubuntu-os-cloud`, `s3ns-system:rocky-linux-cloud` and `s3ns-system:cos-cloud`.

#### Scenario: Image family by documented project
- **WHEN** a client requests `projects/s3ns-system:debian-cloud/global/images/family/debian-12`
- **THEN** the latest Debian 12 image is returned with a selfLink under `projects/s3ns-system:debian-cloud`

### Requirement: Bare image-project names keep working
The emulator SHALL also resolve the bare project names (`debian-cloud`, `ubuntu-os-cloud`, `rocky-linux-cloud`, `cos-cloud`). The resolved image SHALL echo the project form the caller used, so Terraform reads back what it was configured with.

#### Scenario: Disk from a bare family reference
- **WHEN** a disk is created with `sourceImage = projects/debian-cloud/global/images/family/debian-12`
- **THEN** the disk reports a concrete image under `projects/debian-cloud`, and a follow-up `tofu plan` shows no drift

#### Scenario: Disk from a documented family reference
- **WHEN** a disk is created with `sourceImage = projects/s3ns-system:debian-cloud/global/images/family/debian-12`
- **THEN** the disk reports a concrete image under `projects/s3ns-system:debian-cloud`, and a follow-up `tofu plan` shows no drift
