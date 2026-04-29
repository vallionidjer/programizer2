# Scribe persistent memory

This directory is `state-historian-masterbot`'s long-term memory. It persists across Claude Code sessions via git (tracked in the orchestration repo) and auto-loads the first ~200 lines of `MEMORY.md` on every scribe invocation (that's what the `memory: project` frontmatter on the agent file controls).

## How to use this directory

Two tiers:

### Tier 1 — `MEMORY.md` (this directory's index)

Create `MEMORY.md` at the root of this directory the first time the scribe discovers something worth remembering. Keep it under ~200 lines — anything past 200 lines is truncated on auto-load.

Structure it as an index:

```markdown
# Scribe memory — index

## Entries

- [Session flow playbook](session_flow_playbook.md) — Mode A/B/C triggers + commit message conventions.
- [Known drift patterns](known_drift_patterns.md) — recurring doc-vs-reality deltas this project hits.
- [Decision numbering gotchas](decision_numbering.md) — how this project's DEC numbering evolved and why gap numbers exist.
- ...
```

Each bullet: one-line summary + link to a topic-specific file. Keep the line terse — it's a signal, not the content.

### Tier 2 — topic files

Write topic-specific memory files alongside `MEMORY.md` in this directory. Examples of what deserves a topic file:

- **Session flow playbook** — when to fire Mode A vs Mode B vs Mode C; commit message conventions for each mode; how to handle the edge case where main-chat fires Mode B without any prior Mode A.
- **Known drift patterns** — recurring doc-vs-reality lies this project hits (e.g., "Layer 1 says feature X is DONE; reality is 80% done and the last 20% keeps getting deferred"). Saves the next session from re-rediscovering the same pattern.
- **Decision absorption log** — which DEC entries have been absorbed into Layer 1 round-trips (so they can be pruned from `DECISIONS_APPEND.md` at the right time).
- **Test-count provenance** — where the authoritative test count lives (a specific command's output), so the scribe never invents a number.
- **Repo-specific git idioms** — "this project commits infra changes to branch `dev` and only pushes to `main` after a manual review," etc.
- **Scribe-specific lessons from past sessions** — if a Mode A fire missed a commit and the drift-detector caught it, capture the pattern that caused the miss so it doesn't recur.

## What NOT to put here

- **Project state.** That's `state/*_STATE.md` territory. This directory is scribe-process knowledge, not project-content knowledge.
- **Binding decisions.** Those live in `state/DECISIONS_APPEND.md` (or `state/ADR/`). Binding decisions are project-level; this memory is scribe-level.
- **Code snippets or test fixtures.** Wrong territory entirely.
- **Secrets or tokens.** Never. This directory is git-tracked.
- **Long verbatim transcripts.** Summarize and link to the session file instead; session files are the primary record.

## Why `memory: project` instead of `memory: none` or `memory: user`?

- `memory: none` — no persistent memory; every session starts fresh. Rejected because scribe institutional knowledge (session flow, drift patterns) takes many sessions to accumulate and re-discovering it each session is wasteful.
- `memory: user` — persists per-user across projects. Rejected because scribe knowledge is project-specific; cross-project leakage would pollute other projects.
- `memory: project` — persists per-project, git-tracked, shared across sessions in this project. Correct tier.

## First-session behavior

On the scribe's first Mode A fire in a new project, this `README.md` auto-loads (first ~200 lines). The scribe sees the guidance and creates `MEMORY.md` as an empty index. Over subsequent sessions, the scribe appends topic files and updates the index as it learns project-specific patterns.

## Curation discipline

- **Prune aggressively.** If a memory entry was true three sessions ago but the project pivoted, remove it. A stale entry is worse than a missing one.
- **Date topic files.** Include a `Last updated: YYYY-MM-DD` line at the top of each topic file so future scribes can judge freshness.
- **One topic per file.** Don't make `MEMORY.md` a sprawling document; link out to topic files. The 200-line auto-load cap is tight.
- **Write for the next scribe, not the current operator.** The audience is a fresh-context scribe agent loading this memory cold. Be explicit; don't assume context.
