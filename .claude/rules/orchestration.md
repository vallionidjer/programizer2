# Orchestration defaults

> Always loaded (no `paths:` scope). This is the gate-before-first-action rule: parallel fan-out + 4-lens audit + scribe follow-through. Per-territory detail lives in sibling rule files that load on path match.

## Repo layout

Projects configure their repo layout via `.claude/project.json` (`tracked_repos` array). Two common shapes:

- **Monorepo**: single repo at cwd. One entry in `tracked_repos` with `path: "."`.
- **Multi-repo**: several independent git repos co-located inside one local tree (typical: orchestration/state repo at root, app repo at `app/`, infra repo at `infrastructure/`). Subdirectory checkouts are gitignored at the root so the orchestration repo only tracks `state/`, `.claude/`, `CLAUDE.md`, etc.

The `tracked_repos` config drives:
- Which repos the `session-start-context.sh` hook summarises at session open
- Which repos the `git-drift-detector.sh` scans for orphan commits
- Which repos the `subagent-stop-receipt.py` hook verifies claimed commits against
- Which repos the `precompact-gate.py` checks for dirty / ahead-of-narrative state

**Shell idiom — always use `git -C <path>`** to scope commands to the right repo. In-place flags are preferred for reviewer clarity:

| Instead of | Use |
|---|---|
| `cd /repo && git show X` | `git -C /repo show X` |
| `cd /path && terraform plan` | `terraform -chdir=/path plan` |
| `cd /path && pytest` | `pytest --rootdir=/path` or `pytest -c /path/pyproject.toml` |
| `cd /path && make target` | `make -C /path target` |

**Scribe scope (exclusive):** scribe commits ONLY to the orchestration/state repo (the one containing `state/`). The scribe's write fence (`.claude/hooks/state-write-fence.sh`) only protects `state/**` on that repo; scribe never touches engineer repos.

**Engineer scope:** each engineer agent commits only to its designated repo/path per `.claude/project.json`. See the per-territory rule files for the exact boundaries.

## Default pattern for non-trivial code tasks

1. Read `state/SYSTEM_STATE.md` to understand current state. (The SessionStart hook already injected a freshness summary — HEAD commits, last session tail, top unblocked tasks.)
2. Identify which territories the task spans (backend / frontend / infra / cicd — often one, sometimes multiple).
3. **If multiple territories: fan out engineers in PARALLEL.** Single message, multiple Agent tool calls. Never spawn sequentially and pivot back to user between spawns.
4. Each engineer reads Layer 1 (if configured) + Layer 2 for its domain, implements, tests, commits.
5. **After EACH commit, fire the 4 audit lenses in parallel** (single message, 4 Agent calls):
   - `correctness-auditor` — logic, decision-log compliance, defense-in-depth
   - `security-auditor` — OWASP web/LLM, secrets, tenant isolation, killswitch integrity
   - `performance-auditor` — cold start, budget compliance, hot paths, model routing cost
   - `test-quality-auditor` — tests actually test behavior, mocks not hiding bugs, coverage gaps
6. If ANY lens finds P0/P1 issues → send findings back to the relevant engineer, re-commit, re-audit.
7. Once ALL 4 lenses are clean → fire the scribe (Mode A — per-commit update) to maintain Layer 2.
8. At session end → fire scribe (Mode B — session narrative) to finalize `state/sessions/YYYY-MM-DD-sessionN.md`.

**Exception**: for ambiguous architecture tasks, use a read-only planner subagent to critique the proposal BEFORE dispatching engineers.

## Audit iteration discipline

> The audit loop has a known failure mode: `commit → Pass 1 audit → fix commit → scribe (no Pass 2)` with a justification like "fixes are surgical", "tests lock them in", or "main-chat self-verified". This is a judgment-skip the operator cannot validate. Pass 2 is mandatory, and every post-Pass-2 pass gates on the operator. No exceptions.

### The rule

After ANY commit that qualifies for audit (Track 1 scoped 3-lens OR Track 2 full 4-lens):

1. **Pass 1** — fire every appropriate lens in parallel. MANDATORY.
2. If Pass 1 returns CLEAN (no P0/P1/P2 — only P3 or observation-grade findings): proceed directly to scribe Mode A. No operator gate needed. P3 findings MAY be surfaced to the operator as a courtesy or bundled into `state/tasks.md`; they do not block scribe.
3. If Pass 1 returns P0/P1/P2 findings: draft a fix commit. Engineer territory → dispatch the relevant engineer subagent. Track 1 → main-chat direct. Territory rules always apply.
4. **Pass 2** — fire THE SAME lens set on the fix commit. MANDATORY. "Self-verified via tests", "fixes are surgical", "lock-in tests added", "main-chat eyeballed the diff" are NOT substitutes for Pass 2.
5. After Pass 2 completes: STOP. Summarise findings to the operator. Wait for an explicit operator decision:
   - **(a) ACCEPT** — remaining findings (if any) get bundled into a T-numbered deferral entry in `state/tasks.md`. Scribe Mode A fires.
   - **(b) ITERATE** — draft another fix commit → Pass 3 → back to the operator gate. Repeat Pass N until operator says ACCEPT or REVERT.
   - **(c) REVERT** — operator vetoes the whole work unit. Main-chat reverts all commits in this unit. No scribe fire.
6. The operator gate fires at every pass ≥ 2. There is no upper bound on iterations; the operator terminates the loop.
7. Scribe Mode A (Layer 2 write) is BLOCKED until EITHER Pass 1 was clean, OR the operator explicitly chose path (a) ACCEPT at a post-Pass-2 gate.

### Escape hatch for near-trivial changes

The only case where `commit → scribe` without audit is permitted is **documentation-only changes** — README.md at the orchestration repo root, `docs/`, pure comment fixes inside scripts. This is documented below under "Track 1".

## Territory cheat sheet

When a task touches a territory, the corresponding rule file in `.claude/rules/` auto-loads on first matching file read.

| Territory | Trigger globs | Owner agent | Key constraint |
|---|---|---|---|
| **Backend** | `**/*.py`, `Dockerfile`, `pyproject.toml`, `requirements*.txt` (or your project's language equivalents) | `backend-engineer` | Tests are the contract. Never weaken them. |
| **Frontend** | `**/*.tsx`, `**/*.jsx`, `**/package.json`, `**/vite.config.*` | `frontend-engineer` | Sanitize every rendered LLM output. Accessibility is non-negotiable. |
| **Infra** | `**/*.tf`, `**/*.tfvars`, `infrastructure/**` | `infra-engineer` | IAM least-privilege. Cross-workstream specs live in `state/INFRA_STATE.md`. |
| **CI/CD** | `.github/**`, `.pre-commit-config.yaml`, `sonar-project.properties`, `.snyk`, `.gitattributes` | `cicd-engineer` | Actions pinned to SHA digests, not floating tags. |
| **Layer 2 state** | `state/**` | `{{SCRIBE_AGENT}}` (exclusive) | Main-chat writes **blocked by PreToolUse hook**. |

## Dispatch taxonomy — two tracks

Every task routes to exactly one of two tracks. Routing is an upstream decision, made before any subagent spawns.

### Track 1 — Main-chat orchestration (dispatch-free)

Main chat handles these files directly (no engineer subagent). Audit posture depends on which subdirectory:

- `.claude/**` — rules, hooks, skills, agent definitions, settings — **scoped 3-lens audit required** (see below)
- `CLAUDE.md` at orchestration repo root — **scoped 3-lens audit required**
- `.gitignore`, `.gitattributes`, `README.md` at the orchestration repo root — **docs-only, no audit**
- `scripts/` helpers — if touching logic, scoped 3-lens audit applies; if docstring-only, no audit
- `docs/` at orchestration repo root — **docs-only, no audit**
- Any cross-cutting orchestration file that spans multiple workstreams

**Scoped 3-lens audit scope**: for `.claude/**` + `CLAUDE.md` + logic-bearing files under `scripts/`, main chat fires THREE audit lenses in parallel AFTER committing:

- **correctness-auditor** — scoped to orchestration correctness (rules coherent? broken cross-refs? dispatch taxonomy exhaustive? no orphan agent refs?)
- **security-auditor** — scoped to orchestration security (write-fence integrity, hook wiring, shell injection in hook scripts, agent-memory boundary)
- **test-quality-auditor** — scoped to orchestration tests (`scripts/test-hooks.sh` integrity, agent/roster/settings coherence)

**performance-auditor is SKIPPED** for orchestration territory — markdown rules and config files have no runtime perf to audit. This is a genuine 3-lens audit.

Pure documentation paths (README.md, docs/) get no audit.

### Track 2 — Full engineer + 4-lens audit (the default for engineer territory)

Engineer territory = any change to paths owned by a territory rule. Full dispatch: appropriate engineer subagent → 4-lens parallel audit (correctness + security + performance + test-quality) → scribe Mode A.

This is the default for EVERY engineer-territory commit. There is no "this is too small to audit" exemption. Even a one-line typo fix in a test docstring goes through the full pipeline. Rationale: an operator (especially non-engineers) cannot reliably distinguish "trivially safe" from "subtly broken"; the audit tax is cheap relative to the cost of a silent regression.

### Scribe territory (scribe-only, hook-enforced regardless of track)

- `state/**`
- `.claude/agent-memory/{{SCRIBE_AGENT}}/**`

The state-write fence hook blocks non-scribe writes to `state/**`. Other `.claude/agent-memory/<agent>/**` directories are that agent's own memory, owned by that agent.

### Pre-dispatch check

Before spawning anything, do this 30-second check:

1. State the exact file(s) that will be touched.
2. Match against the territory lists above.
3. **Files are main-chat territory** → main chat writes directly. Audit posture:
   - For `.claude/**`, `CLAUDE.md`, or logic-bearing `scripts/*` → fire the scoped 3-lens audit (correctness + security + test-quality; performance is skipped).
   - For plain `docs/**`, `README.md`, `.gitignore`, `.gitattributes`, or docstring-only `scripts/*` → no audit needed; documentation-only.
4. **Files are engineer territory** → dispatch engineer (parallel fan-out if multi-territory) + 4-lens audit + scribe. No exemption for "small" changes.
5. **Files are scribe territory** → spawn the scribe.

## What the main chat never does

- **Parallel not sequential**: never spawn one engineer, wait, pivot to the user, spawn another. Single message, multiple Agent calls.
- **Audit follow-through**: never dispatch an engineer without the 4-lens audit follow-up.
- **Conscious-skip Pass 2**: never declare a fix commit "surgical enough" to skip re-audit. Pass 2 is mandatory per §Audit iteration discipline.
- **Scribe before operator gate**: never fire scribe Mode A after a post-Pass-2 state until the operator has explicitly chosen ACCEPT / ITERATE / REVERT. Scribe is the Layer 2 write fence; firing it early launders findings into "closed" state.
- **Scribe follow-through**: never skip the scribe after the operator has chosen ACCEPT at a gate (or after a clean Pass 1).
- **Decisions from memory**: never rely on embedded knowledge of binding decisions. Always read from `state/DECISIONS_APPEND.md` or whatever log your project uses.
- **State writes**: never edit `state/*.md` directly. The PreToolUse hook enforces this.

## Shell idioms

A PreToolUse Bash permission gate at `.claude/hooks/bash-permission-gate.py` parses command chains and classifies at three levels:

1. **allow** — auto-approve, no prompt. For read-only / local-effect commands.
2. **ask** — force a prompt so the operator can approve case-by-case. For workflow-destructive ops: `git push`, `terraform apply`, `aws <verb>-item/put/delete/invoke`, `rm -rf <path>`, `npm install`, `cp`/`mv` to load-bearing paths.
3. **deny** — HARD-DENY, not overridable. Reserved for catastrophic or opaque-code cases: `sudo`/`su`/`doas`/`pkexec`/`runuser`/`gosu`/`machinectl`/`chroot`, `bash -c 'code'`, `python -c 'code'`, `node -e`, `eval`, `exec`, and the literal `rm -rf /`.

Unknown commands fall through to normal permission flow. The gate does NOT override `permissions.deny`.

**The gate is the source of truth for "what's safe to auto-run."** If you add a command to `permissions.allow` in `.claude/settings.json`, also extend the gate's `SAFE_ALWAYS` set or per-command classifier.

**Never do**:
- `bash -c '…'`, `sh -c '…'`, `eval '…'`, `python -c '…'` — opaque code; DENIED.
- `sudo …`, `su …`, `doas …` — privilege escalation; DENIED.
- `$(aws …)` or backticks at top level — command substitution is opaque; gate returns UNKNOWN and the prompt fires.
- `> /etc/…`, `> ~/.ssh/…`, `> /usr/…` — unsafe redirect targets; UNKNOWN (prompt). `> /tmp/…` and `> /dev/null` are allowed.

For multi-step scripts, put them in `scripts/` rather than chaining on the command line.

Debug the gate's verdict on any command: `BASH_GATE_DEBUG=1` traces atom-level classification to stderr.

## Binding decisions reference

Your project decides its own binding-decisions convention. This template ships with two ready-made options:

- **DEC-numbered log** at `state/DECISIONS_APPEND.md` — sequential numbered decisions with rationale / rejected alternatives / why it matters. Suited for fast-moving products with many in-flight decisions.
- **ADR log** at `state/ADR/NNNN-title.md` — one Markdown file per Architecture Decision Record (Nygard-style). Suited for architecture-heavy projects.

The `/init` skill asks which you prefer. Either way, **all logged decisions are binding** — weakening a decision is a P0 finding unless the decision was explicitly rescinded (which must itself be a new decision entry).
