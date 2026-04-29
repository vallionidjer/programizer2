#!/bin/bash
# SessionStart hook: git-drift-detector.
#
# Emits a warning into SessionStart additionalContext if any commit in any of
# the tracked repos (within LOOKBACK_DAYS) is NOT referenced in any scribe-owned
# state file. Catches "scribe missed a commit" / orphan commit / narrative drift.
#
# Reads tracked_repos from .claude/project.json. Non-fatal — if this hook fails,
# the session still opens; the warning is advisory.
#
# SIGPIPE discipline: pipelines that might close stdin early (head/awk/grep -q)
# are wrapped in `{ … ;} || true` to prevent `set -o pipefail` from propagating 141.

set -uo pipefail

INPUT=$(cat)
CWD=$(echo "$INPUT" | jq -r '.cwd // empty' 2>/dev/null || true)
[[ -z "$CWD" ]] && { echo '{}'; exit 0; }
cd "$CWD" 2>/dev/null || { echo '{}'; exit 0; }

LOOKBACK_DAYS=${GIT_DRIFT_LOOKBACK_DAYS:-3}

# Collect (label, path) tuples for tracked repos from project.json.
# Schema: { "tracked_repos": [ {"label": "monorepo", "path": "."}, ... ] }
CONFIG_PATH=".claude/project.json"
REPO_TUPLES=""
if [[ -f "$CONFIG_PATH" ]]; then
  REPO_TUPLES=$(jq -r '.tracked_repos // [] | .[] | "\(.label)|\(.path)"' "$CONFIG_PATH" 2>/dev/null || true)
fi

# Fallback: if no project.json, scan only the current repo.
if [[ -z "$REPO_TUPLES" ]]; then
  REPO_TUPLES="monorepo|."
fi

# Gather commits from each tracked repo.
ALL_COMMITS=""
while IFS='|' read -r LABEL REPO_PATH; do
  [[ -z "$LABEL" || -z "$REPO_PATH" ]] && continue
  [[ -d "$REPO_PATH/.git" ]] || continue
  COMMITS=$(git -C "$REPO_PATH" log --since="${LOOKBACK_DAYS} days ago" \
    --format="%h|%s" 2>/dev/null || true)
  [[ -z "$COMMITS" ]] && continue
  while IFS= read -r line; do
    [[ -z "$line" ]] && continue
    ALL_COMMITS+="$LABEL|$line"$'\n'
  done <<< "$COMMITS"
done <<< "$REPO_TUPLES"

# Build the set of scribe-owned state files to scan for references.
# A commit is "recorded" if its short SHA appears in any of these files.
#
# Scope: sessions/*.md + tasks.md + (optional) AUDIT_LEDGER.md. Fix-cycle
# commits attached to a finalized session via AUDIT_LEDGER must not false-
# positive as orphans.
#
# Scribe self-referential commits (subject prefix `scribe(`) are skipped — a
# scribe commit updates state files to describe OTHER commits, so its own SHA
# won't appear in its own output.
ORPHANS=""
ORPHAN_COUNT=0

SCAN_FILES=()
for candidate in state/AUDIT_LEDGER.md state/tasks.md; do
  [[ -f "$candidate" ]] && SCAN_FILES+=("$candidate")
done
if [[ -d "state/sessions" ]]; then
  shopt -s nullglob
  for f in state/sessions/*.md; do
    SCAN_FILES+=("$f")
  done
  shopt -u nullglob
fi

if [[ ${#SCAN_FILES[@]} -gt 0 ]]; then
  while IFS='|' read -r repo short_sha subject; do
    [[ -z "$short_sha" ]] && continue
    [[ "$subject" == scribe\(* ]] && continue
    [[ "$subject" =~ ^scribe[[:space:]:\(] ]] && continue
    if ! { grep -lq "$short_sha" "${SCAN_FILES[@]}" 2>/dev/null; } ; then
      ORPHANS+=" - ${repo} | ${short_sha} | ${subject}"$'\n'
      ORPHAN_COUNT=$((ORPHAN_COUNT + 1))
    fi
  done <<< "$ALL_COMMITS"
fi

# Emit JSON with warning ONLY if orphans exist.
if [[ $ORPHAN_COUNT -gt 0 ]]; then
  CONTEXT="## ⚠ GIT-DRIFT DETECTED — ${ORPHAN_COUNT} orphan commit(s) (${LOOKBACK_DAYS}d lookback)"$'\n\n'
  CONTEXT+="The following commits exist in git but are NOT referenced in any"$'\n'
  CONTEXT+="scribe-owned state file (state/sessions/*.md, state/AUDIT_LEDGER.md,"$'\n'
  CONTEXT+="or state/tasks.md). Usually this means a scribe Mode A fire was"$'\n'
  CONTEXT+="skipped entirely. To reconcile: fire the scribe in Mode C"$'\n'
  CONTEXT+="(consistency sweep) to back-fill the scribe record."$'\n\n'
  CONTEXT+="Format: repo | short SHA | commit subject"$'\n\n'
  CONTEXT+="$ORPHANS"

  jq -n --arg ctx "$CONTEXT" '{
    "hookSpecificOutput": {
      "hookEventName": "SessionStart",
      "additionalContext": $ctx
    }
  }' || echo '{}'
else
  echo '{"hookSpecificOutput":{"hookEventName":"SessionStart","additionalContext":""}}'
fi

exit 0
