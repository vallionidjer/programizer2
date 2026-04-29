# CLAUDE.md — {{PROJECT_NAME}} orchestration invariants

> Auto-loaded every session. Kept intentionally short. Full orchestration procedure + territory cheat sheet live in `.claude/rules/orchestration.md` (always loaded). Per-territory conventions live in sibling rule files that load on path match. On-demand procedures live in `.claude/skills/`.

## 3-layer source-of-truth model

| Layer | What | Who maintains | Where |
|---|---|---|---|
| **1. Target** | What should exist + why (specs, external docs, product requirements) | **User** — via whatever external authoring tool fits (docs repo, claude.ai web round-trips, design docs, spec files) | `{{LAYER_1_PATH}}` (optional — projects without an external target layer leave this empty) |
| **2. Runtime state** | What exists NOW + decisions + progress | **`{{SCRIBE_AGENT}}`** (hook-enforced write fence) | `state/` |
| **3. Code** | Source files | Engineer agents | {{LAYER_3_PATHS}} |

Closed loop: engineers write code → audit lenses fan out in parallel → scribe maintains Layer 2 → (optionally) user periodically feeds Layer 2 back into Layer 1 authoring tools.

## Repo layout

{{REPO_LAYOUT_BLOCK}}

Always use `git -C <path>` to target the right repo when working across multiple repos. `cd X && Y` chains are auto-approved by the Bash permission gate (`.claude/hooks/bash-permission-gate.py`) — but the in-place flag is preferred for reviewer clarity.

## Agent roster

**Two-track dispatch** (see `.claude/rules/orchestration.md` for the taxonomy).

- **Engineers** — full engineer + 4-lens audit + scribe (the default for ALL engineer-territory changes, no "too small to audit" exemption): {{ENGINEER_AGENTS_LIST}}
- **Post-commit audit lenses** (fire in parallel after every engineer-track commit): `correctness-auditor`, `security-auditor`, `performance-auditor`, `test-quality-auditor`
- **Git historian** (read-only, reconciles git ↔ narrative across all tracked repos): `git-historian`. Produces report; main-chat forwards to scribe for persistence if needed.
- **Scribe** (exclusive Layer 2 write fence, git-enabled): `{{SCRIBE_AGENT}}`

## Where the rest lives

- **Orchestration default + territory cheat sheet + never-do list** → `.claude/rules/orchestration.md` (always loaded)
- **Per-territory conventions** → `.claude/rules/backend.md`, `frontend.md`, `infra.md`, `cicd.md`, `state.md` (load on path match). Only rules for enabled territories ship active; the rest are in `_examples/`.
- **Session freshness** → injected by `.claude/hooks/session-start-context.sh` on every SessionStart (git HEADs per tracked repo, last session tail, top unblocked tasks)
- **Bash permission gate** → `.claude/hooks/bash-permission-gate.py` classifies every Bash tool call at three levels: **allow** (auto-approve; read-only / local-effect), **ask** (force a prompt; workflow-destructive like `git push`, `terraform apply`, `rm -rf <path>`), **deny** (HARD-DENY, not overridable; reserved for opaque-code exec, privilege escalation, and `rm -rf /` literal). Handles `cd X && Y` chains, variable prefixes, `git -C` + `terraform -chdir=`, fd redirects. `settings.deny` still wins. See `.claude/rules/orchestration.md` §"Shell idioms" for the full taxonomy.
- **Cost-guard hook** → `.claude/hooks/cost-guard.sh` emits a `COST GUARD` `additionalContext` banner on cost-sensitive Bash commands (terraform apply/destroy, `aws lambda invoke`, `aws bedrock-runtime invoke-model`, `docker push`, `aws ecr batch-delete-image`, `aws ec2 run-instances`, etc.). Non-blocking — augments the permission gate.
- **Project config** → `.claude/project.json` (written by `/init`) tells the hooks and scribe which repos are tracked, what the scribe agent is called, which territories are active, and what the load-bearing paths are.
- **Layer 2 state** → `state/SYSTEM_STATE.md`, `state/STATUS_UPDATE.md`, `state/DECISIONS_APPEND.md`, per-territory `state/*_STATE.md` (only for enabled territories), `state/tasks.md` (cross-session task queue; top 5 surface at SessionStart).
- **Setup** → If this is a fresh template clone, run `/init` to populate `.claude/project.json`, stamp your project name into CLAUDE.md, and scaffold the `state/*` files for your chosen territories. The SessionStart hook nags if `.claude/project.json` is missing.

## Hard invariants

- **Decisions from source, never memory**: if your project uses a binding-decisions log (`state/DECISIONS_APPEND.md` or `state/ADR/`), always read from it. Never rely on embedded knowledge. Weakening a binding decision is a P0 finding.
- **State write fence (hook-enforced)**: main chat cannot write `state/**`. Only the scribe (`{{SCRIBE_AGENT}}`) can.
- **Bash gate is source of truth for auto-approve**: if you add a command to `.claude/settings.json` permissions.allow, also extend the gate's SAFE_ALWAYS set (or the relevant per-command classifier) in `.claude/hooks/bash-permission-gate.py`. If you extend the gate's SAFE list without also vetting settings.deny, you risk widening the auto-approve surface. `settings.deny` always wins over the gate.
- **Audit Pass 2 is mandatory after any fix commit**: main-chat cannot declare fixes "surgical enough" to skip re-audit. After Pass 1 findings → fix → Pass 2 → STOP and wait for operator decision (ACCEPT / ITERATE / REVERT). Scribe Mode A is blocked until operator has chosen ACCEPT. See `.claude/rules/orchestration.md` §Audit iteration discipline.
- **Layer 1 is human-owned**: if you configured an external target layer (regulatory docs, product specs, etc.), treat those files as user territory. Do not write to them directly from agents; do not paraphrase from memory. Read them live or defer.
