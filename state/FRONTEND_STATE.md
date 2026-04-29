# FRONTEND_STATE — {{PROJECT_NAME}}

> Per-file frontend detail. Maintained by the scribe after every clean frontend audit pass.
> Remove this file if frontend is not an enabled territory.

## Project layout

```
{{FRONTEND_PATH}}/
├── src/
│   ├── components/
│   ├── hooks/
│   ├── context/
│   └── ...
├── package.json
└── <build config>
```

## Per-file state

<!-- Format:
### <relative/path.jsx>
- **Status:** DONE | PARTIAL | EMPTY | WIP
- **Purpose:** one-line
- **Sanitization:** Yes (DOMPurify on AI output) | N/A (no AI output rendered)
- **A11y:** WCAG 2.1 AA confirmed | Partial | Not yet audited
- **Last touched:** session-N, commit <sha>
-->

## Security-relevant surfaces

<!-- Components that render LLM output or handle auth — audit-hot. -->

## Dependencies

<!-- Key npm deps + license + pin:
- **<package>** (`<version>`, <license>) — <why>
-->

## Known drift from Layer 1

<!-- If Layer 1 is configured. Format as in BACKEND_STATE.md. -->
