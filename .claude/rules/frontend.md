---
paths:
  - "**/*.tsx"
  - "**/*.jsx"
  - "**/package.json"
  - "**/vite.config.*"
  - "**/next.config.*"
---

# Frontend rules

Loaded when touching frontend code or JavaScript/TypeScript packaging files.

## Owner

`frontend-engineer` is the sole author of frontend code inside the frontend path configured in `.claude/project.json` (`frontend_path`, default `frontend/` or `app/frontend/`).

## Non-negotiable security / accessibility rules

These are universal patterns worth enforcing from day 1, regardless of project domain:

- **Sanitize every rendered LLM output.** If your frontend displays model-generated text, markdown, or HTML, pipe it through DOMPurify (or a language-equivalent sanitizer) on every render path. No exceptions. `dangerouslySetInnerHTML` without sanitization is a P0 security finding.
- **WCAG 2.1 AA baseline.** Keyboard navigation, color contrast ≥4.5:1, ARIA labels on interactive elements, screen-reader compatibility. If the project serves EU users, accessibility is legally required (EAA). Elsewhere it's still the right default.
- **CSP / security headers are infra layer.** Enforce them at the CDN / edge (CloudFront response-headers-policy, Cloudflare, Vercel edge config). Do not try to set them from the SPA.
- **No secrets in the bundle.** `VITE_*`, `NEXT_PUBLIC_*`, `REACT_APP_*` env vars ship to every browser. Never put an API key, OAuth client secret, or JWT in one. Secrets come from the backend via the authenticated API.
- **AI disclosure on AI-assistive surfaces.** If your product uses LLM outputs to help users, they must see a clear "this response is AI-generated" marker on every surface where it appears. Required under EU AI Act Art. 50 for EU deployments; a good default globally.

## Project-specific binding decisions

See `state/DECISIONS_APPEND.md` or `state/ADR/`. Categories commonly affecting frontend:
- Cookie hygiene (HttpOnly, Secure, SameSite=Strict for session cookies)
- Regression walls (e.g., forbidden brand strings from a past product name)
- Allowed AI output surfaces (some products forbid AI output in specific flows)

## File-by-file detail

`state/FRONTEND_STATE.md` — maintained by the scribe after every clean frontend audit pass.

## Ownership boundaries

- `frontend-engineer` does NOT touch Python, Terraform, or CI/CD workflows.
- Cross-cutting features (e.g., new API endpoint + new UI call site) dispatch frontend-engineer + backend-engineer in parallel.

## Post-commit flow

Same 4-lens audit + scribe Mode A as all engineer territories. See `.claude/rules/orchestration.md` §Default pattern.
