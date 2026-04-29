---
paths:
  - "state/**"
---

# Layer 2 state rules (scribe territory)

Loaded when touching any `state/**` file.

## Write fence (hook-enforced)

A PreToolUse hook at `.claude/hooks/state-write-fence.sh` blocks Write/Edit to `state/**` from anyone except the configured scribe agent (default: `state-historian-masterbot`; overridable via `.claude/project.json` `scribe_agent`). If main chat or any other subagent attempts to write, the tool call is denied with a permission decision. Hard-enforced, not a convention.

To update state files, spawn the scribe. **Session files are living documents** — the scribe maintains them in-place throughout a session.

- **Mode A (per-commit update)** — after all audit lenses sign off clean on a commit. Updates per-territory `*_STATE.md` / `STATUS_UPDATE.md` / `SYSTEM_STATE.md` AND maintains the current in-progress session file (`state/sessions/YYYY-MM-DD-sessionN.md` marked `**Status:** IN PROGRESS`). Creates the session file on first fire of a new session; appends commits/decisions on every subsequent fire; **refreshes the `Open items carried to next session` list by removing items the commit closed**.
- **Mode B (session finalization)** — at end-of-session. Verifies completeness against `git log`, catches any missing commits from direct-commits that skipped Mode A, finalizes the `## Session-end summary`, and flips `**Status:** IN PROGRESS` → `**Status:** FINALIZED`. Does NOT create a new file. Once finalized, the file is read-only.
- **Mode C (consistency sweep)** — when the git-drift-detector hook surfaces orphan commits, or manually at session boundaries. Back-fills missing commit references into the appropriate session file or `state/AUDIT_LEDGER.md`.

If you see a stale carry-forward in a new conversation, the root cause is missing Mode A fires during the previous session, not a SessionStart hook bug.

## Architecture

The `state/` directory is Layer 2 of the 3-layer source-of-truth model. See `state/README.md` for the full explainer. Key files (populated by `/init` based on your chosen territories):

| File | Purpose |
|---|---|
| `SYSTEM_STATE.md` | Cross-workstream pivot history, blockers, problems resolved/not, next tasks. |
| `STATUS_UPDATE.md` | Per-workstream CURRENT / COMPLETED / BLOCKED rollup + test count + cross-workstream decisions. |
| `DECISIONS_APPEND.md` or `ADR/` | Binding decisions log. Format chosen at `/init` time. |
| `BACKEND_STATE.md` | Per-file backend code detail (only if backend territory is enabled). |
| `FRONTEND_STATE.md` | Per-file frontend detail (only if frontend territory is enabled). |
| `INFRA_STATE.md` | Per-module infra detail (only if infra territory is enabled). |
| `CICD_STATE.md` | Per-file CI/CD detail (only if cicd territory is enabled). |
| `tasks.md` | Cross-session task queue; top 5 surface at SessionStart. |
| `sessions/YYYY-MM-DD-sessionN.md` | Per-session narrative. `**Status:** IN PROGRESS` while live; `**Status:** FINALIZED` when Mode B has closed it. |
| `README.md` | 3-layer architecture explainer. |

## What the scribe does NOT do

- Touch code (Layer 3) — that's engineer territory.
- Touch external doc sources (Layer 1, if configured) — that's user territory.
- Touch `.claude/agents/` — those are orchestration config.

## What the scribe DOES do

- Reads Layer 3 diff (git log) + Layer 1 target (if configured) + existing Layer 2 files.
- Synthesizes into narrative updates on the Layer 2 files.
- Never embeds target-doc text — just references it.
- Commits its own writes to the orchestration repo (on `main`, additive only, paths within the scribe fence).
