# Spec Delta

## MODIFIED Requirements

### Requirement: Catalog mirrors the S3NS products list
The catalog SHALL include every product listed under "Available Services" on `https://documentation.s3ns.fr/products`, either as an API or as a product another API serves, plus every API a VPC-SC perimeter can restrict.

#### Scenario: New product appears in the catalog listing
- **WHEN** `minigcd catalog` is run
- **THEN** Cloud Quotas, Cloud Run, Filestore, Managed Service for Apache Airflow, Secret Manager, Storage Transfer Service and Essential Contacts are listed as emulated, and Bigtable, Gemini Enterprise Agent Platform and Managed Service for Apache Spark are listed as not emulated

#### Scenario: Enabling a newly catalogued product
- **WHEN** a project enables `secretmanager.s3nsapis.fr` through Service Usage
- **THEN** the request succeeds instead of failing with rule `catalog`

#### Scenario: Products S3NS does not offer stay refused
- **WHEN** a project enables `spanner.s3nsapis.fr`
- **THEN** the request fails with rule `catalog`

### Requirement: Generated client configuration covers only emulated products
The generated Terraform provider block and gcloud overrides SHALL point endpoints only at emulated products. A planned product SHALL get no endpoint override.

#### Scenario: Terraform provider block
- **WHEN** `minigcd tf-provider` is run
- **THEN** the output has no `bigtable_custom_endpoint` while Bigtable is planned, and has `cloud_run_v2_custom_endpoint` and `secret_manager_custom_endpoint` now that those products are emulated
