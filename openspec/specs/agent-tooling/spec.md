# agent-tooling Specification

## Purpose

Keep the repository workable by any coding agent (Claude Code, opencode, Antigravity) from a fresh
checkout, with no home-directory configuration: committed agent rules, workflow skills and
specialist agents for each language the repository uses, Dependabot coverage of every manifest
ecosystem, and CI linting of every language it contains.

## Requirements

### Requirement: Self-contained agent rules
The repository SHALL carry the rules every coding agent follows — workflow phases, diff base,
development rules, coding style for the languages it contains, specialist agents, PR discipline
and the ban on personal or sensitive data — in `CLAUDE.md`, with `AGENTS.md` and
`.agents/rules/project.md` pointing to it. These files SHALL NOT depend on, or name a path in,
a contributor's home directory.

#### Scenario: Fresh checkout
- **WHEN** an agent starts in a fresh clone on a machine with no home-level agent configuration
- **THEN** `CLAUDE.md` gives it the full workflow and rules, and `AGENTS.md` sends opencode and
  Antigravity to the same rules with their tool-name mapping

#### Scenario: No home paths
- **WHEN** the agent rule files are searched for `~/.claude`, `$HOME/.claude` or an absolute
  home path
- **THEN** nothing is found

### Requirement: Committed skills
The chain skills `new-task`, `post-impl-check` and `push-pr` and the OpenSpec skills SHALL be
committed in `.agents/skills/`, and each SHALL be reachable from `.claude/skills/<name>` through
a relative symbolic link. `post-impl-check` SHALL name the CI job that lints and the linters of
the languages this repository contains.

#### Scenario: Skill links resolve
- **WHEN** every entry of `.claude/skills/` is resolved
- **THEN** each is a relative link into `.agents/skills/` whose `SKILL.md` exists

### Requirement: Specialist agents in three harness formats
The repository SHALL define `quality-reviewer`, `security-reviewer` and one implementation agent
per language it contains (`python-ic`, `terraform-ic`, `shell-ic`), each in
`.claude/agents/<name>.md`, `.opencode/agents/<name>.md` and `.agents/agents/<name>/agent.md`.

#### Scenario: Every agent in every harness
- **WHEN** the three agent directories are listed
- **THEN** each of the five agents is present in all three

### Requirement: Dependabot covers every manifest ecosystem
`.github/dependabot.yml` SHALL schedule weekly updates for GitHub Actions and for every
ecosystem with a manifest in the repository that is not pinned on purpose, grouping minor and
patch updates per ecosystem. Exclusions SHALL be stated in the file.

#### Scenario: Manifest coverage
- **WHEN** the repository holds `pyproject.toml`, `.github/openspec-cli/package.json` and a
  `Dockerfile`
- **THEN** Dependabot has `pip`, `npm` and `docker` entries for their directories, plus
  `github-actions`, each with a `<ecosystem>-minor-patch` group

#### Scenario: Deliberate pins excluded
- **WHEN** Terraform configurations pin a provider version as part of the supported toolchain
- **THEN** Dependabot has no `terraform` entry and the file says why

#### Scenario: Pinned runtime image
- **WHEN** a spec fixes the container base image's runtime version
- **THEN** the `Dockerfile` pins that image by digest and the `docker` entry ignores minor and
  major updates of it, so only the digest is refreshed

### Requirement: Lint coverage
CI's `lint` job SHALL lint every language the repository contains: Python with `black`,
`isort` and `flake8`, shell scripts with `shellcheck`, and Terraform with `tofu fmt -check` and
`tflint`. Every action it uses that is added by this change SHALL be pinned to a full commit SHA.

#### Scenario: Lint job on a pull request
- **WHEN** CI runs on a pull request
- **THEN** the `lint` job runs the Python, shell and Terraform linters and passes
