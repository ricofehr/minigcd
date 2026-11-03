# Tasks

## 1. Groundwork

- [x] 1.1 Verify the eight Terraform endpoint argument names in the design table against provider 8.x (`tofu init` in a scratch dir, then `tofu providers schema -json | jq '.provider_schemas[].provider.block.attributes | keys'`), and correct design.md if any differs. Verify by recording the confirmed names in the design table
- [x] 1.2 Add `done_operation(name, response, metadata=None)` to `minis3ns/domain/operation.py` and switch `artifactregistry`, `accesscontextmanager` and `federation` to it. Verify with `pytest tests/test_artifactregistry.py tests/test_governance.py tests/test_federation.py`, which must stay green

## 2. Secret Manager

- [x] 2.1 Add `check_secret_replication` to `parity.py` (rule `secret-replication`, citing the Secret Manager differences page) and its cases to `tests/test_parity.py`. Verify with `pytest tests/test_parity.py`
- [x] 2.2 Implement `application/services/secretmanager.py`: global and regional secrets with CRUD and IAM, and versions with add, get, list, `:access`, `:disable`, `:enable` and `:destroy`, where `latest` resolves to the newest enabled version. Add `routes/secretmanager.py` and the `context.py` wiring
- [x] 2.3 Mark `secretmanager` `EMULATED` in `catalog.py`, with its native patterns, `secret_manager_custom_endpoint`, the alias `secret_manager_regional_custom_endpoint`, and the gcloud override. Add the routing cases to `tests/test_domain.py`
- [x] 2.4 Write `tests/test_secretmanager.py`, covering every scenario in `specs/secret-manager/spec.md`, and `documentation/security/secretmanager.md`. Verify with `pytest tests/test_secretmanager.py tests/test_domain.py tests/test_documentation.py`

## 3. Essential Contacts and Cloud Quotas

- [x] 3.1 Add `CONTACT_CATEGORIES` and `check_contact_categories` (rule `contacts-category`), and `check_quota_dimensions` (`single-region` on the `region`/`zone` dimensions), to `parity.py`, with their cases in `tests/test_parity.py`
- [x] 3.2 Implement `essentialcontacts.py` (contacts under projects, folders and organizations) and `cloudquotas.py` (quota preferences: create, get, list and patch, with `grantedValue` set), with their routes, `context.py` wiring and catalog entries (`EMULATED`, patterns, endpoints, gcloud overrides)
- [x] 3.3 Write `tests/test_essentialcontacts.py` and `tests/test_cloudquotas.py`, covering every scenario in their specs, and the pages `documentation/access-and-resource-management/{essentialcontacts,cloudquotas}.md`. Verify with `pytest tests/test_essentialcontacts.py tests/test_cloudquotas.py tests/test_domain.py tests/test_documentation.py`

## 4. Storage Transfer

- [x] 4.1 Add `check_transfer_job` (rules `transfer-source` and `transfer-event-driven`) to `parity.py`, with its cases in `tests/test_parity.py`
- [x] 4.2 Implement `storagetransfer.py`: `transferJobs` create, get, list (filtered by `projectId`) and patch, with `status=DELETED` hiding the job; and `projects/<p>/agentPools` CRUD. `check_project_id` applies to `projectId`. Add the routes, `context.py` wiring and catalog entry
- [x] 4.3 Write `tests/test_storagetransfer.py`, covering every scenario in the spec, and `documentation/storage/storagetransfer.md`. Verify with `pytest tests/test_storagetransfer.py tests/test_domain.py tests/test_documentation.py`

## 5. Filestore

- [x] 5.1 Add `FILESTORE_TIERS`, `FILESTORE_CAPACITY_GB` and `check_filestore_instance` (rules `filestore-tier`, `filestore-capacity` and `filestore-networking`; a zone refused with `single-region`) to `parity.py`, with their cases in `tests/test_parity.py`
- [x] 5.2 Implement `filestore.py` (instances: CRUD returning `done_operation`, state `READY`, network `ipAddresses` filled in; operations GET), with its routes, `context.py` wiring and catalog entry (`file`)
- [x] 5.3 Write `tests/test_filestore.py`, covering every scenario in the spec, and `documentation/storage/file.md`. Verify with `pytest tests/test_filestore.py tests/test_domain.py tests/test_documentation.py`

## 6. Managed Airflow (Composer)

- [x] 6.1 Add `COMPOSER_IMAGE_PREFIX`, `COMPOSER_ENVIRONMENT_SIZE`, `COMPOSER_RESILIENCE_MODE` and `check_composer_config` (rules `composer-version`, `composer-size` and `composer-resilience`, on create and patch) to `parity.py`, with their cases in `tests/test_parity.py`
- [x] 6.2 Implement `composer.py` (environments: CRUD returning `done_operation`, state `RUNNING`, the size and resilience defaults, and the computed config fields from the design; operations GET), with its routes, `context.py` wiring and catalog entry
- [x] 6.3 Write `tests/test_composer.py`, covering every scenario in the spec, and `documentation/data-analytics/composer.md`. Verify with `pytest tests/test_composer.py tests/test_domain.py tests/test_documentation.py`

## 7. Cloud Run

- [x] 7.1 Add `check_run_template` (rules `run-accelerator`, `run-execution-environment`, `run-vpc-egress` and `run-binary-authorization`) and `check_run_service` (rules `run-iap` and `run-service-name`) to `parity.py`, with their cases in `tests/test_parity.py`
- [x] 7.2 Implement `run.py`:
  - services and jobs: CRUD returning `done_operation`, plus IAM;
  - the deterministic `https://<svc>-<project-number>.u-france-east1.s3nsrun.fr` URL;
  - the computed fields from the design;
  - `jobs/<j>:run`, which records a succeeded execution, with executions get and list;
  - operations GET.

  Add the routes, `context.py` wiring and catalog entry (`cloud_run_v2_custom_endpoint`)
- [x] 7.3 Write `tests/test_run.py`, covering every scenario in `specs/cloud-run/spec.md`, and `documentation/compute/run.md`. Verify with `pytest tests/test_run.py tests/test_domain.py tests/test_documentation.py`

## 8. Catalog, generated configuration and README

- [x] 8.1 Update `catalog.py`:
  - only Bigtable, Dataproc and Agent Platform stay in the "catalogued, not yet emulated" block;
  - move the existing 501 and `tf-provider` tests to Bigtable, as in the `service-catalog` delta;
  - assert that `tf-provider` emits all eight new arguments, the regional Secret Manager one included.

  Verify with `pytest tests/test_discovery.py tests/test_interfaces.py tests/test_foundation.py`
- [x] 8.2 Update the README:
  - add the 16 new rules to the guardrail table;
  - update the catalog and emulated-services wording;
  - add the seven pages to the `documentation/README.md` index.

  Verify with `pytest tests/test_documentation.py`

## 9. End-to-end with OpenTofu

- [x] 9.1 Add one resource per product to `tests/tofu/main.tf`:
  - a Cloud Run service with Direct VPC egress, and a job;
  - a global and a regional secret with a version;
  - a Filestore instance;
  - a Composer 3 environment;
  - a Storage Transfer agent pool and job;
  - an Essential Contact;
  - a quota preference.

  Update `tests/tofu/README.md` to match
- [x] 9.2 Run the fixture against a local `minis3ns serve`: `apply`, then `plan -detailed-exitcode` must exit 0, then `destroy`. Fix every drift by completing the emulated resource, never by editing the fixture around it, and add a regression test for each fix
- [x] 9.3 Run the `infra-modules` examples for the seven modules (from a `git archive origin/main` export of `infra-modules` into a temp dir, never its checkout, with `scripts/emulator-test.sh cloud-run cloud-run-job secret-manager filestore composer storage-transfer essential-contacts cloud-quotas` and `PATH` pointing at this worktree's minis3ns), and confirm that each one applies, shows no drift and destroys. Do not change the `infra-modules` repository

## 10. Final checks

- [x] 10.1 Run the full suite (`pytest`) and the linters (`black --check`, `isort --check`, `flake8`), all green
- [x] 10.2 Run `openspec validate update-s3ns-services --strict`, passing

## Workflow follow-up

- Archive the change after merge (CI `openspec-archive.yml` or `/opsx:archive`).
- In `infra-modules`, as a separate MR:
  - bump `MINIS3NS_REF` to the merge commit;
  - move the seven matrix entries to `apply`;
  - move the "Rules not yet in minis3ns" rows into the main rule table of
    `docs/s3ns-compliance.md`.
