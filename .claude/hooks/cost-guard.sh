#!/bin/bash
# PreToolUse cost-guard hook for Bash.
#
# Prevents the solo-founder-killing class of incident where an operator or
# agent accidentally runs a cost-sensitive command without noticing:
#
#   - `terraform apply` that creates expensive infra
#   - `aws lambda invoke` in a tight loop on an LLM-backed function
#   - `aws bedrock-runtime invoke-model` with Opus on a large prompt
#   - `aws ecr batch-delete-image` on production images
#   - `docker push` of a multi-GB image layer to ECR
#
# Behavior: emits an additionalContext warning banner (never an allow/ask/deny
# decision — that's the bash-permission-gate's job). Non-blocking.
#
# Hook contract:
#   Receives on stdin: {"tool_name": "Bash", "tool_input": {"command": "..."}, ...}
#   Emits on stdout (when cost-sensitive):
#     {"hookSpecificOutput": {"hookEventName": "PreToolUse",
#                             "additionalContext": "[cost-guard] ..."}}
#   Or nothing (exit 0 with empty stdout) for cost-neutral commands.

set -uo pipefail

INPUT=$(cat)

COMMAND=$(printf '%s' "$INPUT" | python3 -c '
import json, sys
try:
    d = json.load(sys.stdin)
    cmd = d.get("tool_input", {}).get("command", "")
    if not isinstance(cmd, str):
        cmd = ""
    print(cmd)
except Exception:
    pass
' 2>/dev/null)

TOOL_NAME=$(printf '%s' "$INPUT" | python3 -c '
import json, sys
try:
    d = json.load(sys.stdin)
    print(d.get("tool_name", ""))
except Exception:
    pass
' 2>/dev/null)

if [[ "$TOOL_NAME" != "Bash" ]] || [[ -z "$COMMAND" ]]; then
  exit 0
fi

WARNING=""

# Terraform apply — infra mutation; unbounded dollar impact possible
if [[ "$COMMAND" =~ terraform[[:space:]]+(-chdir=[^[:space:]]+[[:space:]]+)?apply ]]; then
  WARNING="COST GUARD: \`terraform apply\` — infra mutation. REVIEW the prior \`terraform plan\` output for new resources, size changes, or NAT Gateway creation (\$32/mo each). LLM endpoint costs, Lambda memory bumps, and CloudWatch log retention changes all land here. Aborting the apply after seeing unexpected deltas is cheaper than cleanup."
fi

# Terraform destroy — always warn
if [[ -z "$WARNING" ]] && [[ "$COMMAND" =~ terraform[[:space:]]+(-chdir=[^[:space:]]+[[:space:]]+)?destroy ]]; then
  WARNING="COST GUARD: \`terraform destroy\` — removes infra. Data in DynamoDB tables and S3 buckets will be destroyed unless prevent_destroy is set. VERIFY your env target before confirming."
fi

# aws lambda invoke — potentially expensive if it triggers a billed LLM call
if [[ -z "$WARNING" ]] && [[ "$COMMAND" =~ aws[[:space:]]+lambda[[:space:]]+invoke ]]; then
  WARNING="COST GUARD: \`aws lambda invoke\` — this runs the live Lambda and can trigger billed Bedrock/LLM calls (Opus at ~\$15/1M input tokens). For smoke/probe, prefer \`aws lambda get-function-configuration\` (static read, free). If you MUST invoke, use a single invocation, not a loop."
fi

# Bedrock direct invocation
if [[ -z "$WARNING" ]] && [[ "$COMMAND" =~ aws[[:space:]]+bedrock(-runtime)?[[:space:]]+invoke-model ]]; then
  WARNING="COST GUARD: \`aws bedrock-runtime invoke-model\` — billed per input+output token. Opus is ~\$15/1M input + \$75/1M output. For testing, use the cheapest model variant (Haiku at ~\$0.25/1M input) and small max_tokens. Full-Opus inference at scale has bitten solo founders."
fi

# ECR image push — egress + storage cost on large layers
if [[ -z "$WARNING" ]] && [[ "$COMMAND" =~ docker[[:space:]]+push ]]; then
  WARNING="COST GUARD: \`docker push\` — ECR storage at \$0.10/GB/mo + retrieval cost on pull. For multi-GB images, consider whether this push replaces an existing tag (negligible delta) or adds a new one (full-size add). Check ECR lifecycle policy is pruning old images."
fi

# ECR batch-delete — irreversible image deletion
if [[ -z "$WARNING" ]] && [[ "$COMMAND" =~ aws[[:space:]]+ecr[[:space:]]+batch-delete ]]; then
  WARNING="COST GUARD: \`aws ecr batch-delete-image\` — IRREVERSIBLE image deletion. If any Lambda in any env is pinned to one of the deleted digests, the function breaks on next cold start. Check image_digest across ALL envs before proceeding."
fi

# CloudFormation stack delete
if [[ -z "$WARNING" ]] && [[ "$COMMAND" =~ aws[[:space:]]+cloudformation[[:space:]]+delete-stack ]]; then
  WARNING="COST GUARD: \`aws cloudformation delete-stack\` — removes whatever the stack manages. Review the stack's resources first with \`describe-stack-resources\`."
fi

# ECS / Batch job submission — compute cost
if [[ -z "$WARNING" ]] && [[ "$COMMAND" =~ aws[[:space:]]+(ecs[[:space:]]+run-task|batch[[:space:]]+submit-job) ]]; then
  WARNING="COST GUARD: \`aws ecs/batch run\` — submits a compute job. Verify the task definition's CPU/memory cap and the run duration before scheduling."
fi

# EC2 run-instances — hourly compute
if [[ -z "$WARNING" ]] && [[ "$COMMAND" =~ aws[[:space:]]+ec2[[:space:]]+run-instances ]]; then
  WARNING="COST GUARD: \`aws ec2 run-instances\` — starts a billed EC2 instance. Remember to terminate afterward (\`aws ec2 terminate-instances\`). Forgotten instances are the #1 solo-founder billing surprise."
fi

# CloudWatch Cost Explorer — charged per call
if [[ -z "$WARNING" ]] && [[ "$COMMAND" =~ aws[[:space:]]+ce[[:space:]]+get-cost ]]; then
  WARNING="COST GUARD (info): \`aws ce get-cost-*\` — Cost Explorer API calls are \$0.01 each. For repeated monitoring, cache results locally rather than re-fetching."
fi

if [[ -z "$WARNING" ]]; then
  exit 0
fi

python3 <<PYEOF
import json
print(json.dumps({
    "hookSpecificOutput": {
        "hookEventName": "PreToolUse",
        "additionalContext": "[cost-guard] $WARNING"
    }
}))
PYEOF

exit 0
