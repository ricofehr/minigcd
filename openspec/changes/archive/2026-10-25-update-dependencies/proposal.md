# Proposal

## Why

minis3ns exists to refuse locally what S3NS refuses in production. The S3NS documentation
changed after the emulator's snapshot of about 2026-10-04: most difference pages now read
"Last updated 2026-10-22" and the products page reads 2026-10-23. Six guardrails now reject
things Cloud de Confiance offers, which is the worst failure mode for a parity emulator,
and ten new products are refused as "not available". The dependency floors are also behind:
duckdb 2.0 is out, the Terraform Google provider is at 8.x, and Python 3.14 and 3.15 have
shipped.

## What Changes

- **Compute machine types**: add the C4 series (no bare metal, up to 288 vCPUs, no local
  SSD) and the A3 High types `a3-highgpu-{1,2,4,8}g-nolssd`.
  - `nvidia-h100-80gb` is accepted on A3 High as well as on A3 Edge.
  - The `machine-type` and `architecture` messages recommend "C3 or C4".
- **Spot VMs**: the `cost-optimization` rule now refuses only preemptible VMs. Spot is
  accepted on every Compute Engine series. GKE still lists Spot as unavailable, but there is
  no surface to check: Standard clusters are already refused, so node pools are never
  created, and Autopilot asks for Spot per pod, not through the cluster API.
- **Interconnect**: Partner Interconnect is accepted, Cross-Cloud Interconnect is still
  refused, and the rule cites the moved page
  `network-connectivity/docs/interconnect/tpc-differences` (the old URL returns 404).
- **Artifact Registry**: NPM is a new format. Remote and virtual modes are accepted for Docker
  and NPM, while Apt and Yum stay standard-only.
- **VPC Service Controls**: the restrictable services now include Access Approval and
  Essential Contacts. Service Usage is no longer one of them. **BREAKING** for perimeters
  that list `serviceusage.s3nsapis.fr`, which S3NS also rejects now.
- **Catalog**: ten products are added as `PLANNED`. The `catalog` rule stops rejecting them,
  and calls to them answer 501 UNIMPLEMENTED. The ten are:
  - Bigtable, Cloud Quotas, Cloud Run, Filestore
  - Gemini Enterprise Agent Platform
  - Managed Service for Apache Airflow, Managed Service for Apache Spark
  - Secret Manager, Storage Transfer Service
  - Essential Contacts, which is restrictable in VPC-SC but missing from the products list
- **Public images**: the image projects are served under S3NS's documented
  `s3ns-system:<project>` names, and the bare names (`debian-cloud`, …) keep working.
- **Conflicting S3NS pages**: a product's own differences page wins over stale mentions on
  other pages. The code comments record each conflict.
- **Dependencies**:
  - Python floors move to current releases, including duckdb >= 2.0 (major).
  - `hashicorp/google` goes to `~> 8.0` in `tests/tofu` (from `~> 6.0`) and every
    example module (from `~> 7.0`), and `hashicorp/tls` to `~> 4.4`.
  - Python 3.14 and 3.15 join the CI matrix and the classifiers.
  - The Docker image moves to `python:3.14-slim`.
- **Docs**: the README guardrail table and the affected `documentation/` pages are updated.

## Capabilities

### New Capabilities

- `parity-guardrails`: the S3NS restrictions the emulator enforces, covering compute
  hardware, provisioning models, interconnect, Artifact Registry and VPC-SC perimeters.
- `service-catalog`: which S3NS products the emulator knows, and how it answers products that
  are catalogued but not yet emulated.
- `public-images`: how the public OS image projects are named and resolved.
- `supported-toolchain`: the Python runtimes, dependency floors and Terraform provider
  versions the project is built and verified against.

### Modified Capabilities

None. `openspec/specs/` is empty because this is the repository's first OpenSpec change.

## Impact

- Branch: `update-dependencies`
- Code:
  - `minis3ns/domain/machines.py`, `minis3ns/domain/catalog.py`
  - `minis3ns/application/parity.py`
  - `minis3ns/application/services/compute.py`, `compute_hybrid.py`, `artifactregistry.py`
- Tests: `tests/test_parity.py`, `tests/test_domain.py`, `tests/test_compute.py` and the
  related service tests.
- Packaging and CI: `pyproject.toml`, `Dockerfile`, `.github/workflows/ci.yml`.
- IaC: `tests/tofu/main.tf`, plus the `versions.tf` and image defaults under `examples/**`.
- Docs: `README.md`, `documentation/README.md`, `documentation/compute/*.md`,
  `documentation/development-and-deployment/artifactregistry.md`,
  `documentation/access-and-resource-management/{accesscontextmanager,serviceusage}.md`.
- OpenSpec scaffolding (`openspec/`, `.claude/`, `.opencode/`) and
  `.github/workflows/openspec-archive.yml` land with this change.
