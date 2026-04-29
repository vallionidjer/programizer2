# `state/sessions/` — per-session narrative schema

The scribe writes one file per Claude Code session here. Mode A maintains the in-progress file; Mode B finalizes it; once FINALIZED, the file is append-only at the file level.

The header `**Status:** IN PROGRESS` / `FINALIZED` tells the SessionStart hook whether to trust the carry-forward.

## Canonical template

```markdown
# Session YYYY-MM-DD — Session N

**Status:** IN PROGRESS | FINALIZED
**Scope:** <one-line description of what the user asked for this session>
**Branch:** <git branch (or "multiple" for multi-repo sessions)>
**Baseline commit:** <hash at session start>
**Current/Final commit:** <hash — updated by Mode A on every fire; locked by Mode B>
**Agents involved:** <list of agent names that ran — accumulated by Mode A, verified by Mode B>

## Changes
### Commits
- `<hash>` <subject> — <one-line impact>
(Mode A appends each new commit. Mode B verifies completeness against `git log --oneline <baseline>..HEAD`.)

### Files touched
- `<path>` (new | modified | deleted) — <one-line why>

## Decisions
### DEC-XXX — <title>
- **Context:** <why this came up>
- **Choice:** <what was decided>
- **Rationale:** <why this over alternatives>
- **Alternatives rejected:** <what else was considered, why not>
- **Referenced by:** `<commit hash>`

## Phase progress
<!-- Only if Layer 1 is configured: target-state items that moved this session. -->
| Target reference | Before | After |
|---|---|---|

## Audit results (per lens)
- correctness-auditor: <clean | findings summary>
- security-auditor: <clean | findings summary>
- performance-auditor: <clean | findings summary>
- test-quality-auditor: <clean | findings summary>

## Open items carried to next session
- <item — live-refreshed by Mode A every commit; items closed by a commit are REMOVED here>

## Drift notes (for next Layer-1 round-trip)
<!-- Only if Layer 1 is configured. -->
- <target claim that no longer matches reality, + the new reality — live-refreshed by Mode A>

## Session-end summary
<Populated by Mode B only. One paragraph: what shipped, test count at session end, key decisions, what's left for next session.>
```

## Naming convention

`YYYY-MM-DD-sessionN.md` where `N` is strictly monotonically increasing across ALL dates (not reset per-day). The scribe scans `ls state/sessions/*.md` to find the highest `N` and increments.

## Reader contract

Keep sessions self-contained. A reader should understand what happened in that session without needing any other file. That makes Layer-1 round-trip ingestion trivial.
