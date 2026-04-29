#!/bin/bash
# SessionStart hook: inject fresh project context (git HEADs, last session tail,
# top tasks). Replaces the main-chat convention "always read state/SYSTEM_STATE.md
# first" with deterministic delivery of the freshest status signal once per session.
#
# Reads .claude/project.json for tracked_repos — the list of git repos to
# summarise. Falls back to scanning only the current repo root if project.json
# is missing (pre-/init state).

set -euo pipefail

INPUT=$(cat)
CWD=$(echo "$INPUT" | jq -r '.cwd // empty')
[[ -z "$CWD" ]] && exit 0
cd "$CWD"

CONTEXT=""

# Discover tracked repos from project.json.
# Expected schema: { "tracked_repos": [ {"label": "app", "path": "app/"}, ... ] }
# The root repo (path ".") is deliberately NOT included in the per-repo
# summary — it's always the cwd, and Layer 2 state lives there.
CONFIG_PATH=".claude/project.json"
TRACKED=""
if [[ -f "$CONFIG_PATH" ]]; then
  TRACKED=$(jq -r '.tracked_repos // [] | .[] | select(.path != ".") | "\(.label)|\(.path)"' "$CONFIG_PATH" 2>/dev/null || true)
fi

# Per-repo HEAD summary
if [[ -n "$TRACKED" ]]; then
  while IFS='|' read -r label path; do
    [[ -z "$label" || -z "$path" ]] && continue
    # Strip trailing slash for display consistency
    path="${path%/}"
    if [[ -d "$path/.git" ]]; then
      HEAD=$(git -C "$path" log -1 --oneline --no-decorate 2>/dev/null || echo "(git log failed)")
      BRANCH=$(git -C "$path" rev-parse --abbrev-ref HEAD 2>/dev/null || echo "(unknown)")
      # SIGPIPE-safe head: `|| true` catches the 141 that head forces on upstream
      # writer under `set -o pipefail` when there are >10 uncommitted files.
      STATUS=$({ git -C "$path" status --short 2>/dev/null | head -10; } || true)
      CONTEXT+="## ${label} repo (${path}/)"$'\n'
      CONTEXT+="Branch: ${BRANCH}"$'\n'
      CONTEXT+="HEAD: ${HEAD}"$'\n'
      if [[ -n "$STATUS" ]]; then
        CONTEXT+="Uncommitted (first 10):"$'\n'"${STATUS}"$'\n'
      else
        CONTEXT+="Working tree clean."$'\n'
      fi
      CONTEXT+=$'\n'
    fi
  done <<< "$TRACKED"
fi

# Most recent session file + last 20 lines
if [[ -d "state/sessions" ]]; then
  LATEST=$(ls -t state/sessions/*.md 2>/dev/null | grep -v README | head -1 || true)
  if [[ -n "$LATEST" ]]; then
    CONTEXT+="## Most recent session: ${LATEST}"$'\n'
    CONTEXT+="Last 20 lines:"$'\n'"---"$'\n'
    CONTEXT+=$(tail -20 "$LATEST")
    CONTEXT+=$'\n'"---"$'\n\n'
  fi
fi

# Top unblocked tasks from state/tasks.md (if it exists)
if [[ -f "state/tasks.md" ]]; then
  ACTIVE_BLOCK=$(awk '/^## Active/{flag=1;next} /^## /{flag=0} flag' state/tasks.md)
  if [[ -n "$ACTIVE_BLOCK" ]]; then
    # SIGPIPE-safe awk with early exit; grab first 5 task entries.
    TOP_TASKS=$({ echo "$ACTIVE_BLOCK" | awk '/^- \[ \] \*\*T/{count++; if(count>5) exit} {print}'; } || true)
    if [[ -n "$TOP_TASKS" ]]; then
      CONTEXT+="## Top unblocked tasks (state/tasks.md)"$'\n'
      CONTEXT+="$TOP_TASKS"$'\n\n'
    fi
  fi
fi

# If project.json doesn't exist, friendly "run /init" nag.
if [[ ! -f "$CONFIG_PATH" ]]; then
  CONTEXT+="## Setup not yet run"$'\n'
  CONTEXT+="No .claude/project.json found. Run /init to configure this project"$'\n'
  CONTEXT+="(repo layout, territories, audit posture, decisions log style)."$'\n\n'
fi

# Emit JSON (even if CONTEXT is empty, the hook must emit a well-formed object).
jq -n --arg ctx "$CONTEXT" '{
  "hookSpecificOutput": {
    "hookEventName": "SessionStart",
    "additionalContext": $ctx
  }
}'

exit 0
