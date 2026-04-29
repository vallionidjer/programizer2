# INFRA_STATE — {{PROJECT_NAME}}

> Per-module infra detail. Maintained by the scribe after every clean infra audit pass.
> Remove this file if infra is not an enabled territory.

## Module layout

```
{{INFRA_PATH}}/
├── bootstrap/           # State bucket + lock table (one-time setup)
├── environments/
│   ├── dev/
│   ├── staging/
│   └── prod/
└── modules/
    ├── <module-name>/
    └── ...
```

## Per-module coded status

| Module | Status | Notes |
|---|---|---|
<!-- Example:
| vpc | CODED | Pre-wired endpoints |
| lambda | EMPTY | Backlog — see cross-workstream spec below |
-->

## CROSS-WORKSTREAM: Runtime Specification

<!-- THE AUTHORITATIVE SPEC that infra-engineer must implement.
     Read every task. This is the contract between application code and infra.

     Typical sections:
     - **Function budgets:** per-function memory, timeout, VPC attachment, env vars
     - **Database sizing:** table / instance sizing, RCU/WCU or throughput
     - **Storage layer:** bucket naming, key prefix conventions, lifecycle policies
     - **Network:** VPC layout, subnet allocation, security groups
     - **IAM:** role boundaries, policy attachment points
     - **Secrets:** which secrets exist, rotation, what references them
     - **Regions:** allowed regions per data-residency requirements
-->

<!-- TODO: populated by the team / the first infra-engineer pass. -->

## Known drift from Layer 1

<!-- If Layer 1 is configured. Format as in BACKEND_STATE.md. -->
