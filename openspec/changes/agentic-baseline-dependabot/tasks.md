# Tasks

## 1. Rules and docs

- [x] 1.1 Add `CLAUDE.md` from the template with a `Project` section, the style table limited to Python, Shell and Terraform, and the lint contract on `ci.yml`'s `lint` job
- [x] 1.2 Add `AGENTS.md`, `.agents/rules/project.md`, `docs/agents/opencode-compat.md` and `docs/agents/antigravity-compat.md`
- [x] 1.3 Add the agent tooling subsection to the README's Development section

## 2. Skills

- [x] 2.1 Run `openspec init --tools claude,opencode,antigravity --scope project` and check the old skill copies and command files are gone
- [x] 2.2 Add `new-task`, `post-impl-check` and `push-pr` to `.agents/skills/` and link every shared skill from `.claude/skills/`
- [x] 2.3 Adapt `post-impl-check`'s lint table, lint reference and test step to this repository

## 3. Agents and settings

- [x] 3.1 Render `quality-reviewer`, `security-reviewer`, `python-ic`, `terraform-ic`, `shell-ic` in the three formats, with the OpenTofu note in `terraform-ic`
- [x] 3.2 Add `.claude/settings.json`, `.claude/hooks/stop-lint-reminder.sh` and `.claude/scripts/base-ref`
- [x] 3.3 Append the template and Terraform ignore lines to `.gitignore`, keeping `*.tfvars` trackable

## 4. Dependabot and CI

- [x] 4.1 Add `.github/dependabot.yml` for github-actions, pip, npm and docker with grouped minor and patch updates, exclusions stated
- [x] 4.2 Add shellcheck and OpenTofu fmt + tflint steps, SHA-pinned, to `ci.yml`'s `lint` job
- [x] 4.3 Add the `shellcheck source=` directive to `examples/run.sh`
- [x] 4.4 Run `actionlint`, `shellcheck`, `tofu fmt -check -recursive`, `tflint --recursive` and the Python linters locally
- [x] 4.5 Pin the `Dockerfile` base image by digest, limit the docker entry to digest updates, add a cooldown to every entry
- [x] 4.6 Exempt emulated GCP network ranges from the personal-data rule in `CLAUDE.md` and `security-reviewer`

## 5. Harness follow-ups

- [x] 5.1 Write the opencode agents in the 2.x format (`steps`, `permissions` edit deny for the reviewers)
- [x] 5.2 Make the Stop hook print a JSON `systemMessage`, list untracked files with `-uall` and follow renames
- [x] 5.3 Drop allow rules that can run repository code; narrow the private-range exemption to exact ranges and places
