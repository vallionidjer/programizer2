#!/bin/bash
# review-changes.sh — plain-English summary of uncommitted changes.
#
# For users who don't want to memorize git incantations. Prints:
#   1. A counts line (N new files, M modified, K deleted)
#   2. A per-file summary
#   3. An optional full diff dump if the user passes --full
#
# USAGE
#   scripts/review-changes.sh               # short summary
#   scripts/review-changes.sh --full        # summary + full diff
#   scripts/review-changes.sh --files       # just the file list
#   scripts/review-changes.sh --repo=<path> # run against a different repo

set -euo pipefail

REPO="$(cd "$(dirname "$0")/.." && pwd)"
MODE="summary"

while [[ $# -gt 0 ]]; do
  case "$1" in
    --full) MODE="full"; shift ;;
    --files) MODE="files"; shift ;;
    --repo=*) REPO="${1#--repo=}"; shift ;;
    --repo) REPO="$2"; shift 2 ;;
    --help|-h)
      sed -n '2,15p' "$0"
      exit 0
      ;;
    *) echo "Unknown argument: $1" >&2; exit 1 ;;
  esac
done

cd "$REPO"

# Count changes
NEW=$(git status --porcelain | grep -c '^??' || true)
MODIFIED=$(git status --porcelain | grep -cE '^[AMR] ' || true)
MODIFIED_UNSTAGED=$(git status --porcelain | grep -cE '^ M' || true)
DELETED=$(git status --porcelain | grep -cE '^[ D]D' || true)
STAGED=$(git status --porcelain | grep -cE '^[AMRD] ' || true)

TOTAL=$((NEW + MODIFIED + MODIFIED_UNSTAGED + DELETED))

if [[ $TOTAL -eq 0 ]]; then
  echo "Nothing to review — working tree is clean."
  exit 0
fi

echo "Changes since last commit in $REPO:"
echo
echo "  New files (untracked):    $NEW"
echo "  Modified (staged):        $MODIFIED"
echo "  Modified (unstaged):      $MODIFIED_UNSTAGED"
echo "  Deleted:                  $DELETED"
echo "  Total touched:            $TOTAL"
echo

if [[ "$MODE" == "files" ]]; then
  echo "File list:"
  git status --short
  exit 0
fi

echo "Per-file summary:"
git status --short | while read -r line; do
  STATUS="${line:0:2}"
  FILE="${line:3}"
  case "$STATUS" in
    "??") LABEL="new file  " ;;
    "A ") LABEL="staged new" ;;
    "M ") LABEL="staged mod" ;;
    " M") LABEL="unstaged  " ;;
    "MM") LABEL="both mod  " ;;
    "D ") LABEL="staged del" ;;
    " D") LABEL="unstaged del" ;;
    "R ") LABEL="renamed   " ;;
    *)    LABEL="$STATUS       " ;;
  esac
  # Add approximate size for new files, line delta for modified
  if [[ "$STATUS" == "??" && -f "$FILE" ]]; then
    SIZE=$(wc -l < "$FILE" 2>/dev/null || echo "?")
    echo "  [$LABEL] $FILE  (${SIZE} lines)"
  elif [[ "$STATUS" == " M" || "$STATUS" == "M " || "$STATUS" == "MM" ]]; then
    DELTA=$(git diff HEAD -- "$FILE" 2>/dev/null | awk '/^\+[^+]/{p++} /^-[^-]/{m++} END{print "+"(p?p:0)"/-"(m?m:0)}')
    echo "  [$LABEL] $FILE  ($DELTA lines)"
  else
    echo "  [$LABEL] $FILE"
  fi
done

if [[ "$MODE" == "full" ]]; then
  echo
  echo "Full diff:"
  echo "==================================="
  git diff HEAD
fi

echo
echo "Commands for next steps:"
echo "  scripts/review-changes.sh --full         # See the full diff"
echo "  git diff HEAD -- <file>                  # See diff for one file"
echo "  git add <file>                           # Stage a file"
echo "  git checkout -- <file>                   # Discard unstaged changes to a file"
echo "  git commit -m 'your message'             # Commit staged changes"
echo "  git restore --staged <file>              # Un-stage a staged file"
