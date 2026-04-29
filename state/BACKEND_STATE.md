# BACKEND_STATE — {{PROJECT_NAME}}

> Per-file backend detail. Maintained by the scribe after every clean backend audit pass.
> Remove this file if backend is not an enabled territory.

## Package layout

```
{{APP_PATH}}/
├── <top-level modules>
├── tests/
├── Dockerfile
├── pyproject.toml  (or equivalent)
└── requirements*.txt  (or package.json, go.mod, ...)
```

## Per-file state

<!-- One entry per source file. Format:

### <relative/path.py>
- **Status:** DONE | PARTIAL | EMPTY | WIP
- **Purpose:** one-line description
- **Last touched:** session-N, commit <sha>
- **Important:** gotchas / hot-path warnings / test dependencies
-->

## Test files

<!-- Per-test-file state. Update test count after every pytest run (trust the number, don't invent):

### tests/test_<module>.py
- **Count:** <N> tests
- **Covers:** what under test
- **Last touched:** session-N
-->

## Dependencies

<!-- Key dependencies + pin version + why pinned:
- **<package>** (pinned `<version>`) — <why>
-->

## Known drift from Layer 1

<!-- If Layer 1 is configured, list places where backend code diverges from target.
     Each drift entry gets absorbed or resolved over time. Scribe refreshes on every fire.

Example:
- **Target says:** feature X requires HMAC verification on every request.
- **Code reality:** HMAC verification present on write paths only; read paths trust authorizer.
- **Decision outcome:** Accepted drift; tracked as T042 in state/tasks.md.
-->
