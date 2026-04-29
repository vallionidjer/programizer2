# CICD_STATE — {{PROJECT_NAME}}

> Per-file CI/CD detail. Maintained by the scribe after every clean CI/CD audit pass.
> Remove this file if cicd is not an enabled territory.

## Pipeline reality

<!-- Actual CI pipeline stages in current order. Example:
1. Checkout
2. Gitleaks (secret scan)
3. SonarCloud (SAST)
4. Snyk (SCA — Python + Node)
5. pip-licenses / license-checker (SBOM + GPL gate)
6. pytest (unit + integration + regression walls)
7. Build (docker build with SHA-pinned base)
-->

## Pre-commit hooks

<!-- What .pre-commit-config.yaml currently enforces:
- gitleaks
- trailing-whitespace
- end-of-file-fixer
- check-yaml
- check-added-large-files
- check-merge-conflict
- detect-private-key
-->

## SAST / SCA config state

- **SonarCloud:** {{SONARCLOUD_STATUS}}
- **Snyk:** {{SNYK_STATUS}}
- **Accepted CVEs:** live in `.snyk`; each has justification + expiry (30-day review window).

## Branch protection

- `main` requires PR + passing checks.
- No force-push to `main`.

## Action pins

<!-- All actions/* in .github/workflows/ pinned to SHA digests, not floating tags. -->

## Dockerfile base pin

<!-- Current pinned base image tag. Update when bumped. -->

## Known drift from Layer 1

<!-- If Layer 1 is configured. Format as in BACKEND_STATE.md. -->
