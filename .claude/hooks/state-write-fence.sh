#!/bin/bash
# PreToolUse hook: block Write/Edit to state/** from anyone except the scribe.
# Layer 2 state is exclusively the scribe's territory per the 3-layer model.
#
# The scribe agent name is configurable via .claude/project.json "scribe_agent".
# Default: state-historian-masterbot.

set -euo pipefail

INPUT=$(cat)

FILE_PATH=$(echo "$INPUT" | jq -r '.tool_input.file_path // empty')

# Bail fast if path is outside state/
case "$FILE_PATH" in
  */state/*|state/*)
    ;;
  *)
    exit 0
    ;;
esac

# Resolve scribe agent name from project.json (default state-historian-masterbot).
# Script dir = .claude/hooks; repo root = two dirs up.
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
REPO_ROOT="$(dirname "$(dirname "$SCRIPT_DIR")")"
CONFIG_PATH="$REPO_ROOT/.claude/project.json"

SCRIBE_AGENT="state-historian-masterbot"
if [[ -f "$CONFIG_PATH" ]]; then
  RESOLVED=$(jq -r '.scribe_agent // empty' "$CONFIG_PATH" 2>/dev/null || true)
  if [[ -n "$RESOLVED" ]]; then
    SCRIBE_AGENT="$RESOLVED"
  fi
fi

# Extract agent_type (empty for main chat; populated for subagent tool calls)
AGENT_TYPE=$(echo "$INPUT" | jq -r '.agent_type // empty')

# Allow only the configured scribe
if [[ "$AGENT_TYPE" == "$SCRIBE_AGENT" ]]; then
  exit 0
fi

# Build caller label for the denial message
if [[ -z "$AGENT_TYPE" ]]; then
  CALLER="main-chat"
else
  CALLER="subagent=$AGENT_TYPE"
fi

# Deny via hookSpecificOutput JSON (PreToolUse permission decision)
jq -n --arg path "$FILE_PATH" --arg caller "$CALLER" --arg scribe "$SCRIBE_AGENT" '{
  "hookSpecificOutput": {
    "hookEventName": "PreToolUse",
    "permissionDecision": "deny",
    "permissionDecisionReason": ("state/** is exclusively the " + $scribe + " (scribe) territory (Layer 2 of the 3-layer source-of-truth model). Write attempt on " + $path + " by " + $caller + " blocked. Route this through the scribe: spawn " + $scribe + " with Mode A (per-commit update) or Mode B (session narrative).")
  }
}'

exit 0
