## MODIFIED Requirements

### Requirement: Dependabot covers every manifest ecosystem
`.github/dependabot.yml` SHALL schedule weekly updates for GitHub Actions and for every
ecosystem with a manifest in the repository that is not pinned on purpose, grouping minor and
patch updates per ecosystem. Exclusions SHALL be stated in the file.

#### Scenario: Manifest coverage
- **WHEN** the repository holds `pyproject.toml` and a `Dockerfile`
- **THEN** Dependabot has `pip` and `docker` entries for their directories, plus
  `github-actions`, each with a `<ecosystem>-minor-patch` group

#### Scenario: Deliberate pins excluded
- **WHEN** Terraform configurations pin a provider version as part of the supported toolchain
- **THEN** Dependabot has no `terraform` entry and the file says why

#### Scenario: Pinned runtime image
- **WHEN** a spec fixes the container base image's runtime version
- **THEN** the `Dockerfile` pins that image by digest and the `docker` entry ignores minor and
  major updates of it, so only the digest is refreshed
