# `state/` — runtime state convention

This directory is the **Layer 2 source of truth** for this project — the runtime narrative of what exists NOW, maintained by the scribe (`state-historian-masterbot` by default; configurable via `.claude/project.json` `scribe_agent`) after every clean audit pass.

## The 3-layer source-of-truth model

| Layer | What it answers | Who maintains | Where |
|---|---|---|---|
| **1. Target** | "What should exist when done + why" | **User** (if configured) — via whatever external authoring tool fits (specs repo, claude.ai web round-trip, design docs, external regulation) | Configured in `.claude/project.json` `external_target_layer`; optional |
| **2. Runtime state** | "What exists NOW + decisions + phase progress" | **The scribe agent** | `state/` (this directory) |
| **3. Code** | "The literal source files" | Engineer agents | Per `.claude/project.json` territory paths |

**Engineers read Layer 1 + Layer 2** → they know the target AND where we currently are.
**Auditors read Layer 1 + Layer 2 + Layer 3** → they cross-check drift across all three.
**Scribe reads Layer 3 diff + Layer 1** → writes Layer 2.
**User** reads Layer 2 session logs → (optionally) feeds a batch back into Layer 1 authoring tools to regenerate target state.

This is a **closed loop**. Continuous recording happens in Claude Code (fine-grained, commit-by-commit). Periodic canonicalization happens in whatever tool the user uses for Layer 1.

## Write fence

Only the configured scribe agent writes to this directory. Engineers and auditors are **read-only** in `state/`. The scribe is **read-only everywhere else** (no touching code, no touching Layer 1 docs, no touching `.claude/agents/`).

Violation of this fence is enforced by the PreToolUse hook `.claude/hooks/state-write-fence.sh`.

## Files in this directory

Populated by `/init` based on your project's chosen territories. Defaults ship as blank scaffolds; `/init` tags with project-specific content.

| File | Purpose | Update mode |
|---|---|---|
| `README.md` | This file. | Hand-written, rarely changes. |
| `SYSTEM_STATE.md` | Cross-workstream snapshot: pivot history, problems resolved/not, blockers, next tasks. The global narrative layer. | In-place after every clean audit pass that touched any workstream. |
| `STATUS_UPDATE.md` | Per-workstream rollup: CURRENT / COMPLETED / BLOCKED / FILES CHANGED LAST SESSION / TEST COUNT. Plus Cross-Workstream Decision Log. | In-place after every clean audit pass. |
| `BACKEND_STATE.md` | Backend file-by-file detail (only if backend territory enabled). | In-place after every clean backend audit pass. |
| `FRONTEND_STATE.md` | Frontend file-by-file state (only if frontend enabled). | In-place after every clean frontend audit pass. |
| `INFRA_STATE.md` | Per-module infra state + cross-workstream runtime spec (only if infra enabled). | In-place after every clean infra audit pass. |
| `CICD_STATE.md` | CI/CD file-by-file state (only if cicd enabled). | In-place after every clean CI/CD audit pass. |
| `DECISIONS_APPEND.md` or `ADR/` | Binding decisions log. DEC-numbered append-only, or ADR Markdown-per-decision — chosen at `/init` time. | Append-only. Never rewrite past entries. |
| `tasks.md` | Cross-session task queue. Top 5 unblocked surface at SessionStart. | Living document. |
| `sessions/README.md` | Schema doc for per-session narrative files. | Hand-written. |
| `sessions/YYYY-MM-DD-sessionN.md` | Per-session narratives. `**Status:** IN PROGRESS` while live; `**Status:** FINALIZED` once closed. | Living during session; append-only at file level once FINALIZED. |
| `AUDIT_LEDGER.md` | Optional per-commit audit ledger (commit × lens × outcome × runtime-verifier status). Create if per-commit audit provenance beyond session files matters. | Append-only; specific cells may mutate (`runtime_verifier: null → y`). |

## Drift tracking

Every `*_STATE.md` has a **"Known drift from Layer 1"** section (if Layer 1 is configured). `SYSTEM_STATE.md` rolls up per-workstream drift. These are the primary payloads for the next Layer 1 round-trip.

**Drift is not a bug.** Drift is expected between syncs. The scribe's job is to MAKE drift visible, not hide it.

## When the user does a Layer 1 round-trip (optional)

If `external_target_layer` is configured:

1. User opens their authoring tool (claude.ai web, spec tool, docs repo).
2. User pastes the latest `state/sessions/*.md` + `*_STATE.md` drift sections + `SYSTEM_STATE.md` deltas + `DECISIONS_APPEND.md`.
3. User asks the tool to regenerate target docs absorbing the drift.
4. User saves the new target state to the configured Layer 1 path.
5. If a sync hook is wired (see `.claude/hooks/_examples/sync-external-docs.sh.example`), Markdown derivatives regenerate automatically.
6. New Claude Code session — scribe resets drift counters. Absorbed decision entries can be pruned at the next session start.
