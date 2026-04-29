#!/bin/bash
# sync-from-upstream.sh — pull orchestration updates from an upstream programizer-based repo.
#
# Purpose: when the upstream programizer template (or a parent project you forked from)
# evolves its hooks / rules / agents / scripts, pull those changes into this repo with
# a documented strip pipeline, then leave a `git diff` for you to review before committing.
#
# Never auto-commits. Always leaves changes in the working tree for review.
#
# USAGE
#   scripts/sync-from-upstream.sh --upstream=/path/to/programizer
#   scripts/sync-from-upstream.sh --upstream=/path/to/programizer --dry-run
#   scripts/sync-from-upstream.sh --upstream=https://github.com/your/programizer-fork.git
#
# Set UPSTREAM_PATH environment variable to avoid passing --upstream every time:
#   export UPSTREAM_PATH=/path/to/programizer
#   scripts/sync-from-upstream.sh
#
# WHAT GETS SYNCED (the allowlist)
#   .claude/hooks/*.{sh,py}        — hook scripts (always generic)
#   .claude/rules/*.md             — rule files (strip upstream-brand tokens)
#   .claude/agents/*.md            — agent definitions (strip upstream-brand tokens)
#   .claude/skills/init/SKILL.md   — init skill (strip upstream-brand tokens)
#   .claude/settings.json          — hook wiring + permissions (merge, don't overwrite)
#   scripts/sync-from-upstream.sh  — this script itself (strip upstream-brand tokens)
#   scripts/review-changes.sh      — review helper (generic)
#   scripts/test-hooks.sh          — hook smoke test (generic)
#
# WHAT IS NOT SYNCED (explicit blacklist — the template is config, not content)
#   CLAUDE.md                      — your project name / layout stamped in
#   state/**                       — your project's Layer 2 narrative
#   .claude/project.json           — your project's configuration
#   .claude/agent-memory/**        — per-agent persistent memory
#   .gitignore, .gitattributes     — project-specific paths
#   README.md                      — your project's README
#   All your code, tests, infra, CI workflows
#
# STRIP PIPELINE
#   Reads scripts/strip-rules.sh (source rules — edit to match your customizations).
#   Each generic file pulled from upstream is passed through the strip rules before
#   landing in your working tree.

set -euo pipefail

# ---------------------------------------------------------------------------
# Parse arguments
# ---------------------------------------------------------------------------

UPSTREAM="${UPSTREAM_PATH:-}"
DRY_RUN=0

while [[ $# -gt 0 ]]; do
  case "$1" in
    --upstream=*)
      UPSTREAM="${1#--upstream=}"
      shift
      ;;
    --upstream)
      UPSTREAM="$2"
      shift 2
      ;;
    --dry-run)
      DRY_RUN=1
      shift
      ;;
    --help|-h)
      sed -n '2,40p' "$0"
      exit 0
      ;;
    *)
      echo "Unknown argument: $1" >&2
      echo "Run $0 --help for usage." >&2
      exit 1
      ;;
  esac
done

if [[ -z "$UPSTREAM" ]]; then
  echo "Error: --upstream not specified (and UPSTREAM_PATH env var is empty)." >&2
  echo "Run $0 --help for usage." >&2
  exit 1
fi

# ---------------------------------------------------------------------------
# Resolve upstream (local path or git URL)
# ---------------------------------------------------------------------------

if [[ "$UPSTREAM" =~ ^https?:// || "$UPSTREAM" =~ ^git@ ]]; then
  # Clone to a temp dir
  TMP_CLONE=$(mktemp -d /tmp/programizer-upstream-XXXXXX)
  echo "Cloning $UPSTREAM to $TMP_CLONE..."
  git clone --depth 1 "$UPSTREAM" "$TMP_CLONE" >&2
  UPSTREAM_DIR="$TMP_CLONE"
  CLEANUP_UPSTREAM=1
else
  UPSTREAM_DIR="$UPSTREAM"
  CLEANUP_UPSTREAM=0
fi

if [[ ! -d "$UPSTREAM_DIR" ]]; then
  echo "Error: upstream path '$UPSTREAM_DIR' is not a directory." >&2
  exit 1
fi

if [[ ! -d "$UPSTREAM_DIR/.claude" ]]; then
  echo "Error: '$UPSTREAM_DIR' does not look like a programizer-based repo (no .claude/ directory)." >&2
  exit 1
fi

# ---------------------------------------------------------------------------
# Local repo root
# ---------------------------------------------------------------------------

LOCAL_ROOT="$(cd "$(dirname "$0")/.." && pwd)"

echo "Upstream: $UPSTREAM_DIR"
echo "Local:    $LOCAL_ROOT"
echo "Dry-run:  $([[ $DRY_RUN -eq 1 ]] && echo yes || echo no)"
echo

# ---------------------------------------------------------------------------
# Load strip rules (edit scripts/strip-rules.sh to customize)
# ---------------------------------------------------------------------------

STRIP_RULES="$LOCAL_ROOT/scripts/strip-rules.sh"
if [[ ! -f "$STRIP_RULES" ]]; then
  echo "Warning: $STRIP_RULES not found — no strip rules will be applied." >&2
  echo "         Create it to customize the strip pipeline (see comments below)." >&2
  STRIP_RULES=""
fi

# Apply strip rules to a file on stdin; emit to stdout.
# The rules file should define a bash function `strip_stdin` that reads stdin,
# applies sed/awk transforms, and writes to stdout.
apply_strip() {
  if [[ -z "$STRIP_RULES" ]]; then
    cat
    return
  fi
  # Source the rules in a subshell and invoke strip_stdin.
  (
    source "$STRIP_RULES"
    strip_stdin
  )
}

# ---------------------------------------------------------------------------
# The sync allowlist
# ---------------------------------------------------------------------------

# Pairs of (upstream_relative_path, local_relative_path).
# Many entries have identical paths; we separate them to allow renames if needed.
SYNC_FILES=(
  ".claude/hooks/bash-permission-gate.py"
  ".claude/hooks/cost-guard.sh"
  ".claude/hooks/git-drift-detector.sh"
  ".claude/hooks/precompact-gate.py"
  ".claude/hooks/session-start-context.sh"
  ".claude/hooks/state-write-fence.sh"
  ".claude/hooks/subagent-stop-receipt.py"
  ".claude/hooks/_examples/sync-external-docs.sh.example"
  ".claude/rules/orchestration.md"
  ".claude/rules/state.md"
  ".claude/rules/backend.md"
  ".claude/rules/frontend.md"
  ".claude/rules/infra.md"
  ".claude/rules/cicd.md"
  ".claude/agents/backend-engineer.md"
  ".claude/agents/frontend-engineer.md"
  ".claude/agents/infra-engineer.md"
  ".claude/agents/cicd-engineer.md"
  ".claude/agents/correctness-auditor.md"
  ".claude/agents/security-auditor.md"
  ".claude/agents/performance-auditor.md"
  ".claude/agents/test-quality-auditor.md"
  ".claude/agents/state-historian-masterbot.md"
  ".claude/agents/git-historian.md"
  ".claude/agents/runtime-verifier.md"
  ".claude/skills/init/SKILL.md"
  "scripts/review-changes.sh"
  "scripts/test-hooks.sh"
)

# ---------------------------------------------------------------------------
# Sync loop
# ---------------------------------------------------------------------------

CHANGED_FILES=()
MISSING_UPSTREAM=()
IDENTICAL=()

for rel in "${SYNC_FILES[@]}"; do
  UP="$UPSTREAM_DIR/$rel"
  LOCAL="$LOCAL_ROOT/$rel"

  if [[ ! -f "$UP" ]]; then
    MISSING_UPSTREAM+=("$rel")
    continue
  fi

  # Apply strip rules
  STRIPPED=$(apply_strip < "$UP")

  if [[ -f "$LOCAL" ]]; then
    CURRENT=$(cat "$LOCAL")
    if [[ "$STRIPPED" == "$CURRENT" ]]; then
      IDENTICAL+=("$rel")
      continue
    fi
  fi

  if [[ $DRY_RUN -eq 1 ]]; then
    CHANGED_FILES+=("$rel (would update)")
  else
    mkdir -p "$(dirname "$LOCAL")"
    printf '%s' "$STRIPPED" > "$LOCAL"
    # Preserve executable bit if upstream file is executable
    if [[ -x "$UP" ]]; then
      chmod +x "$LOCAL"
    fi
    CHANGED_FILES+=("$rel")
  fi
done

# ---------------------------------------------------------------------------
# Summary
# ---------------------------------------------------------------------------

echo "Sync summary:"
echo "  Changed: ${#CHANGED_FILES[@]}"
echo "  Identical (skipped): ${#IDENTICAL[@]}"
echo "  Missing in upstream: ${#MISSING_UPSTREAM[@]}"
echo

if [[ ${#CHANGED_FILES[@]} -gt 0 ]]; then
  echo "Changed files:"
  for f in "${CHANGED_FILES[@]}"; do
    echo "  - $f"
  done
  echo
fi

if [[ ${#MISSING_UPSTREAM[@]} -gt 0 ]]; then
  echo "Files expected but missing in upstream (investigate):"
  for f in "${MISSING_UPSTREAM[@]}"; do
    echo "  - $f"
  done
  echo
fi

# Cleanup cloned upstream if we created it
if [[ $CLEANUP_UPSTREAM -eq 1 ]]; then
  rm -rf "$TMP_CLONE"
fi

if [[ $DRY_RUN -eq 1 ]]; then
  echo "Dry-run: no files modified."
  exit 0
fi

echo "Review the changes:"
echo "  scripts/review-changes.sh"
echo
echo "Or directly with git:"
echo "  git status"
echo "  git diff"
echo
echo "Commit what you want to keep; discard the rest with 'git checkout -- <file>'."
