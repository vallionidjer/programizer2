---
paths:
  - "**/*.py"
  - "Dockerfile"
  - "pyproject.toml"
  - "requirements*.txt"
---

# Backend rules (Python)

Loaded when touching backend code or Python packaging files.

## Owner

`backend-engineer` is the sole author of Python application code, tests, the Dockerfile, and Python dependency files inside the backend app path (configured via `.claude/project.json` `app_path`, default `app/`).

## Test discipline

The test suite is the contract. Never weaken tests to paper over broken code; fix the code, not the assertion. Specific patterns to preserve project-wide:

- If your project has a **regression wall** (a test that scans the repo for forbidden strings — e.g., old product name, deprecated API), it is never weakened. Additions to its allowlist require a written justification in the wall source itself.
- Tests must **actually test behavior**, not just exercise the code path. A test that mocks the thing under test proves nothing.
- `MagicMock(name="foo")` sets the display name, NOT the `.name` attribute. If your test reads `mock.name`, set it explicitly via `mock.name = "foo"`.
- Direct mutation of module state (`config._client = None`) does not auto-restore on test failure. Always use `monkeypatch.setattr(...)` for symmetric teardown.

## Binding backend decisions

Project-specific decisions live in `state/DECISIONS_APPEND.md` or `state/ADR/` (depending on your project's choice at `/init` time). Always read from source; never rely on embedded knowledge.

Common categories of binding decision the correctness + security auditors will check:
- Fail-closed patterns (secrets, external auth, critical config)
- Tenant isolation (multi-tenant SaaS: every code path must source tenant ID from authenticated context, never request body)
- Key sources (crypto keys, HMAC keys, signing keys — version-stamped, rotated)
- Model routing (LLM provider selection, Opus vs Sonnet vs Haiku for cost/capability tradeoffs)
- Allowlists (regression walls, URL allowlists, filename allowlists)

## Module layout

Configure the expected package path via `.claude/project.json`. The default scaffold assumes a standard Python project — override in `project.json` if your package lives elsewhere (e.g., `src/mypackage/`).

File-by-file detail goes in `state/BACKEND_STATE.md` — maintained by the scribe after every clean backend audit pass.

## Ownership boundaries

- `backend-engineer` does NOT touch frontend code, Terraform, or CI/CD workflows.
- If a task spans territories, the main chat spawns the right engineers in parallel.
- Never write `state/*.md` directly; route through the scribe.

## Post-commit flow

After every commit:
1. Fire 4 audit lenses in parallel (correctness, security, performance, test-quality).
2. Fix findings → re-commit → re-fire same lens set (Pass 2 is mandatory).
3. Operator gate at Pass 2+ unless Pass 1 was clean.
4. Scribe Mode A updates `state/BACKEND_STATE.md` and session file.
