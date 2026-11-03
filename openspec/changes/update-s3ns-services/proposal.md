# Proposal

## Why

The 2026-10 refresh added Cloud Run, Secret Manager, Filestore, Managed Airflow, Storage
Transfer, Essential Contacts and Cloud Quotas to the catalog as `PLANNED`, so they answer 501.
The `infra-modules` repository already ships an OpenTofu module for each of them. Its
`docs/s3ns-compliance.md` section "Rules not yet in minis3ns" lists 16 S3NS rule ids that
those modules enforce at plan time, and asks for them to be added to minis3ns once it
emulates the APIs. Until then, those modules run only in `plan` mode in CI. Nothing proves
that they apply, read back without drift and destroy against an S3NS-shaped API, and the
emulator does not refuse what the modules refuse.

## What Changes

- **Seven products move from `PLANNED` to `EMULATED`.** Each one gets enough REST surface
  for its Terraform resources to create, read, update, delete and manage IAM, with no drift
  on a re-plan:
  - **Cloud Run v2**: services and jobs, their IAM, and job executions;
  - **Secret Manager**: global and regional secrets, versions with payload `:access`, and
    IAM;
  - **Filestore**: instances;
  - **Managed Service for Apache Airflow** (Composer): environments;
  - **Storage Transfer Service**: transfer jobs and agent pools;
  - **Essential Contacts**: contacts on projects, folders and organizations;
  - **Cloud Quotas**: quota preferences.
- **Long-running operations come back already done**, as they do for GKE and Compute.
- **No runtime.** Cloud Run runs no containers, Composer runs no Airflow, and Storage
  Transfer copies nothing. `jobs:run` records an execution that has already succeeded.
- **16 new parity rules**, with the same ids and the same meaning as `infra-modules`:
  - Cloud Run: `run-accelerator`, `run-execution-environment`, `run-vpc-egress`, `run-iap`,
    `run-binary-authorization`, `run-service-name`
  - Secret Manager: `secret-replication`
  - Filestore: `filestore-tier`, `filestore-capacity`, `filestore-networking`
  - Managed Airflow: `composer-version`, `composer-size`, `composer-resilience`
  - Storage Transfer: `transfer-source`, `transfer-event-driven`
  - Essential Contacts: `contacts-category`

  Each rule is re-checked against its S3NS differences page. Where the page and
  `infra-modules` disagree, the page wins (an existing spec rule) and the difference is
  recorded in the design.
- **Existing rules extend to the new resources**: `single-region` to every location the new
  APIs take, including Cloud Quotas `region`/`zone` dimensions, and `project-prefix` to
  every project they name.
- **Generated client configuration** (`tf-provider` and the gcloud overrides) gains the
  endpoints of the seven products, including `secret_manager_regional_custom_endpoint`.
  S3NS has no regional Secret Manager endpoint, so it points at the same API.
- **Bigtable, Managed Service for Apache Spark and Gemini Enterprise Agent Platform stay
  `PLANNED`** (501). S3NS lists Terraform as unavailable for Bigtable, and has not published
  a differences page for the other two.
- **Tests and docs**: a test module per product, the products added to the `tests/tofu`
  fixture, a `documentation/` page per product, and the new rule rows in the README.

## Capabilities

### New Capabilities

- `cloud-run`: emulation of Cloud Run v2 services, jobs and executions, and the Cloud Run
  rules of Cloud de Confiance.
- `secret-manager`: emulation of global and regional secrets and their versions, and the
  replication rule.
- `filestore`: emulation of Filestore instances, and the tier, capacity and networking rules.
- `managed-airflow`: emulation of Managed Service for Apache Airflow environments, and the
  image, size and resilience rules.
- `storage-transfer`: emulation of transfer jobs and agent pools, and the source and
  event-driven rules.
- `essential-contacts`: emulation of contacts, and the notification category rule.
- `cloud-quotas`: emulation of quota preferences, and `single-region` applied to their
  dimensions.

### Modified Capabilities

- `service-catalog`: the seven products become emulated. The examples of a planned product
  (Secret Manager in the 501 scenario and in the `tf-provider` scenario) move to products
  that stay planned, such as Bigtable.

## Impact

- **Code**:
  - `minis3ns/domain/catalog.py`: availability, routing patterns and endpoints;
  - `minis3ns/application/parity.py`: the new checks;
  - seven new use-case modules in `minis3ns/application/services/`, and their route modules
    in `minis3ns/infrastructure/http/routes/`;
  - wiring in `minis3ns/context.py`.
- **Tests**:
  - new `tests/test_<product>.py` files;
  - `tests/test_domain.py` routing cases and `tests/test_parity.py`;
  - `tests/tofu/main.tf`.
- **Docs**: `documentation/<category>/<key>.md` for each product, the README rule table, and
  the catalog section.
- **Downstream**: `infra-modules` can then move its seven modules from `plan` to `apply` and
  bump `MINIS3NS_REF`. That is a separate MR in that repository.
- **Branch**: `update-s3ns-services`.
