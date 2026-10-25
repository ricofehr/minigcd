# Tasks

## 1. Dependencies and toolchain

- [x] 1.1 Raise the floors in `pyproject.toml` (design §9) and add the 3.14/3.15 classifiers. Verify: `uv pip install -e ".[dev,grpc,conformance]"` resolves duckdb 2.x and `pytest -q` passes on 3.12 and 3.15
- [x] 1.2 Add 3.14 and 3.15 to the `test` and `conformance` matrices in `.github/workflows/ci.yml`. Verify: the YAML parses and the matrix lists four versions
- [x] 1.3 Move the `Dockerfile` base to `python:3.14-slim`. Verify: a `docker build` on a host with Docker, or the CI `image` job, whose `/_minis3ns/health` must answer 200 (deferred to the CI `image` job: no local Docker on the dev host)
- [x] 1.4 Set `hashicorp/google ~> 8.0` and `hashicorp/tls ~> 4.4` in `tests/tofu/main.tf` and all `examples/**/versions.tf`. Verify: `grep -rn '~> 6.0' examples tests` is empty and the tofu suite applies with no drift against an emulator on `$MR_PORT_BASE`

## 2. Compute hardware

- [x] 2.1 In `minis3ns/domain/machines.py`, add the `_series` helper, the C4 shapes, the four A3 High types and `AVAILABLE_SERIES` including `c4`, and rewrite the docstring (design §1–2). Verify: new `tests/test_domain.py` cases for the C4 and A3 High lookups, and that `-metal` and `-lssd` are absent
- [x] 2.2 Update `check_machine_type`, the `architecture` message and `check_accelerator` in `parity.py` to name C3 or C4 and both A3 families. Verify: `tests/test_parity.py` cases for the scenarios in `specs/parity-guardrails` (C4 accepted, `-metal` refused, A3 High accepted, H100 on A3 High accepted, H100 on C4 refused, N2 message)
- [x] 2.3 Make `check_scheduling` refuse only preemptible. Verify: a Spot instance inserted through the HTTP client reports `provisioningModel: SPOT`, and preemptible fails with rule `cost-optimization`
- [x] 2.4 Update `documentation/compute/compute.md` and the README rows for `machine-type`, `accelerator` and `cost-optimization`. Verify: every example command in the changed doc section runs against the emulator as written

## 3. Public images

- [x] 3.1 Switch `ImageFamily.project` to `s3ns-system:*`, accept the bare alias, and make `_image_resource` echo the requested project (design §8). Verify: `tests/test_compute.py` cases for the family lookup and disk `sourceImage` under both forms, each reading back its own project
- [x] 3.2 Move the `examples/*/environments/dev/variables.tf` image-project defaults to `s3ns-system:debian-cloud` and document both forms in `documentation/compute/compute.md`. Verify: `tofu validate` passes in both example environments (validated by the `run.sh` apply in 6.1: `validate` needs the generated provider.tf)

## 4. Networking, Artifact Registry and VPC-SC rules

- [x] 4.1 Accept `PARTNER` interconnects, update the message and the cited URL in `parity.py` and `compute_hybrid.py`, and note the load-balancing page conflict in the docstring. Verify: tests for a Partner attachment accepted and a Cross-Cloud type refused
- [x] 4.2 Replace `ARTIFACT_FORMATS`/`ARTIFACT_MODE` with the format → modes map, pass the format into `check_repository_mode` from `artifactregistry.py`, and update `documentation/development-and-deployment/artifactregistry.md`. Verify: tests for NPM remote accepted, Docker virtual accepted, Apt virtual refused with `artifact-mode`, and Maven refused with `artifact-format`
- [x] 4.3 Update `VPC_SC_SUPPORTED_SERVICE_KEYS` (drop `serviceusage`, add `essentialcontacts`, twenty in all) and `documentation/access-and-resource-management/accesscontextmanager.md`. Verify: tests for `essentialcontacts.s3nsapis.fr` accepted and `serviceusage.s3nsapis.fr` refused with `vpc-sc-service`
- [x] 4.4 Update the README rows for `interconnect-type`, `artifact-format` and `artifact-mode`, and the VPC-SC line. Verify: the README rule table matches the `_violation` rule names in `parity.py` (grep cross-check)

## 5. Service catalog

- [x] 5.1 Add the ten planned `_svc` entries to `minis3ns/domain/catalog.py` (design §7), checking each host prefix and version against the real API names. Verify: `minis3ns catalog` lists them as not emulated, and `minis3ns tf-provider` output is unchanged for emulated services
- [x] 5.2 Replace `test_the_whole_s3ns_catalog_is_emulated` with an exact planned-set assertion, and turn the monkeypatched 501 test into a real `/secretmanager/v1/...` call. Also add a test that enabling `secretmanager.s3nsapis.fr` succeeds while `spanner.s3nsapis.fr` still fails with `catalog`. Verify: `pytest tests/test_domain.py tests/test_parity.py`
- [x] 5.3 Update `documentation/README.md` and `documentation/access-and-resource-management/serviceusage.md`, plus the README catalog count and description, to list the planned products. Verify: the catalog table in the docs matches `minis3ns catalog` output

## 6. Integration

- [x] 6.1 Run `examples/run.sh small` and `examples/run.sh large` on provider 8.x against a local emulator (`run.sh` hard-codes :4599, so first check that the port is free; apply → zero-drift plan → destroy). Verify: both exit 0
- [x] 6.2 Run the full `pytest -q` (unit + conformance) on 3.12 and 3.15, plus `black --check`, `isort --check-only` and `flake8`. Verify: all green
