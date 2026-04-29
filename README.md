# programizer

A **Claude Code orchestration template** for building non-trivial software with an AI agent swarm that audits its own work, maintains its own runtime state, and refuses to launder reality.

This is not a starter kit for apps. It's the scaffolding that sits *around* your app — the hooks, agents, rules, and discipline that turn Claude Code from "a smart autocomplete" into "a team that can ship production software with a non-programmer operator in the loop."

---

## Table of contents

1. [What is programizer?](#1-what-is-programizer)
2. [Who is this for?](#2-who-is-this-for)
3. [Quick start — clone → /init → first commit](#3-quick-start)
4. [The 3-layer mental model](#4-the-3-layer-mental-model)
5. [Architecture — what's in `.claude/`?](#5-architecture)
6. [The daily flow — how a change gets made](#6-the-daily-flow)
7. [The audit discipline](#7-the-audit-discipline)
8. [Hook reference](#8-hook-reference)
9. [Agent reference](#9-agent-reference)
10. [Commands you'll actually run](#10-commands-youll-actually-run)
11. [Customization — turning the template into your project](#11-customization)
12. [Pulling updates from upstream programizer](#12-pulling-updates-from-upstream)
13. [Troubleshooting](#13-troubleshooting)
14. [FAQ](#14-faq)
15. [Design decisions — why the pieces exist](#15-design-decisions)
16. [License](#16-license)

---

## 1. What is programizer?

programizer is a batteries-included Claude Code setup for teams (or solo operators) who want:

- **AI-authored code that gets audited before it lands.** Every engineer-territory commit fires a 4-lens parallel audit (correctness + security + performance + test-quality). Findings block the commit until fixed. Pass 2 is mandatory after any fix.
- **A truthful record of what the AI actually did.** A dedicated scribe agent maintains `state/` — per-territory file state, per-session narratives, a binding-decisions log. The scribe is hook-fenced: nobody else can write to `state/`.
- **Permission gates that understand real shell commands.** The bash-permission-gate classifies `cd X && git push && terraform apply` as three atoms, catches the `terraform apply`, and prompts. `rm -rf /` is hard-denied. `bash -c 'opaque code'` is hard-denied. `git status` auto-approves.
- **Cost guardrails.** A cost-guard hook prints a banner before any command that could incur real dollars (`terraform apply`, `aws lambda invoke`, `docker push`, `aws bedrock-runtime invoke-model`).
- **Narrative-vs-git drift detection.** At every SessionStart, the drift-detector scans git commits against the scribe's narrative and flags orphans (commits the scribe missed).
- **A pre-compaction gate.** If you try to `/compact` while your session file is behind git, the gate blocks until the scribe catches up — so compaction doesn't delete context that was never recorded.

It's opinionated. It's a lot of pieces. The **point** is that the operator — possibly not a programmer — can trust that what's in the code and in `state/` matches what actually happened, without hand-auditing every commit.

---

## 2. Who is this for?

- **Solo founders** building a product with Claude Code as the primary engineer. You can't audit every line; the audit swarm does it for you.
- **Teams using Claude Code on non-trivial projects** where narrative drift ("who decided X, when, why?") becomes a real problem after ~10 sessions.
- **Anyone who has felt the pain of** "the model said the test passes but the test was mocking the thing under test" or "the model claims the commit exists but it never landed" or "the model's commit message doesn't match the diff."

If you're writing a throwaway script in one session, this template is overkill. If you're shipping anything that another human will depend on, it pays for itself in the first session where a bug would have shipped silently.

---

## 3. Quick start

```bash
# 1. Clone the template as your new project.
git clone --depth=1 https://github.com/vallionidjer/programizer2.git myproject
cd myproject

# 2. Remove the upstream git history and start fresh.
rm -rf .git
git init -b main

# 3. Open this directory in Claude Code.
#    (claude-code or whichever launcher you use.)

# 4. In Claude Code, run the init skill:
/init

# 5. Answer the questions:
#    - Project name, slug, description
#    - Repo layout (monorepo / multi-repo)
#    - Territories in scope (backend / frontend / infra / cicd)
#    - Audit posture (full 4-lens / 3-lens scoped / off)
#    - Decisions-log style (DEC / ADR / off)
#    - External target layer (none / docs-dir / external-sync)
#    - GitHub org, main branch, scribe agent name

# 6. /init stamps placeholders, deletes unused territory files, and drops
#    an initial commit. Review the diff with:
scripts/review-changes.sh --full

# 7. When ready, wire up your remote and push:
gh repo create myproject --private           # or use the GitHub UI
git remote add origin git@github.com:you/myproject.git
git push -u origin main
```

After that, open a new Claude Code session in `myproject/`. The SessionStart hook will inject project context (HEADs per tracked repo, last session tail, top unblocked tasks) into the first turn. Start your first task — Claude Code dispatches the right engineer, fires the 4 audit lenses after each commit, and fires the scribe once clean.

---

## 4. The 3-layer mental model

Every piece of knowledge in your project lives in exactly one of three layers:

| Layer | What | Who owns it | Where |
|---|---|---|---|
| **1. Target** | What should exist + why | **You** (or your team) — via any authoring tool | `external-docs/`, `docs/`, a specs repo, claude.ai web — configurable in `.claude/project.json` |
| **2. Runtime state** | What exists NOW + decisions + progress | **The scribe agent** | `state/` — this repo |
| **3. Code** | Source files | **Engineer agents** | Configured per territory in `.claude/project.json` |

**The loop:**
1. Engineers read Layer 1 + Layer 2 → write Layer 3.
2. Auditors read Layer 1 + Layer 2 + Layer 3 → catch drift.
3. Scribe reads Layer 3 diff + Layer 1 → writes Layer 2.
4. You periodically feed Layer 2 back into your Layer 1 authoring tool → regenerate Layer 1 to absorb accumulated drift.

**Why three layers?** Because the gap between "what we planned" (Layer 1) and "what got built" (Layer 3) is where most software lies live. Layer 2 is the honest mirror in between. Without it, the AI happily tells you "DONE" when the code shows "PARTIAL," and six sessions later you're debugging a feature nobody ever finished.

Layer 1 is **optional**. Many projects start without one and add it later (e.g., once the product spec matters enough to write down formally).

---

## 5. Architecture

### Directory map

```
<your project root>/
├── CLAUDE.md                          # Auto-loaded every session. Orchestration contract.
├── README.md                          # This file. Your operational runbook.
├── LICENSE                            # MIT by default.
├── .gitignore                         # Sensible defaults for multi-repo layouts.
├── .gitattributes                     # LF normalization.
│
├── .claude/
│   ├── project.json                   # Written by /init. Source of truth for paths + config.
│   ├── settings.json                  # Hook wiring + permissions allow/deny.
│   ├── settings.local.json            # Per-user overrides (gitignored).
│   │
│   ├── hooks/                         # PreToolUse / PostToolUse / SessionStart hooks.
│   │   ├── bash-permission-gate.py    # Classifies Bash commands → allow/ask/deny.
│   │   ├── cost-guard.sh              # Banner on cost-sensitive commands.
│   │   ├── git-drift-detector.sh      # SessionStart: flag orphan commits.
│   │   ├── precompact-gate.py         # PreCompact: block if scribe is behind.
│   │   ├── session-start-context.sh   # SessionStart: inject HEADs + tasks.
│   │   ├── state-write-fence.sh       # PreToolUse: only scribe writes state/.
│   │   ├── subagent-stop-receipt.py   # SubagentStop: verify claimed commits.
│   │   └── _examples/
│   │       └── sync-external-docs.sh.example  # Opt-in Layer 1 sync hook.
│   │
│   ├── rules/                         # Load on path match.
│   │   ├── orchestration.md           # Always loaded. The big one.
│   │   ├── state.md                   # On state/** — scribe territory rules.
│   │   ├── backend.md                 # On **/*.py etc.
│   │   ├── frontend.md                # On **/*.tsx etc.
│   │   ├── infra.md                   # On **/*.tf etc.
│   │   └── cicd.md                    # On .github/** etc.
│   │
│   ├── agents/                        # Agent definitions.
│   │   ├── backend-engineer.md
│   │   ├── frontend-engineer.md
│   │   ├── infra-engineer.md
│   │   ├── cicd-engineer.md
│   │   ├── correctness-auditor.md
│   │   ├── security-auditor.md
│   │   ├── performance-auditor.md
│   │   ├── test-quality-auditor.md
│   │   ├── state-historian-masterbot.md   # The scribe.
│   │   ├── git-historian.md
│   │   └── runtime-verifier.md
│   │
│   ├── skills/
│   │   └── init/
│   │       └── SKILL.md               # /init — first-run setup.
│   │
│   └── agent-memory/                  # Per-agent persistent memory (gitignored per-project).
│
├── state/                             # LAYER 2. Scribe-fenced.
│   ├── README.md                      # 3-layer architecture explainer.
│   ├── SYSTEM_STATE.md                # Global narrative.
│   ├── STATUS_UPDATE.md               # Per-workstream rollup.
│   ├── DECISIONS_APPEND.md            # Binding decisions log (or ADR/).
│   ├── BACKEND_STATE.md               # Per-file backend detail.
│   ├── FRONTEND_STATE.md              # (only if enabled)
│   ├── INFRA_STATE.md                 # (only if enabled)
│   ├── CICD_STATE.md                  # (only if enabled)
│   ├── tasks.md                       # Cross-session task queue.
│   └── sessions/
│       ├── README.md                  # Session file schema.
│       └── YYYY-MM-DD-sessionN.md     # Per-session narratives.
│
└── scripts/
    ├── sync-from-upstream.sh          # Pull updates from upstream programizer.
    ├── strip-rules.sh                 # Brand-strip pipeline (edit to customize).
    ├── review-changes.sh              # git diff, made human-readable.
    └── test-hooks.sh                  # Hook smoke-test harness.
```

### The 3 Claude Code extension types in this template

programizer uses three Claude Code primitives. If you've never encountered them:

- **Hooks** are shell/Python scripts that fire on specific events (SessionStart, PreToolUse on `Write|Edit`, SubagentStop, PreCompact). They can inject context, gate tool calls, or emit banners. Configured in `.claude/settings.json`.
- **Agents** are Markdown files that define a named subagent with a scoped system prompt + tool allowlist. When main-chat invokes `Agent(subagent_type="backend-engineer", ...)`, that agent spawns with its own context. Defined in `.claude/agents/*.md`.
- **Skills** are Markdown files that define a `/slash-command`. When the operator types `/init`, Claude reads `SKILL.md` and follows its instructions. Defined in `.claude/skills/<name>/SKILL.md`.

programizer ships 7 hooks, 11 agents, 1 skill (`/init`). All of them read `.claude/project.json` at invocation time, so they adapt to your configuration without editing the template files.

---

## 6. The daily flow

Here's what a typical change looks like, end-to-end:

### Scenario — add a new API endpoint

You tell Claude Code: "Add a POST /invoice endpoint that accepts a JSON body and persists it to DynamoDB."

**Step 1 — Main-chat routing (~5 seconds).**
Main chat reads `state/SYSTEM_STATE.md` (already injected via the SessionStart hook), identifies that the task spans backend (handler code) + infra (new DynamoDB table column, possibly IAM update). It fires `backend-engineer` + `infra-engineer` in **parallel** — single message, two `Agent` tool calls.

**Step 2 — Engineers work independently.**
Each engineer reads `.claude/project.json` for their territory paths, reads `state/BACKEND_STATE.md` / `state/INFRA_STATE.md`, reads the relevant `state/DECISIONS_APPEND.md` entries, reads the actual code, writes the change, runs its tests.

Each commits independently. Let's say both commits land: `abc1234` (backend) and `def5678` (infra).

**Step 3 — 4-lens parallel audit (~30-60 seconds per commit).**
After each commit, main-chat fires the 4 auditors **in parallel** — single message, four `Agent` tool calls.

- `correctness-auditor` reads the diff + code + state files + binding decisions, runs tests fresh, produces a findings table.
- `security-auditor` traces tenant isolation, greps for secrets, verifies fail-closed patterns, produces a findings table.
- `performance-auditor` checks cold-start risk, hot-path allocations, query patterns, produces a findings table.
- `test-quality-auditor` reads new tests in full, asks "if the code were broken would this test still pass?", produces a findings table.

If all 4 return clean → skip to Step 5.

**Step 4 — Fix cycle.**
If any lens has findings, main-chat sends them back to the engineer. Engineer fixes, commits (`xyz9876`), and main-chat fires the **same 4 lenses again** — Pass 2 is mandatory.

After Pass 2, main-chat **stops and waits for the operator** (you). You see the summary: "Pass 2 clean, 2 P3 findings deferred." You choose:
- **ACCEPT** → proceed. P3 findings logged as T-items in `state/tasks.md`.
- **ITERATE** → another fix → Pass 3 → back to this gate.
- **REVERT** → main-chat reverts the whole work unit.

**Step 5 — Scribe fire (~10 seconds).**
Once ACCEPTED (or Pass 1 was clean on first try), main-chat fires `state-historian-masterbot` (the scribe) in Mode A.

The scribe:
- Reads `git show abc1234` and `git show def5678`
- Updates `state/BACKEND_STATE.md` with the new handler entry
- Updates `state/INFRA_STATE.md` with the new table column + IAM note
- Updates `state/STATUS_UPDATE.md` with the backend + infra workstreams
- Appends to the in-progress session file: commit list, files touched, audit results, carry-forward refresh
- If a new cross-workstream decision was made, appends to `state/DECISIONS_APPEND.md`
- Commits its own writes to the orchestration repo
- Pushes (optional, per project config)

**Step 6 — Session end.**
At end-of-session ("wrap up" or you close Claude Code), main-chat fires the scribe in Mode B. The scribe verifies every commit since the baseline is recorded, writes a session-end summary, and flips the session file `IN PROGRESS → FINALIZED`.

**Total time added by the orchestration:** ~90-120 seconds per commit, mostly parallel. In exchange you get: honest test counts, honest state files, auditor-verified defense-in-depth, and a narrative that matches git.

---

## 7. The audit discipline

The audit loop has a specific failure mode to guard against, called **Pass-2 skip**:

> "The fix is surgical. Tests lock it in. I'll skip the re-audit and go straight to scribe."

This feels reasonable. It is always wrong. Here's why:

In real-world Claude Code work, the pattern `commit → Pass 1 findings → fix commit → scribe (no Pass 2)` reliably ships bugs that the Pass 1 audit had already flagged variants of. A non-programmer operator cannot validate that a Pass-2 skip is safe, and neither can main-chat — by construction, the fix is in the same conceptual neighborhood as the original finding, and the audit that would catch a new regression is the one you skipped.

**The rule (from `.claude/rules/orchestration.md` §Audit iteration discipline):**

1. **Pass 1** — fire every appropriate lens in parallel. MANDATORY.
2. If Pass 1 returns CLEAN (no P0/P1/P2, only P3 or observation): proceed to scribe. No operator gate.
3. If Pass 1 has P0/P1/P2: draft a fix commit.
4. **Pass 2** — fire THE SAME lens set on the fix commit. MANDATORY. "Self-verified via tests" is NOT a substitute.
5. After Pass 2: STOP. Wait for operator. Choices: ACCEPT / ITERATE / REVERT.
6. Operator gate fires at every pass ≥ 2.
7. Scribe Mode A is BLOCKED until (Pass 1 clean) OR (operator chose ACCEPT at a post-Pass-2 gate).

### Severity rubric (per auditor)

- **P0** — must fix. Functional regression, binding-decision violation, tenant-isolation leak, secret exposure, budget break, regression-wall tamper.
- **P1** — should fix. Defense-in-depth weakening, overly loose test assertion, hot-path allocation, cache bypass.
- **P2** — note and consider. Code hygiene, dead code, minor naming.
- **P3** — observation only. Style, nice-to-haves, deferred.

P0/P1/P2 trigger a fix cycle. P3 only is "clean enough."

### The one exception

**Documentation-only changes** (README, `docs/`) skip audit. They can't break runtime. Everything else goes through the pipeline, including one-line fixes to test docstrings. An operator can't reliably distinguish "trivially safe" from "subtly broken" — the audit tax is cheap relative to the cost of a silent regression.

---

## 8. Hook reference

Every hook reads `.claude/project.json` at invocation time. All hooks are non-blocking except where noted.

### `bash-permission-gate.py` (PreToolUse: Bash)

Classifies every Bash tool call at three levels:

- **allow** — auto-approve. For read-only / local-effect commands: `ls`, `git status`, `pytest`, `aws sts get-caller-identity`, `terraform plan`, etc.
- **ask** — force a prompt. For workflow-destructive ops: `git push`, `terraform apply`, `aws <verb>-item/put/delete/invoke`, `rm -rf <path>`, `npm install`, `cp`/`mv` to load-bearing paths.
- **deny** — HARD-DENY, not overridable. For opaque-code exec / privilege escalation / catastrophic commands: `sudo`, `bash -c '…'`, `python -c '…'`, `eval`, `rm -rf /`.

Handles command chains (`cd X && Y`), variable prefixes (`FOO=bar cmd`), `git -C` and `terraform -chdir=` wrappers, fd redirects. Parses quotes and strips env/cd wrappers before classifying.

Respects `.claude/project.json` `load_bearing_paths` — destinations to these paths via `>`, `tee`, `cp`, `mv` are classified destructive.

**Debug**: `BASH_GATE_DEBUG=1` traces atom-level classification to stderr.

### `cost-guard.sh` (PreToolUse: Bash)

Emits an `additionalContext` banner on cost-sensitive commands. Non-blocking — just a banner. The permission gate above does the actual approve/deny.

Fires on: `terraform apply/destroy`, `aws lambda invoke`, `aws bedrock-runtime invoke-model`, `docker push`, `aws ecr batch-delete-image`, `aws ec2 run-instances`, `aws ecs/batch` submits, `aws cloudformation delete-stack`, `aws ce get-cost-*`.

If you add new cost-sensitive commands to watch, edit the regex cascade in this file.

### `state-write-fence.sh` (PreToolUse: Write|Edit)

Blocks writes to `state/**` from anyone except the configured scribe agent (default `state-historian-masterbot`; override via `.claude/project.json` `scribe_agent`). If main-chat or any other subagent tries to write, the tool call is denied with a permission decision.

This is hard-enforced. You cannot bypass it by convention; you must route state writes through the scribe.

### `session-start-context.sh` (SessionStart)

Injects a per-session context block into Claude's first turn:

- Per tracked repo: branch, HEAD commit, up to 10 lines of uncommitted changes.
- Most recent session file: tail 20 lines (so you see carry-forward).
- Top 5 unblocked tasks from `state/tasks.md`.
- "Run /init" nag if `.claude/project.json` is missing.

### `git-drift-detector.sh` (SessionStart)

Scans commits from the last 3 days (configurable via `GIT_DRIFT_LOOKBACK_DAYS` env var) across all tracked repos. Flags any commit NOT referenced in any scribe-owned file (`state/sessions/*.md`, `state/AUDIT_LEDGER.md`, `state/tasks.md`).

Output is an advisory warning in the first turn. If orphans are flagged, main-chat typically fires `git-historian` for a deeper reconciliation, then spawns scribe Mode C.

Skips scribe self-referential commits (subject starts with `scribe(`).

### `subagent-stop-receipt.py` (SubagentStop)

When a subagent completes, emits a structured "receipt" into the main chat's next turn: tools used, files edited, key Bash commands, and — critically — **any commit SHA the subagent claimed to create, verified against git ground-truth across all tracked repos.**

Unverified commit SHAs are flagged as potential hallucinations. This catches the "the model says it committed X but it never did" class of silent failure.

### `precompact-gate.py` (PreCompact)

Blocks `/compact` if git has commits the latest session file hasn't captured, or if any tracked repo has uncommitted meaningful changes. Forces the scribe to be fired first.

Non-fatal if the config is absent — allows compaction if there are no session files yet (fresh project).

### `_examples/sync-external-docs.sh.example` (optional, PostToolUse: Write|Edit)

Not wired by default. Rename to drop the `.example` suffix and add to `settings.json` to enable a "Layer 1 auto-sync" flow where editing a `.docx` (or other source) in a configured directory auto-triggers a converter script that produces the `.md` derivatives agents read.

---

## 9. Agent reference

### Engineers (4)

| Agent | Territory | When to invoke |
|---|---|---|
| `backend-engineer` | Python / Node / Go / backend application code, tests, Dockerfile, dependencies | Any change to backend code |
| `frontend-engineer` | React / Vue / Svelte / frontend components, styles, build config | Any change to frontend code |
| `infra-engineer` | Terraform / Pulumi / IaC | Any change to infra |
| `cicd-engineer` | GitHub Actions, pre-commit, SAST/SCA scanners | Any change to CI/CD workflows |

Engineers commit to their own territory only. Cross-cutting tasks dispatch multiple engineers in parallel.

### Auditors (4)

Fire in parallel after every engineer-territory commit. Read-only by design — no Edit, no Write, no state-mutating Bash.

| Agent | Catches |
|---|---|
| `correctness-auditor` | Logic bugs, decision violations, defense-in-depth weakening, doc-vs-reality lies, side effects, forward-compat |
| `security-auditor` | OWASP web/LLM, secrets, auth, injection, crypto, IAM, PII, tenant isolation |
| `performance-auditor` | Cold starts, budget violations, hot paths, N+1, cache efficiency, model routing cost |
| `test-quality-auditor` | Assertion-less tests, mocks hiding bugs, coverage gaps, regression-wall integrity |

### The scribe (1)

| Agent | Territory |
|---|---|
| `state-historian-masterbot` | Exclusive writer of `state/**`. Fires after clean audit pass (Mode A) and at end-of-session (Mode B). Can also run a consistency sweep (Mode C) to back-fill missing commits. |

### Observability (2)

| Agent | What it does |
|---|---|
| `git-historian` | Read-only. Reconciles git ↔ Layer 2 narrative ↔ decisions log across all tracked repos. Produces a structured drift report. |
| `runtime-verifier` | Read-only on cloud APIs. Executes a post-deploy smoke suite (image-digest alignment, DB reachability, CORS preflights, log activity). Returns pass/fail per check. Main-chat fires after `terraform apply`. |

---

## 10. Commands you'll actually run

### Reviewing changes

```bash
# Plain-English summary of all uncommitted changes
scripts/review-changes.sh

# Same + full diff dump
scripts/review-changes.sh --full

# Just the file list (no diff, no summary)
scripts/review-changes.sh --files

# Run against a different repo (multi-repo layout)
scripts/review-changes.sh --repo=infrastructure/
```

### Testing hooks

```bash
# Smoke-test all 7 hooks + drift checks
scripts/test-hooks.sh

# If anything fails, the output tells you which hook + why.
```

### Pulling upstream updates

```bash
# Preview what would change (no writes)
scripts/sync-from-upstream.sh --upstream=/path/to/programizer --dry-run

# Actually apply changes (leaves them in working tree for review)
scripts/sync-from-upstream.sh --upstream=/path/to/programizer

# Or from a git URL
scripts/sync-from-upstream.sh --upstream=https://github.com/vallionidjer/programizer2.git

# Environment variable avoids repeated --upstream
export UPSTREAM_PATH=/path/to/programizer
scripts/sync-from-upstream.sh
```

After sync, review with `scripts/review-changes.sh --full` and commit what you want.

### Reconfiguring

```bash
# Change project answers without re-initializing everything
/init --reconfigure

# Re-stamp placeholders only (e.g., after renaming the project)
/init --restamp
```

### Bypassing the bash gate (rare, advanced)

```bash
# Debug why a command was classified a certain way
BASH_GATE_DEBUG=1 <your command>

# The gate prints atom-level verdicts to stderr.
```

### Manual scribe fires

Usually main-chat fires the scribe automatically. To manually request a fire:

- **Mode A (per-commit)**: "Fire scribe Mode A for commit `abc1234` (backend-engineer, 4-lens clean)"
- **Mode B (session finalize)**: "Wrap up — fire scribe Mode B"
- **Mode C (consistency sweep)**: "Fire scribe Mode C; back-fill orphan commits from the last 3 days"

---

## 11. Customization

### Add a new cost-sensitive command to the cost-guard

Edit `.claude/hooks/cost-guard.sh`, add a new `if [[ ... ]]; then WARNING="..."; fi` block following the existing pattern. Write a clear warning explaining the cost impact.

### Add a new safe command to the bash permission gate

Two places to update in sync:
1. Add a new entry to `permissions.allow` in `.claude/settings.json`.
2. Extend `SAFE_ALWAYS` (or the relevant per-command classifier) in `.claude/hooks/bash-permission-gate.py`.

If you only update one, the other fails closed (allow list misses, or gate emits UNKNOWN and prompts).

### Add a custom strip rule for the sync script

Edit `scripts/strip-rules.sh` and add sed/awk transforms to `strip_stdin()`. The defaults pass content through unchanged. Example:

```bash
strip_stdin() {
  sed -e 's/UpstreamProduct/MyProduct/g' \
      -e '/UPSTREAM_SPECIFIC_START/,/UPSTREAM_SPECIFIC_END/d'
}
```

### Disable a territory later

`/init --reconfigure` re-runs the territory selection. It will delete the now-unused `state/<TERRITORY>_STATE.md` + `.claude/rules/<territory>.md` + `.claude/agents/<territory>-engineer.md`.

### Add a new agent

Write `.claude/agents/<agent-name>.md` with YAML frontmatter (name, description, tools). See existing agents for the frontmatter schema. Update `CLAUDE.md` §Agent roster and `.claude/rules/orchestration.md` §Dispatch taxonomy to reference the new agent.

### Add a new skill

`.claude/skills/<slug>/SKILL.md` with YAML frontmatter (name, description). Users invoke via `/<slug>`.

### Rename the scribe

In `.claude/project.json`, set `scribe_agent` to the new name. Rename `.claude/agents/state-historian-masterbot.md` to match. Rename `.claude/agent-memory/state-historian-masterbot/` to match. The hooks (`state-write-fence.sh`) read `scribe_agent` from project.json, so no hook edits needed.

---

## 12. Pulling updates from upstream

The recommended iteration pattern:

1. **Keep programizer's template** in a separate location (locally or as a fork on GitHub).
2. **Iterate on the template** when you have improvements you'd like to share: edit hooks, rules, agents, scripts in the template.
3. **Pull updates into your project** via `scripts/sync-from-upstream.sh`. The script has a deliberate **allowlist** of files it will touch — never a blacklist. If you add a new generic file to upstream and want it to flow to consumers, add it to the allowlist in `sync-from-upstream.sh`.
4. **Review diffs** with `scripts/review-changes.sh --full` before committing.
5. **Commit what you want; revert what you don't**: `git checkout -- <file>` discards unwanted upstream changes.

### What never flows (the hardcoded blacklist)

- `CLAUDE.md` — your project name and layout are stamped in; upstream template version is generic.
- `state/**` — your Layer 2 narrative.
- `.claude/project.json` — your config.
- `.claude/agent-memory/**` — per-agent memory (your project's history).
- Your application code, tests, infra, CI, README.

### Reverse flow (programizer → upstream)

If you improve programizer in your project and want to contribute the improvement back to the template, manually copy the improved file out of your project and into the template source. The sync script only goes one way: upstream → consumer.

---

## 13. Troubleshooting

### "The SessionStart hook says 'Run /init' every session."

`.claude/project.json` is missing. Run `/init` to generate it. If you just initialized and still see the warning, check that `/init` didn't fail silently — look in the commit it would have made.

### "state-write-fence is blocking writes to state/"

Correct — that's by design. Route writes through the scribe: spawn `state-historian-masterbot` in Mode A (per-commit update) or Mode B (session finalize). Only the scribe agent can write to `state/`.

### "bash-permission-gate is denying a command I need to run"

Three cases:
1. **ask prompt**: approve in the prompt. The gate is asking because the command is workflow-destructive. If you approve it a lot, consider adding to `permissions.allow` AND extending the gate's `SAFE_ALWAYS` set (both places) so it auto-approves going forward.
2. **deny (hard-deny)**: not overridable. The command is opaque code exec / privilege escalation. Run it outside Claude Code if you genuinely need to.
3. **Unknown → falls through to permissions.allow → prompt**: add to both `permissions.allow` AND the gate's classifier if you want auto-approve.

`BASH_GATE_DEBUG=1 <command>` traces the gate's verdict.

### "precompact-gate blocks /compact"

Good — it means Layer 2 is behind git. Fire the scribe (Mode A for recent commits, Mode C for a sweep) first, then `/compact` will proceed.

### "The subagent-stop-receipt flagged a hallucinated commit SHA"

A subagent claimed it made a commit that doesn't exist in git. Usually causes:
1. The agent ran `git commit` in the wrong cwd and the commit landed in an unexpected repo. Check `git log` in each tracked repo.
2. The agent fabricated the hash. Rare but happens; re-invoke the agent with a clearer prompt.
3. The repo isn't in `.claude/project.json tracked_repos`. Add it.

### "The drift detector keeps flagging the same commits every session"

The scribe missed them. Fire `state-historian-masterbot` in **Mode C** (consistency sweep) with "back-fill orphan commits: <list the SHAs>". Mode C updates the session file or `AUDIT_LEDGER.md` to reflect reality.

### "I ran /init --reconfigure and it deleted my BACKEND_STATE.md content"

It shouldn't — `/init --reconfigure` preserves state files with real content and only touches template scaffolding. If this happened, it's a bug; please open an issue upstream. Recovery: `git checkout HEAD~1 state/BACKEND_STATE.md`.

### "Hooks are running but producing no output"

Most hooks emit JSON; if they emit empty output, they've decided "no action" (e.g., the state-write-fence sees a non-state path and exits silently). Run `scripts/test-hooks.sh` to verify they're functional.

### "Claude Code says 'agent not found: backend-engineer'"

`.claude/agents/backend-engineer.md` doesn't exist. Check `ls .claude/agents/` — if the backend territory was disabled at `/init` time, the file was deleted. Re-enable via `/init --reconfigure`.

---

## 14. FAQ

**Q: Do I need all 4 audit lenses? They seem like a lot.**
Yes. Each catches a class of bugs the others miss. Correctness sees logic errors but doesn't flag a hardcoded secret; security sees the secret but doesn't catch a cold-start regression; performance sees the cold-start but misses a test that asserts nothing. In real post-mortems on real projects, each lens has been the ONLY one to catch at least one P0 that shipped past the others. 4 is not overkill; 3 leaves a known hole.

**Q: Can I run programizer without the scribe?**
Technically, delete `.claude/agents/state-historian-masterbot.md` and remove the state-write-fence hook from `.claude/settings.json`. But you lose Layer 2, which is the whole point — you're left with "AI wrote code; what it says and what actually happened are now unverifiable." If you want the audit discipline without the state discipline, run only the 4 auditors and write your own state files. Not recommended.

**Q: Can I use this without Claude Code?**
No — the hooks, agents, and skills are Claude Code primitives. Some concepts (4-lens audit, scribe write-fence) could be ported to other agentic frameworks by hand, but the glue is Claude Code-specific.

**Q: How much does the audit tax cost in tokens / dollars?**
Rough numbers per engineer-territory commit:
- 4 auditors in parallel, ~15k-30k input tokens each (Sonnet-priced typically), ~5k output tokens each.
- Scribe, ~10k input tokens, ~3k output.
- Total per commit: ~$0.20-0.40 for Sonnet-only audits.
- If you route auditors to Opus (configurable per agent), multiply by ~5×.
Compared to the cost of a silent regression shipping, this is nothing. Compared to running no audits, it's a real cost. You decide.

**Q: Can I use this for a solo project?**
Yes — that's the core use case. A non-programmer operator with Claude Code doing all the engineering is exactly who this is for. The audit swarm plays the role of "the senior engineer reviewing the PR" without requiring one.

**Q: Does this work for languages other than Python?**
Yes. The hooks are language-agnostic. The rules and agents reference test commands generically; `/init` can configure for `npm test`, `go test`, `cargo test`, etc. The one Python-leaning part is the bash-permission-gate's specific classifier for `python -c` hard-deny, but it has the same logic for `node -e`, `bash -c`, etc.

**Q: What's the difference between a DEC log and an ADR log?**
DECs are sequential numbered decisions in a single file (fast, good for many small decisions). ADRs are one Markdown file per decision, Nygard-style (cleaner for architecture-heavy projects). Pick either at `/init` time. Both are binding; both are append-only; both get cross-referenced in session narratives.

**Q: Can multiple Claude Code sessions run in the same project simultaneously?**
Yes, but be careful. Git is the source of truth; the session files are living documents per-session. If two sessions both write to `state/sessions/<today>-session5.md` you'll get a merge conflict. Solution: one of the sessions fires Mode A first, the second session opens a new session file (Mode A creates `-session6.md`).

**Q: I want a /status skill that summarizes where the project is. Can I add one?**
Yes. Create `.claude/skills/status/SKILL.md` with instructions to read `state/SYSTEM_STATE.md`, `state/STATUS_UPDATE.md`, git log for each tracked repo, and produce a standup-style output. Skills are just Markdown instructions to Claude; write the instructions and they become runnable.

---

## 15. Design decisions

Brief rationale for the non-obvious choices. If you're wondering "why isn't this simpler?" the answer for each piece is below.

### Why a dedicated scribe agent?

Because build agents are structurally biased toward describing their own work favorably. The scribe never writes code — it only records. Its exclusive territory (enforced by the write-fence hook) means main-chat can never "just quickly update STATE.md" and launder a detail. Over long projects, this matters more than you'd think.

### Why 4 audit lenses instead of one general "reviewer"?

Because each lens has different first principles:
- Correctness asks "does this do what it says?"
- Security asks "what attack does this enable?"
- Performance asks "what does this cost at scale?"
- Test-quality asks "if the code were broken, would the test catch it?"

A general reviewer's attention drifts toward whichever lens they're most fluent in. Splitting into four forces each to run in full, in parallel.

### Why a bash-permission-gate that parses chains?

Because `cd X && git push` is one command to the operator and two atoms to the gate. The default Claude Code permissions allowlist matches the *leading token* — which is `cd`, which is safe — and the `git push` slips through. A correct gate must parse chains. Without it, autonomous operation is unsafe; with it, the operator can auto-approve the ~80% of commands that are read-only and still get prompted on the ~20% that mutate.

### Why a git-drift-detector?

Because session files can lie. An engineer can commit without firing the scribe; the scribe can miss a commit. Over weeks, the narrative drifts from git by dozens of commits. The drift-detector catches this at SessionStart so the operator knows at the first turn, not when they're debugging a bug whose backstory isn't recorded.

### Why a precompact-gate?

Because `/compact` rewrites conversation context to a summary. If the summary is generated while Layer 2 is behind Layer 3, the context that gets compacted forgets the recent commits — and the next conversation will have no narrative for them. The gate forces the scribe to catch up first so compaction is safe.

### Why does the scribe push to the orchestration repo automatically?

Because the scribe's work is only valuable if it's durable. A local-only scribe edit that dies on laptop crash = lost narrative = lost audit trail. Pushing on every fire makes the remote the durable truth and keeps compaction safe even across machine boundaries.

### Why is Pass 2 mandatory instead of "main-chat's call"?

Because the pattern "fix is surgical, skip Pass 2" has a real bug-shipping history. A non-programmer operator can't validate the judgment, and main-chat, by construction, is too close to the fix to be objective. Making Pass 2 mandatory removes the judgment call entirely. The cost is tokens; the benefit is that a silent regression has two lens-passes to be caught instead of one.

### Why does /init delete unused territory files instead of keeping them around?

Because a present-but-inactive file is confusing. Users see `state/FRONTEND_STATE.md` and wonder if they should be maintaining it; engineers see `frontend-engineer` in the agent roster and wonder if they should invoke it. Deleting is cleaner. If you later enable a territory, `/init --reconfigure` re-scaffolds it from the template.

### Why an ADR option alongside DEC?

Because both conventions are widespread and the choice is genuinely project-dependent:
- DEC: sequential in one file. Fast to scan. Good for fast-moving products with many small decisions.
- ADR: one file per decision, Nygard-style. Cleaner for architecture-heavy projects where each decision deserves a full page.

Instead of picking one, programizer asks at init time and configures accordingly.

### Why is Layer 1 optional?

Because not every project has an external source of truth. A lot of them start without one and write it retroactively. Forcing a Layer 1 on every project would exclude the "we figure it out as we go" mode, which is actually most of early-stage software. The orchestration works fine with just Layer 2 + Layer 3; adding Layer 1 is an upgrade, not a requirement.

---

## 16. License

MIT — see [LICENSE](./LICENSE).

Use it, fork it, strip it, sell it. No warranty. If you improve it meaningfully, a PR or a note would be kind but is not required.

---

## Credits

programizer is a Claude Code orchestration template generalized from real-world experience running Claude Code on non-trivial software projects. The template ships only the orchestrator scaffolding — hooks, agents, rules, skills — and stays project-agnostic by design.

The orchestration pattern itself (3-layer source-of-truth + parallel audit + scribe write-fence + audit iteration discipline) is opinionated because it's scar-tissue-earned across multi-session real work.
