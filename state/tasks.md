# {{PROJECT_NAME}} task queue

Last updated: YYYY-MM-DD by Mode <A|B|C> (session-N)

> Cross-session task queue — the single source of truth for pending work.
> Maintained by the scribe. Top 5 unblocked tasks surface at SessionStart via the `session-start-context.sh` hook.
>
> **Task ID discipline:** use `T###` numbering, monotonically increasing, no re-use even after closure. Gap numbering is acceptable.

## Active (unblocked, not yet started)

<!-- Format:
- [ ] **T001** — Short imperative subject
  - Acceptance: <concrete, verifiable criterion — how do we know this is done?>
  - Origin: session-<N>, commit <hash> (or: user directive YYYY-MM-DD)
  - Human-gate: no | yes  (yes = requires user review/approval before closure)
  - Blocked-by: none
  - Notes: <optional, freeform>
-->

## In-progress

<!-- Tasks currently being worked on:
- [~] **T002** — ... (started session-<N>, engineer: <name>)
-->

## Blocked

<!-- Tasks waiting:
- [⏸] **T003** — ...
  - Blocked-by: T001 (waiting on <reason>) | external: <system/event>
-->

## Completed (last 30 days)

<!-- Rolled to state/tasks_archive/YYYY-MM.md when >50 entries.
- [x] **T000** — ... (closed session-<N>, commit <hash>; rationale: <brief>)
-->

## Rules

- Acceptance criteria must be concrete and verifiable (not "make it better").
- Human-gate tasks (decision authoring, `terraform apply` to prod, schema migrations, prod deploys, Layer-1 round-trips) must NEVER be moved to Completed by the scribe alone — they require explicit user confirmation in the session narrative.
- If a task is cancelled, do not delete — move to Completed with a `cancelled:` rationale line.
