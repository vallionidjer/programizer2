---
paths:
  - "**/*.tf"
  - "**/*.tfvars"
  - "**/terraform.*"
  - "infrastructure/**"
---

# Infra rules (Terraform / IaC)

Loaded when touching Terraform or infrastructure files.

## Owner

`infra-engineer` is the sole author of infrastructure code inside the infra path configured in `.claude/project.json` (`infra_path`, default `infrastructure/`).

## Cross-workstream specifications

If your project has a runtime spec contract (Lambda memory/timeout budgets, compute sizing, database capacity, VPC layout) that must match between the infra code and the app code, that contract lives in `state/INFRA_STATE.md` under a "Cross-workstream specification" section. Read it every task. The scribe maintains it; it is the canonical source of truth, not the Terraform or the app code individually.

## Universal rules worth enforcing from day 1

These are domain-agnostic and should survive templating:

- **Least-privilege IAM.** Reject `"Action": "*"`. Reject `"Resource": "*"` unless the action is genuinely list-level (e.g., `s3:ListAllMyBuckets`). Scope every resource ARN to the tenant / environment / account.
- **Version pinning.** Terraform providers pinned to specific versions (not `~>` floating). Action pins to SHA digests (CI/CD territory but infra care about it too for any reusable workflow).
- **State protection.** `prevent_destroy = true` on anything holding data (KMS keys, long-lived buckets, production databases). If a module is designed for `terraform destroy` to be safe, document that explicitly.
- **Multi-tenant isolation.** For any multi-tenant product: S3 bucket policy enforces per-tenant key prefix. DynamoDB IAM conditions enforce `dynamodb:LeadingKeys`. Any cross-tenant access is a P0.
- **Region discipline.** If you have a data-residency requirement (GDPR, EU-only, similar), every resource must be in the allowed regions. No `us-*` references snuck in for "testing." Any violation is a P0.

## Project-specific binding decisions

See `state/DECISIONS_APPEND.md` or `state/ADR/`. Categories commonly affecting infra:
- Region/residency constraints (EU-only, specific regions, multi-region replication off)
- Provider / model pinning (if using managed LLM endpoints with specific inference profiles)
- Killswitch provisioning (fallback paths must stay provisioned even when unused)
- Network egress allowlists (DNS Firewall rules, allowed hostnames)
- Encryption keys (which are customer-managed vs AWS-managed)

## File-by-file / per-module detail

`state/INFRA_STATE.md` — maintained by the scribe after every clean infra audit pass. Contains module coded-status table, cross-workstream Lambda spec (if applicable), and known drift from Layer 1.

## Ownership boundaries

- `infra-engineer` does NOT write Python, frontend, or CI/CD workflows.
- Never run `terraform apply` against a real AWS account unprompted. You write the code, run `plan`, and commit. Actual apply is user-gated.
- `terraform apply` triggers the cost-guard hook banner. Read it before approving.

## Post-commit flow

Same 4-lens audit + scribe Mode A. After `terraform apply` specifically: fire `runtime-verifier` (if available) to smoke-test the live environment. See `.claude/rules/orchestration.md` for full sequence.
