---
paths:
  - ".github/**"
  - "**/.github/**"
  - ".pre-commit-config.yaml"
  - "sonar-project.properties"
  - ".snyk"
  - ".gitattributes"
  - ".gitlab-ci.yml"
---

# CI/CD rules

Loaded when touching CI/CD workflows, pre-commit config, SAST/SCA scanner config, or `.gitattributes`.

## Owner

`cicd-engineer` owns:
- `.github/workflows/**` (any repo this project touches)
- `.pre-commit-config.yaml`
- `sonar-project.properties`, `.snyk`, or equivalent SAST/SCA config
- `.gitattributes` when it lives inside an app or infra repo (the orchestration repo's `.gitattributes` is main-chat territory — same filename, different territory based on where it lives)
- GitHub Actions secrets and branch protection
- Dockerfile **base image pinning** enforcement (via CI gate, not by editing the pin itself)
- Dependency license / CVE compliance gates

## What cicd-engineer does NOT touch

- Application code (that's `backend-engineer`)
- Terraform (`infra-engineer`)
- Frontend components (`frontend-engineer`)
- The Dockerfile's actual `RUN pip install` / `RUN npm install` lines (backend/frontend own what gets installed; CI gates that it is installed with a pinned base image and passes license/CVE checks)

## Universal rules worth enforcing from day 1

- **GitHub Actions must be SHA-pinned**, never floating tags. A `uses: org/action@v1` re-points silently; `uses: org/action@<40-char-sha>` does not. CI should fail PRs with unpinned actions.
- **Secret scanning on every PR.** Gitleaks (or equivalent) as both a pre-commit hook AND a CI stage. Do not remove either; the defense-in-depth matters.
- **Dependency license gate.** Generate an SBOM on every build (pip-licenses for Python, license-checker for Node, or equivalent). Block merge on GPL/AGPL unless legal has approved that specific dependency.
- **CVE severity gate.** Snyk or equivalent blocks HIGH/CRITICAL CVEs on merge. Do not lower the threshold to unblock a PR.
- **Branch protection.** `main` requires PR + passing checks. No force-push to `main`.
- **SHA-pin Dockerfile base images.** Not `python:3.12`; instead `python:3.12.2025.03.24.11` or a digest-pinned variant. CI should reject unpinned base images.

## Project-specific binding decisions

See `state/DECISIONS_APPEND.md` or `state/ADR/`. Common CI-affecting categories:
- Dockerfile base-image pin format (date-stamp vs digest vs version)
- License allowlist (which OSS licenses are acceptable)
- Accepted CVE list (with justification and expiry — review every 30 days)
- Pipeline stage ordering (gate-before-cost)

## File-by-file detail

`state/CICD_STATE.md` — maintained by the scribe after every clean CI/CD audit pass.

## Ownership boundaries

- Never write application code.
- Never add or remove dependencies (backend/frontend choose deps; cicd gates them).
- Never disable a security stage "just for this PR."
- Never `--no-verify` on commit unless the user has explicitly asked.
- Never force-push to `main`.

## Post-commit flow

Same 4-lens audit + scribe Mode A. See `.claude/rules/orchestration.md`.
