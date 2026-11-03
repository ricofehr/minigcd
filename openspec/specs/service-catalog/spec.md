# service-catalog Specification

## Purpose
Mirrors the S3NS Cloud de Confiance product list, so the emulator refuses only products S3NS does
not offer, and tells the caller clearly when a product exists on S3NS but is not emulated yet.

## Requirements

### Requirement: Catalog mirrors the S3NS products list
The catalog SHALL include every product listed under "Available Services" on `https://documentation.s3ns.fr/products`, either as an API or as a product another API serves, plus every API a VPC-SC perimeter can restrict.

#### Scenario: New product appears in the catalog listing
- **WHEN** `minis3ns catalog` is run
- **THEN** Cloud Quotas, Cloud Run, Filestore, Managed Service for Apache Airflow, Secret Manager, Storage Transfer Service and Essential Contacts are listed as emulated, and Bigtable, Gemini Enterprise Agent Platform and Managed Service for Apache Spark are listed as not emulated

#### Scenario: Enabling a newly catalogued product
- **WHEN** a project enables `secretmanager.s3nsapis.fr` through Service Usage
- **THEN** the request succeeds instead of failing with rule `catalog`

#### Scenario: Products S3NS does not offer stay refused
- **WHEN** a project enables `spanner.s3nsapis.fr`
- **THEN** the request fails with rule `catalog`

### Requirement: Catalogued but unemulated products answer UNIMPLEMENTED
A request to a catalogued product whose availability is planned SHALL return HTTP 501 with status `UNIMPLEMENTED` and a message saying it is not yet emulated. It SHALL NOT be refused as unavailable in Cloud de Confiance.

#### Scenario: Calling Secret Manager
- **WHEN** a client sends `GET /secretmanager/v1/projects/s3ns:demo-project/secrets`
- **THEN** the response is 200, now that Secret Manager is emulated

#### Scenario: Calling Bigtable
- **WHEN** a client sends `GET /bigtableadmin/v2/projects/s3ns:demo-project/instances`
- **THEN** the response is 501 `UNIMPLEMENTED`

### Requirement: Generated client configuration covers only emulated products
The generated Terraform provider block and gcloud overrides SHALL point endpoints only at emulated products. A planned product SHALL get no endpoint override.

#### Scenario: Terraform provider block
- **WHEN** `minis3ns tf-provider` is run
- **THEN** the output has no `bigtable_custom_endpoint` while Bigtable is planned, and has `cloud_run_v2_custom_endpoint` and `secret_manager_custom_endpoint` now that those products are emulated
