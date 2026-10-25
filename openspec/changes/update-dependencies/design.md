# Design

## Context

S3NS facts live in two data modules and one rules module:
- `minis3ns/domain/machines.py` holds the hardware tables.
- `minis3ns/domain/catalog.py` holds `CATALOG`, built with `_svc(...)`, and `PRODUCTS`.
- `minis3ns/application/parity.py` holds the rules, which read those tables.

Every product in the catalog is currently `EMULATED`. `Availability.PLANNED`, which answers
501 through `gateway.py:63`, is only exercised by a monkeypatched test. The generators
(`interfaces/generators.py`) iterate `catalog.emulated()`, so planned products get no
endpoints. A public image family resolves for any project (`compute.py:434`), and its
selfLink always uses `ImageFamily.project`.

Verified during explore:
- On Python 3.14 with duckdb 2.0.0, the 1093 tests pass. On Python 3.15 they also pass, and
  every dependency installs from binary wheels.
- `tests/tofu` on `hashicorp/google` 8.8.1 applies 23 resources, shows no drift and destroys
  cleanly.

## Goals / Non-Goals

**Goals:** bring the data and the rule logic in line with the S3NS pages dated 2026-10-22/23,
and keep every rule message precise.

**Non-Goals:**
- Real emulation of any of the ten new products.
- The other limits the docs list that no rule checks today: AR GPG keys and vulnerability
  scanning, VPC-SC access levels on internal IPs, KMS Autokey, and the `s3nsregistry.fr`
  domain.
- Moving from `httpx` to `httpx2`. Starlette 1.10 only warns about it in `TestClient`.
- Questioning the Cloud SQL "PSC with public IP" check.

## Decisions

1. **C4 shapes come from Google's C4 table, since S3NS publishes no per-shape list.**
   - Shapes: `c4-{highcpu,standard,highmem}-{2,4,8,16,24,32,48,96,144,192,288}` with 2, 3.75
     and 7.75 GB of memory per vCPU.
   - The `-lssd` and `-metal` variants are left out, because S3NS supports neither local SSD
     nor bare metal.
   - A `_series(prefix, shape, cpus, gb_per_cpu)` helper replaces `_c3` and `_m3`, now that
     three families share the pattern (rule of three).
   - The module docstring that says "C4 is not deployed" is rewritten.
   - Alternative considered: accepting any `c4-*` name by pattern. Rejected, because
     `machineTypes.list` has to enumerate real shapes and the provider reads them back.

2. **A3 High is modelled like A3 Edge.** Each type carries its accelerator. The shapes are
   1g = 26 vCPU/234 GB, 2g = 52/468, 4g = 104/936 and 8g = 208/1872, with the H100 count
   matching the name. `check_accelerator` already accepts any machine where
   `supports_accelerators` is true, so only its message changes: it names both A3 families.
   `AVAILABLE_SERIES` becomes `("c4", "c3", "m3", "a3")`.

3. **Spot.** `check_scheduling` refuses only `preemptible`. GKE needs no rule, because
   node pools are unreachable (see the proposal).

4. **Interconnect.** `DEDICATED_INTERCONNECT` becomes
   `INTERCONNECT_TYPES = frozenset({"DEDICATED", "PARTNER"})`. Both call sites in
   `compute_hybrid.py` check this rule:
   - `interconnects.insert` sends `interconnectType`.
   - `interconnectAttachments` sends `type`, as `DEDICATED` or `PARTNER`.

   The compute API uses the value `PARTNER_PROVIDER` only on the provider side, so it stays
   refused. The cited URL is updated in `compute_hybrid.py` and in the rule.

5. **Artifact Registry becomes a format → modes map** instead of two independent sets:
   `ARTIFACT_MODES = {"DOCKER": {STANDARD, REMOTE, VIRTUAL}, "NPM": {…}, "APT": {STANDARD}, "YUM": {STANDARD}}`.
   - `check_repository_mode(format, mode)` takes the format.
   - `artifactregistry.py:72-74` passes it.
   - A mode the format does not allow fails with a message that lists the modes it does
     allow.

6. **VPC-SC.** `VPC_SC_SUPPORTED_SERVICE_KEYS` drops `serviceusage` and adds
   `essentialcontacts`; `accessapproval` is already there. That gives twenty keys, and the
   docstring says "twenty". The docs' "Access Context Manager" note is unaffected.
   `essentialcontacts` needs a catalog entry for its endpoint to exist, which Decision 7
   provides.

7. **New catalog entries are `_svc(..., availability=Availability.PLANNED)`**, with real
   host prefixes and versions:

   | Key | Version | Category |
   |---|---|---|
   | `bigtableadmin` | v2 | Databases |
   | `cloudquotas` | v1 | Access and resource management |
   | `run` | v2 | Compute |
   | `file` (Filestore) | v1 | Storage |
   | `aiplatform` (Gemini Enterprise Agent Platform) | v1 | AI and machine learning (new) |
   | `composer` (Airflow) | v1 | Data analytics |
   | `dataproc` (Spark) | v1 | Data analytics |
   | `secretmanager` | v1 | Security |
   | `storagetransfer` | v1 | Storage |
   | `essentialcontacts` | v1 | Access and resource management |

   - The products page is a flat list with no headings, so the categories follow the repo's
     existing ones, which are also the `documentation/` folder names. Only "AI and machine
     learning" is new.
   - Essential Contacts is not on the products list. It comes from the VPC-SC
     supported-services list, and its catalog comment says so.
   - They carry no `terraform_endpoint` until they are emulated, because the generators skip
     planned products anyway.
   - `test_the_whole_s3ns_catalog_is_emulated` becomes a test that the planned set is exactly
     these ten.
   - The monkeypatched 501 test is replaced by a real call to `/secretmanager/v1/...`.
   - Before landing, check each host prefix against the `discovery/v1/apis` naming the
     emulator already uses for its catalog.

8. **Image projects.**
   - `ImageFamily.project` becomes the documented `s3ns-system:debian-cloud` form, and a
     helper `machines.image_projects(family)` returns `{documented, bare}`.
   - `_image_resource(family, project)` echoes the project from the request.
     `_resolve_source_image` already passes the caller's project through `_project_of`, so a
     bare reference reads back bare and a documented one reads back documented. That keeps
     both forms drift-free.
   - The `images.list` and `images.get` paths under either project name return the catalogued
     images.
   - The example `variables.tf` defaults move to `s3ns-system:debian-cloud`.
   - Risk: the `:` in a URL path segment. Project ids already carry `s3ns:`, so routing
     handles it.

9. **Dependencies are raised in one commit, with test-verified floors.**
   - `duckdb>=2.0`, `starlette>=1.10,<2`, `cryptography>=50.0.2`, `pytest>=9.1.1,<10`,
     `black>=26.10.1`, `isort>=9.0.2`, `flake8>=7.4.1`.
   - google-cloud-*: storage 3.17, pubsub 2.43, bigquery 3.46.2, compute 1.56.
   - `hashicorp/google ~> 8.0` and `hashicorp/tls ~> 4.4` across the 17 `versions.tf` files
     plus `tests/tofu/main.tf`.
   - The CI matrix gets `["3.12", "3.13", "3.14", "3.15"]`. Lint stays on 3.12, the minimum,
     so black's `target-version` stays `py312`.
   - The Dockerfile moves to `python:3.14-slim` rather than 3.15, which shipped this month,
     for the more mature runtime.

## Risks / Trade-offs

- [duckdb 2.0.0 is four days old] → The sandbox settings are exercised by the existing
  tests, which pass. CI pins nothing, so a broken 2.0.x would show up on the next run.
- [Provider 8.x changes read-back shapes on the example modules] → `run.sh small` and
  `run.sh large` both run during apply, and drift is a failure.
- [S3NS pages contradict each other, for example on Partner Interconnect] → The product's
  own page wins, and each conflict is noted in the rule's docstring with both URLs.
- [Guessed C4 and A3 High shapes] → They are Google's published shapes. S3NS states only the
  vCPU ceiling and the exclusions, and the docstring says so.

## Migration Plan

This is a data and rule change. Rules only become more permissive, except in two places:
- The VPC-SC `serviceusage` key is removed.
- Apt and Yum repositories in a non-standard mode now hit `artifact-mode`, but they were
  already refused before.

Rollback is a revert of the PR.

## Implementation notes

Four small additions came out of implementation. Each is needed to meet a spec scenario, and
none widens the scope:

- **Spot scheduling defaults.** A Spot instance now defaults to `onHostMaintenance: TERMINATE`
  and `automaticRestart: false`, as on Compute Engine (`compute._scheduling`). Before, every
  instance read back `MIGRATE`, which no real Spot VM reports.
- **Cross-Cloud detected by `remoteLocation`.** Compute Engine has no `CROSS_CLOUD` type: a
  Cross-Cloud interconnect is a `DEDICATED` one with a `remoteLocation`. The new
  `check_cross_cloud_interconnect` refuses that shape under the same `interconnect-type`
  rule.
- **Per-format registry host.** `registryUri` used to hard-code `-docker.`. NPM, Apt and Yum
  repositories now report `u-france-east1-<format>.s3nsregistry.fr`, as Google's `pkg.dev`
  hosts do.
- **`security_policy` alias on `setSecurityPolicy`.** Provider 8.x sends the proto field name.
  Without the alias, the large example plans dirty forever. Same fix as `repository_id` in
  Artifact Registry.

Review fixes (post-implementation check):

- `preemptible: true` together with `provisioningModel: SPOT` is accepted, because Google's own
  Terraform Spot sample sends both. A Spot VM that asks for `MIGRATE` or for automatic restart
  is `INVALID_ARGUMENT`, as on Compute Engine.
- A `PARTNER` interconnect is refused with `INVALID_ARGUMENT`: it belongs to the provider.
  Partner Interconnect is reached through a `PARTNER` attachment, which now keeps
  `edgeAvailabilityDomain`.
- In Artifact Registry, a remote or virtual repository requires its config block, and no
  other mode accepts one. `patch` updates both blocks.
- The archive workflow installs the OpenSpec CLI with `npm ci` from a committed lockfile
  (`.github/openspec-cli/`), so every tarball is checked against its integrity hash.
- `duckdb` is capped at `<3`.
