#!/bin/bash
# Smoke-test all .claude/hooks/ to catch silent breakage.
# Runs each hook with synthetic input, asserts it exits cleanly and
# (where applicable) emits valid JSON with expected keys.
#
# Exit codes:
#   0 — all tests passed
#   1 — one or more tests failed

set -uo pipefail

REPO_ROOT="$(cd "$(dirname "$0")/.." && pwd)"
HOOK_DIR="$REPO_ROOT/.claude/hooks"
PASS=0
FAIL=0

GREEN=$'\e[32m'
RED=$'\e[31m'
YELLOW=$'\e[33m'
RESET=$'\e[0m'

pass() {
  echo "${GREEN}✓${RESET} $1"
  PASS=$((PASS + 1))
}

fail() {
  echo "${RED}✗${RESET} $1"
  echo "    $2"
  FAIL=$((FAIL + 1))
}

section() {
  echo
  echo "${YELLOW}— $1${RESET}"
}

run_hook() {
  # Run a hook with given stdin input; capture stdout + exit code.
  # Use here-string (<<<) to avoid SIGPIPE under `set -o pipefail` if the
  # hook closes stdin early.
  local hook_path="$1"
  local input="$2"
  OUTPUT=$("$hook_path" 2>&1 <<< "$input")
  EXIT_CODE=$?
}

has_json_key() {
  local key_path="$1"
  echo "$OUTPUT" | python3 -c "
import json, sys
try:
    d = json.load(sys.stdin)
except Exception:
    sys.exit(1)
path = '$key_path'.strip('.').split('.')
cur = d
for k in path:
    if not isinstance(cur, dict) or k not in cur:
        sys.exit(1)
    cur = cur[k]
sys.exit(0)
" 2>/dev/null
}

# -----------------------------------------------------------------------------

echo "Testing programizer .claude/hooks/"
echo "Repo root: $REPO_ROOT"
echo

# -----------------------------------------------------------------------------
section "state-write-fence.sh"

run_hook "$HOOK_DIR/state-write-fence.sh" \
  '{"tool_input":{"file_path":"state/SYSTEM_STATE.md"},"agent_type":"","cwd":"'"$REPO_ROOT"'"}'
if [[ $EXIT_CODE -eq 0 ]] && has_json_key '.hookSpecificOutput.permissionDecision'; then
  if echo "$OUTPUT" | grep -q '"deny"'; then
    pass "denies main-chat write to state/"
  else
    fail "denies main-chat write to state/" "decision was not 'deny'"
  fi
else
  fail "denies main-chat write to state/" "exit=$EXIT_CODE output=$OUTPUT"
fi

run_hook "$HOOK_DIR/state-write-fence.sh" \
  '{"tool_input":{"file_path":"state/foo.md"},"agent_type":"state-historian-masterbot","cwd":"'"$REPO_ROOT"'"}'
if [[ $EXIT_CODE -eq 0 && -z "$OUTPUT" ]]; then
  pass "allows scribe write to state/"
else
  fail "allows scribe write to state/" "exit=$EXIT_CODE output=$OUTPUT"
fi

run_hook "$HOOK_DIR/state-write-fence.sh" \
  '{"tool_input":{"file_path":"CLAUDE.md"},"agent_type":"backend-engineer","cwd":"'"$REPO_ROOT"'"}'
if [[ $EXIT_CODE -eq 0 && -z "$OUTPUT" ]]; then
  pass "ignores non-state path"
else
  fail "ignores non-state path" "exit=$EXIT_CODE output=$OUTPUT"
fi

# -----------------------------------------------------------------------------
section "session-start-context.sh"

run_hook "$HOOK_DIR/session-start-context.sh" \
  '{"cwd":"'"$REPO_ROOT"'","source":"startup"}'
if [[ $EXIT_CODE -eq 0 ]] && has_json_key '.hookSpecificOutput.additionalContext'; then
  pass "emits session context"
else
  fail "emits session context" "exit=$EXIT_CODE output=$OUTPUT"
fi

# -----------------------------------------------------------------------------
section "subagent-stop-receipt.py"

TMP_TRANSCRIPT=$(mktemp /tmp/test-hooks-transcript-XXXXXX.jsonl)
cat > "$TMP_TRANSCRIPT" << 'TRANSCRIPT'
{"type":"assistant","content":[{"type":"tool_use","name":"Read","input":{"file_path":"/tmp/x"},"id":"a1"}]}
{"type":"user","content":[{"type":"tool_result","tool_use_id":"a1","content":"ok"}]}
TRANSCRIPT

run_hook "$HOOK_DIR/subagent-stop-receipt.py" \
  '{"agent_type":"test-agent","agent_id":"agent-test123","agent_transcript_path":"'"$TMP_TRANSCRIPT"'","last_assistant_message":"Done.","cwd":"'"$REPO_ROOT"'"}'
rm -f "$TMP_TRANSCRIPT"

if [[ $EXIT_CODE -eq 0 ]] && has_json_key '.hookSpecificOutput.additionalContext'; then
  if echo "$OUTPUT" | grep -q 'test-agent'; then
    pass "emits receipt for subagent completion"
  else
    fail "emits receipt for subagent completion" "agent_type not in output"
  fi
else
  fail "emits receipt for subagent completion" "exit=$EXIT_CODE output=$OUTPUT"
fi

run_hook "$HOOK_DIR/subagent-stop-receipt.py" '{}'
if [[ $EXIT_CODE -eq 0 ]]; then
  pass "handles empty payload without crashing"
else
  fail "handles empty payload without crashing" "exit=$EXIT_CODE"
fi

# -----------------------------------------------------------------------------
section "precompact-gate.py"

run_hook "$HOOK_DIR/precompact-gate.py" '{"cwd":"'"$REPO_ROOT"'"}'
if [[ $EXIT_CODE -eq 0 ]]; then
  if [[ -z "$OUTPUT" ]]; then
    pass "precompact-gate allows (repo is clean / no sessions)"
  elif echo "$OUTPUT" | grep -q '"decision":\s*"block"'; then
    pass "precompact-gate blocks (repo is dirty or session file is behind)"
  else
    fail "precompact-gate produces valid output" "unexpected output: $OUTPUT"
  fi
else
  fail "precompact-gate produces valid output" "exit=$EXIT_CODE output=$OUTPUT"
fi

# -----------------------------------------------------------------------------
section "bash-permission-gate.py"

check_gate() {
  local name="$1" cmd="$2" expected="$3"
  local payload
  payload=$(python3 -c 'import json,sys; print(json.dumps({"tool_name":"Bash","tool_input":{"command":sys.argv[1]}}))' "$cmd")
  run_hook "$HOOK_DIR/bash-permission-gate.py" "$payload"
  if [[ $EXIT_CODE -ne 0 ]]; then
    fail "$name" "hook exit=$EXIT_CODE cmd=$cmd output=$OUTPUT"
    return
  fi
  local actual
  actual=$(python3 -c '
import json, sys
raw = sys.stdin.read()
if not raw.strip():
    print("UNKNOWN"); sys.exit(0)
try:
    d = json.loads(raw)
    dec = d.get("hookSpecificOutput", {}).get("permissionDecision", "")
    if dec == "allow":   print("SAFE")
    elif dec == "ask":   print("DESTRUCTIVE")
    elif dec == "deny":  print("HARD_DENY")
    elif dec == "":      print("UNKNOWN")
    else:                print("BAD:" + dec)
except Exception as e:
    print("PARSE_ERROR:" + str(e))
' <<< "$OUTPUT")
  if [[ "$actual" == "$expected" ]]; then
    pass "$name [$expected]"
  else
    fail "$name" "cmd=$cmd expected=$expected actual=$actual output=$OUTPUT"
  fi
}

# Core equivalence-class coverage
check_gate "plain git status"                "git status"                            "SAFE"
check_gate "plain terraform apply"           "terraform apply"                       "DESTRUCTIVE"
check_gate "chain: cd + pytest"              "cd app && pytest"                      "SAFE"
check_gate "chain mixed: safe && destructive" "git add . && git push"                "DESTRUCTIVE"
check_gate "var prefix safe"                 "FOO=bar git status"                    "SAFE"
check_gate "git -C wrapper"                  "git -C app log -5"                     "SAFE"
check_gate "terraform -chdir plan"           "terraform -chdir=x/y plan"             "SAFE"
check_gate "terraform -chdir apply"          "terraform -chdir=x/y apply"            "DESTRUCTIVE"
check_gate "aws describe (safe)"             "aws ec2 describe-vpcs"                 "SAFE"
check_gate "aws put-item (destructive)"      "aws dynamodb put-item --table-name x"  "DESTRUCTIVE"
check_gate "sudo anything"                   "sudo ls"                               "HARD_DENY"
check_gate "bash -c opaque"                  "bash -c 'echo hi'"                     "HARD_DENY"
check_gate "python3 -c opaque"               "python3 -c 'import os'"                "HARD_DENY"
check_gate "redirect to /tmp (safe)"         "pytest > /tmp/out.log 2>&1"            "SAFE"
check_gate "redirect to /etc (unknown)"      "echo x > /etc/something"               "UNKNOWN"
check_gate "command substitution"            'echo $(date)'                          "UNKNOWN"
check_gate "heredoc"                         "cat <<EOF"                             "UNKNOWN"
check_gate "find -delete"                    "find . -name '*.pyc' -delete"          "DESTRUCTIVE"
check_gate "find plain"                      "find . -name '*.py'"                   "SAFE"
check_gate "sed -i inplace"                  "sed -i 's/a/b/' file.txt"              "DESTRUCTIVE"
check_gate "chmod 777"                       "chmod 777 file"                        "DESTRUCTIVE"
check_gate "chmod 755"                       "chmod 755 file"                        "SAFE"
check_gate "git commit --amend"              "git commit --amend"                    "DESTRUCTIVE"
check_gate "git commit -m"                   "git commit -m 'fix'"                   "SAFE"
check_gate "git push --force"                "git push --force origin main"          "DESTRUCTIVE"
check_gate "git reset --hard"                "git reset --hard HEAD~1"               "DESTRUCTIVE"

# Path-target safety (classifiers for cp/mv/tar/tee)
check_gate "tee to /etc"                     "echo x | tee /etc/passwd"              "DESTRUCTIVE"
check_gate "tee to /tmp ok"                  "echo x | tee /tmp/log"                 "SAFE"
check_gate "cp to /etc"                      "cp /tmp/evil /etc/sudoers"             "DESTRUCTIVE"
check_gate "cp /tmp to /tmp"                 "cp /tmp/a /tmp/b"                      "SAFE"
check_gate "xargs rm"                        "ls | xargs rm -rf"                     "DESTRUCTIVE"
check_gate "xargs echo safe"                 "ls | xargs echo"                       "SAFE"
check_gate "tar extract to /etc"             "tar xf /tmp/a.tar -C /etc"             "DESTRUCTIVE"
check_gate "tar extract to /tmp"             "tar xf /tmp/a.tar -C /tmp/ext"         "SAFE"
check_gate "ln -sf to /etc/foo"              "ln -sf /tmp/x /etc/foo"                "DESTRUCTIVE"
check_gate "awk system() call"               "awk 'BEGIN{system(\"rm -rf /\")}'"     "DESTRUCTIVE"
check_gate "gh pr create"                    "gh pr create --title 'x'"              "DESTRUCTIVE"
check_gate "npm install"                     "npm install"                           "DESTRUCTIVE"
check_gate "pip install"                     "pip install requests"                  "DESTRUCTIVE"
check_gate "rm -rf"                          "rm -rf /tmp/foo"                       "DESTRUCTIVE"

# -----------------------------------------------------------------------------
section "cost-guard.sh"

check_cost_guard() {
  local name="$1" cmd="$2" expected="$3"
  local payload
  payload=$(python3 -c 'import json,sys; print(json.dumps({"tool_name":"Bash","tool_input":{"command":sys.argv[1]}}))' "$cmd")
  run_hook "$HOOK_DIR/cost-guard.sh" "$payload"
  local actual="silent"
  if [[ $EXIT_CODE -ne 0 ]]; then
    fail "$name" "hook exit=$EXIT_CODE cmd=$cmd output=$OUTPUT"
    return
  fi
  if [[ -n "$OUTPUT" ]] && grep -q 'additionalContext' <<< "$OUTPUT" && grep -q 'cost-guard' <<< "$OUTPUT"; then
    actual="warn"
  fi
  if [[ "$actual" == "$expected" ]]; then
    pass "$name [$expected]"
  else
    fail "$name" "cmd=$cmd expected=$expected actual=$actual output=$OUTPUT"
  fi
}

check_cost_guard "terraform apply warns"     "terraform -chdir=x/y apply"            "warn"
check_cost_guard "terraform destroy warns"   "terraform destroy"                     "warn"
check_cost_guard "aws lambda invoke warns"   "aws lambda invoke --function-name f r" "warn"
check_cost_guard "aws bedrock invoke warns"  "aws bedrock-runtime invoke-model --model-id foo" "warn"
check_cost_guard "docker push warns"         "docker push my/image"                  "warn"
check_cost_guard "git status silent"         "git status"                            "silent"
check_cost_guard "aws describe silent"       "aws ec2 describe-vpcs"                 "silent"
check_cost_guard "terraform plan silent"     "terraform plan"                        "silent"

# -----------------------------------------------------------------------------
section "git-drift-detector.sh"

run_hook "$HOOK_DIR/git-drift-detector.sh" \
  '{"cwd":"'"$REPO_ROOT"'","source":"startup"}'
if [[ $EXIT_CODE -eq 0 ]]; then
  if has_json_key '.hookSpecificOutput.additionalContext'; then
    pass "git-drift-detector runs cleanly + emits valid JSON"
  else
    fail "git-drift-detector output schema" "no additionalContext: $OUTPUT"
  fi
else
  fail "git-drift-detector runs cleanly" "exit=$EXIT_CODE output=$OUTPUT"
fi

run_hook "$HOOK_DIR/git-drift-detector.sh" '{}'
if [[ $EXIT_CODE -eq 0 ]]; then
  pass "git-drift-detector handles empty payload"
else
  fail "git-drift-detector handles empty payload" "exit=$EXIT_CODE"
fi

# -----------------------------------------------------------------------------
section "hook-drift check — .claude/hooks ↔ .claude/settings.json"

SETTINGS_JSON="$REPO_ROOT/.claude/settings.json"

MISSING_REFS=()
for hook in "$HOOK_DIR"/*; do
  [[ -f "$hook" ]] || continue
  hook_base="$(basename "$hook")"
  if ! grep -q "$hook_base" "$SETTINGS_JSON"; then
    MISSING_REFS+=("$hook_base")
  fi
done

if [[ ${#MISSING_REFS[@]} -eq 0 ]]; then
  pass "all hook scripts are referenced in settings.json"
else
  fail "hook scripts missing from settings.json" \
       "orphan hook(s): ${MISSING_REFS[*]}"
fi

ORPHAN_REFS=()
while IFS= read -r line; do
  while read -r ref; do
    ref="${ref#\"}"
    ref="${ref%\"}"
    ref="${ref#\$CLAUDE_PROJECT_DIR/}"
    [[ "$ref" == .claude/hooks/* ]] || continue
    if [[ ! -f "$REPO_ROOT/$ref" ]]; then
      ORPHAN_REFS+=("$ref")
    fi
  done < <(grep -oE '"[^"]*\.claude/hooks/[^"]*"' <<< "$line")
done < "$SETTINGS_JSON"

if [[ ${#ORPHAN_REFS[@]} -eq 0 ]]; then
  pass "all hook references in settings.json point to existing files"
else
  fail "settings.json references missing hook files" \
       "orphan reference(s): ${ORPHAN_REFS[*]}"
fi

# -----------------------------------------------------------------------------
echo
if [[ $FAIL -eq 0 ]]; then
  echo "${GREEN}All $PASS tests passed.${RESET}"
  exit 0
else
  echo "${RED}$FAIL test(s) failed, $PASS passed.${RESET}"
  exit 1
fi
