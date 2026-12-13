# Proposal

## Why

minis3ns has OpenSpec but no agent rules of its own: its workflow, development rules and review
agents live only in a contributor's home configuration, so a fresh checkout, another harness
(opencode, Antigravity) or a CI agent works without them. Dependencies are bumped by hand, and
the shell script and Terraform configurations are not linted by CI.

## What Changes

- Add self-contained agent rules: `CLAUDE.md` (project facts, workflow phases, diff base,
  development rules, style for Python, Shell and Terraform, specialist agents, PR discipline, no
  personal or sensitive data), `AGENTS.md`, `.agents/rules/project.md` and the opencode /
  Antigravity compatibility notes under `docs/agents/`.
- Commit the chain skills (`new-task`, `post-impl-check`, `push-pr`) and the OpenSpec skills
  project-scoped in `.agents/skills/`, each linked from `.claude/skills/`. The duplicated
  OpenSpec skill copies under `.claude/skills/` and `.opencode/skills/` and the `/opsx` command
  files, which OpenSpec 2.x no longer generates, are replaced by that layout.
- Add `quality-reviewer`, `security-reviewer`, `python-ic`, `terraform-ic` and `shell-ic` agents
  in the Claude Code, opencode and Antigravity formats.
- Add `.claude/settings.json` (permissions and a Stop-hook lint reminder),
  `.claude/scripts/base-ref`, and ignore rules for local agent state.
- Add `.github/dependabot.yml`: weekly GitHub Actions, pip, npm (the pinned OpenSpec CLI) and
  Docker updates, minor and patch grouped per ecosystem.
- Extend the `lint` job of `ci.yml` with `shellcheck` and OpenTofu `fmt` + `tflint`.
- Document the agent tooling in the README's Development section.

## Capabilities

### New Capabilities

- `agent-tooling`: the repository carries its own agent rules, skills and specialist agents for
  every supported harness, keeps every dependency manifest under Dependabot, and lints every
  language it contains in CI.

### Modified Capabilities

None.

## Impact

- No runtime code changes; the emulator, its API and its tests are untouched.
- CI: the required `lint` check gains shell and Terraform steps.
- GitHub: Dependabot starts opening weekly PRs once this merges.
