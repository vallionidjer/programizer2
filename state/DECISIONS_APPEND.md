# DECISIONS_APPEND — {{PROJECT_NAME}}

> Binding decisions log. **Every decision below is binding** — weakening a decision is a P0 finding unless the decision was explicitly rescinded (via a new decision entry that references and supersedes the old one).
>
> Maintained by the scribe. Append-only. Never rewrite past entries. Prune only after a Layer 1 round-trip absorbs an entry.
>
> **Alternative convention:** your project can use ADR (Architecture Decision Record) style — one Markdown file per decision under `state/ADR/NNNN-title.md`. Choose at `/init` time. If you chose ADR, delete this file.

## DO NOT CHANGE — quick reference

<!-- Scribe maintains a one-line summary of each decision for fast lookup. Full text below.

Example:
- **DEC-001** — All secrets via Secrets Manager, fail-closed, no env-var fallback.
- **DEC-002** — Tenant ID sourced from authenticated JWT claim only.
-->

---

## Numbering convention

- `DEC-NNN` starting from whatever makes sense (01, 10, 30 — up to you).
- Monotonically increasing. Never re-use a number, even after supersession.
- If a decision is superseded, add a "Superseded by DEC-NNN" line to the old entry; do NOT delete.

---

## Template — copy for each new decision

```markdown
## DEC-NNN — Title

- **Context:** Why did this come up? What problem were we solving?
- **Choice:** What did we decide to do?
- **Rationale:** Why this over alternatives?
- **Alternatives rejected:**
  - **Alternative 1:** Why not.
  - **Alternative 2:** Why not.
- **Why it matters:** What breaks if a future commit weakens this?
- **Referenced by:** Commit SHAs / session numbers / related decisions.
- **Status:** Active | Superseded by DEC-NNN | Absorbed into Layer 1 on YYYY-MM-DD
```
