---
name: post-impl-check
description: Run linters, tests, a dev-rules pass and two parallel review agents (quality + security) on the current branch diff of this repository, fixing and iterating until clean (max 5 attempts per phase), then chain into push-pr. Use when the user says the work is "done", "ready", "let's review", invokes /post-impl-check, or automatically after /opsx:verify. Do NOT use during active implementation.
---

# post-impl-check — verify before push

This repository's own copy of the gate: it needs nothing from the user's home directory. It is
idempotent.

## Step 1 — Scope

```
BASE="$(git merge-base HEAD "$(.claude/scripts/base-ref)")"
git diff --name-only "$BASE"...HEAD
git status --porcelain
```

Bucket the changed files: Python (`.py`), Shell (`.sh`, `.bash`), Terraform (`.tf`, `.tfvars`,
run with OpenTofu here), and OpenSpec — the changes this branch adds or edits:

```
{ git diff --name-only "$BASE" -- ':/openspec/changes/'
  git ls-files --others --exclude-standard --full-name -- ':/openspec/changes/'; } |
  sed -n 's|^openspec/changes/\([^/]*\)/.*|\1|p' | grep -vx archive | sort -u
```

## Step 2 — Lint per bucket (from the repository root)

| Bucket | Auto-fix | Verify |
|---|---|---|
| Python | `black .`, `isort .` | `flake8 .` |
| Shell | — | `git ls-files -z '*.sh' '*.bash' .claude/scripts/base-ref \| xargs -0 -r shellcheck` |
| Terraform | `tofu fmt -recursive` | `tofu fmt -check -recursive`, `tflint --init`, `tflint --recursive` |
| OpenSpec | — | `openspec validate <change> --strict` |

The `lint` job in `.github/workflows/ci.yml` is the reference: run what it runs (Python lint
configuration comes from `pyproject.toml` and `.flake8`). Fix what the
verifiers report and re-run, **at most 5 iterations per bucket**. Still failing → stop, report,
do not push. Never silence a rule (`# noqa`, `//nolint`, `# shellcheck disable`) unless it is
demonstrably wrong for that line, and say so.

## Step 3 — Tests

Run the smallest suite that exercises the diff with `pytest` (CI's `test` job runs
`pytest -q --cov=minis3ns`). A change to a wire format or a client-facing API also runs
`pytest -q tests/conformance -m conformance`; a change to the Terraform generators or the IaC
fixture also runs the `tests/tofu/` apply / no-drift plan / destroy cycle against a local
emulator, as CI's `iac` job does. Fix and re-run, at most 5
attempts; still failing → stop and report.

## Step 4 — Dev-rules pass (inline)

Re-read the diff against the development rules in `CLAUDE.md` (Clean Architecture, SOLID, Clean
Code, KISS). Fix clear violations; list judgment calls for the user. Grep the diff, the OpenSpec
change folder and the commit messages for personal or sensitive data as `CLAUDE.md` defines it.

## Step 5 — Dual review (two subagents, in parallel)

Spawn `quality-reviewer` and `security-reviewer` **in one message** so they run concurrently, in
the foreground, without a team name. Reviewing the diff yourself does not count: you wrote it.
Their prompt gives only what their definitions cannot know: the scope (`git diff
"$BASE"...HEAD` plus uncommitted changes — let them read it), the branch's OpenSpec
`proposal.md` and delta specs as acceptance criteria (each WHEN/THEN scenario needs a test or an
explicit check, else MEDIUM), and any WARNING from `/opsx:verify`.

| Severity | Action |
|---|---|
| HIGH / MEDIUM | Fix, re-run linters and tests, tell the user what changed. |
| LOW / NIT | Ask the user before changing. |
| INFO | Mention only. |

## Step 6 — Mark success

Only when every phase is clean:

```
touch "$(git rev-parse --absolute-git-dir)/.claude-post-impl-ok"
```

The marker is per worktree and never tracked. Report one line per phase and the files auto-fixes
touched.

## Chain

- Marker written → invoke `push-pr` without asking.
- Marker not written → stop the chain, report what is unresolved, state that nothing was pushed.
- The user opted out ("just the check", "don't push") → stop here.
