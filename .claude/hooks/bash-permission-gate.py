#!/usr/bin/env python3
"""
PreToolUse Bash permission gate.

Purpose
-------
The leading-token prefix-match in `.claude/settings.json` permissions.allow whiffs
on every command chain the operator or the orchestration rules actually use:

    cd app && pytest                         # leading token is `cd`
    FOO=bar aws s3 ls s3://my-bucket         # leading token is `FOO=bar`
    git status && git log -3                 # only first `git` is matched
    terraform -chdir=... plan                # leading token matches `terraform`
                                               BUT subcommand distinction lost

This hook makes autonomous operation work *without* nuking the gate on truly
destructive ops.

Behavior
--------
For every Bash tool invocation, this hook:

  1. Splits the command on top-level  && ||  ;  |  operators (respecting quotes).
  2. Strips common transparent wrappers (env prefix, var assignments, cd X,
     redirects to /dev/null or /tmp/) so the *real* command is visible.
  3. Classifies each atom against a SAFE / DESTRUCTIVE / UNKNOWN taxonomy with
     special-case knowledge of git, gh, aws, terraform, docker, chmod, find,
     sed, python, npm, pip, curl, ssh.
  4. Emits a permissionDecision:
       - "allow"  if every atom is SAFE
       - "deny"   if any atom is in the HARD-DENY set (opaque code / sudo / rm -rf /)
       - "ask"    if any atom is DESTRUCTIVE (prompt the operator)
       - nothing  if any atom is UNKNOWN (→ normal permission flow fires)

Design rules
------------
- DENY > ALLOW.  A single destructive atom in a chain poisons the whole
  command. `git add . && terraform apply` is denied, not partially approved.
- Unknown = fall through. New or niche commands don't silently auto-approve;
  they hit the normal allow-list + prompt flow.
- Fail-closed on parse errors. Unbalanced quotes, command substitution `$(...)`,
  backticks, heredocs, and opaque wrappers (`bash -c`, `sudo`, `eval`) get
  treated as UNKNOWN or DESTRUCTIVE — never SAFE.
- settings.deny still wins. Per Claude Code precedence rules, if a command
  is in `.claude/settings.json` permissions.deny, the hook's "allow" cannot
  override it. That's defense-in-depth; leave the deny list in place.

Project-specific load-bearing paths
-----------------------------------
The list of "load-bearing relative paths" (paths that must not be clobbered via
Bash redirects or arg-target commands) is read from `.claude/project.json` at
invocation time. Defaults cover `state/`, `.claude/`, `.git/`, `CLAUDE.md`
which are universal to this orchestration template. Projects add their own
app/infra paths via /init.

Debug
-----
Set BASH_GATE_DEBUG=1 to trace classification to stderr. Useful for tuning
when a command was wrongly denied or wrongly allowed.
"""

import json
import os
import re
import shlex
import sys


# ---------------------------------------------------------------------------
# Project config loader
# ---------------------------------------------------------------------------

def _load_project_paths():
    """Load load-bearing paths from .claude/project.json; fall back to defaults.

    This lets projects extend the set of paths that must never be clobbered
    via Bash without editing this hook. The init skill writes project.json.
    """
    default_paths = [
        "state/",
        ".claude/",
        ".git/",
        "CLAUDE.md",
    ]
    # Look for project.json relative to the hook's directory (the repo root is
    # two levels up from .claude/hooks/).
    try:
        hook_dir = os.path.dirname(os.path.abspath(__file__))
        repo_root = os.path.dirname(os.path.dirname(hook_dir))
        config_path = os.path.join(repo_root, ".claude", "project.json")
        if os.path.isfile(config_path):
            with open(config_path) as f:
                cfg = json.load(f)
            extra = cfg.get("load_bearing_paths", [])
            if isinstance(extra, list):
                default_paths = default_paths + [p for p in extra if isinstance(p, str)]
    except Exception:
        pass
    return tuple(default_paths)


_LOAD_BEARING_RELATIVE_PATHS = _load_project_paths()


# ---------------------------------------------------------------------------
# Classification tables
# ---------------------------------------------------------------------------

# Commands whose every invocation is read-only or local-identity, with no way
# to clobber files via argv path. Anything that takes a destination path or can
# execute another command MUST NOT live here — use a dedicated classifier.
SAFE_ALWAYS = {
    "ls", "cat", "head", "tail", "wc", "file", "stat", "tree", "du", "df",
    "ps", "top", "date", "whoami", "id", "uname", "hostname", "pwd",
    "which", "type", "command", "realpath", "readlink", "basename", "dirname",
    "printenv", "sleep", "echo", "printf", "cd", "pushd", "popd",
    "grep", "egrep", "fgrep", "rg", "ag",
    "sort", "uniq", "tr", "cut", "paste", "column", "jq", "yq",
    "sha256sum", "sha1sum", "md5sum", "base64",
    "diff", "cmp",
    "mkdir", "touch",
    "env", "test", "true", "false", ":",
    "xxd", "hexdump", "od",
    "pytest",
}

# Commands that are always destructive / never auto-approve.
DESTRUCTIVE_ALWAYS = {
    "rm", "rmdir", "shred", "dd", "mkfs", "fdisk", "parted", "fsck",
    "kill", "killall", "pkill",
    "systemctl", "service",
    "passwd", "useradd", "userdel", "groupadd", "groupdel",
    "shutdown", "reboot", "halt", "poweroff",
    "mount", "umount",
    "iptables", "ip6tables",
    "chown", "chgrp",
}


# ---------------------------------------------------------------------------
# Per-command classifiers
# ---------------------------------------------------------------------------

def classify_git(tokens):
    """git <subcommand> — classify by subcommand, handling -C <path> wrapper."""
    if len(tokens) < 2:
        return "SAFE"
    i = 1
    # Skip -C <path>, --git-dir=<path>, --work-tree=<path>
    while i < len(tokens):
        t = tokens[i]
        if t == "-C" and i + 1 < len(tokens):
            i += 2
        elif t.startswith("--git-dir=") or t.startswith("--work-tree="):
            i += 1
        elif t in ("--git-dir", "--work-tree") and i + 1 < len(tokens):
            i += 2
        else:
            break
    if i >= len(tokens):
        return "SAFE"

    sub = tokens[i]
    rest = tokens[i + 1:]

    # --abort carve-out: git <destructive-op> --abort cancels an in-progress
    # merge/rebase/cherry-pick/am and is a safe undo.
    if sub in ("merge", "rebase", "cherry-pick", "am", "revert") and "--abort" in rest:
        return "SAFE"

    destructive_subs = {
        "push", "reset", "rebase", "clean", "restore",
        "filter-branch", "filter-repo",
    }
    if sub in destructive_subs:
        return "DESTRUCTIVE"

    safe_subs = {
        "status", "log", "diff", "show", "blame", "grep", "ls-files",
        "ls-remote", "ls-tree", "cat-file", "rev-parse", "rev-list",
        "describe", "shortlog", "reflog",
        "fetch", "pull",
        "switch", "add", "commit", "cherry-pick",
        "bisect", "whatchanged", "range-diff",
        "var", "help",
    }

    if sub == "commit":
        if "--amend" in rest:
            return "DESTRUCTIVE"
        return "SAFE"

    if sub == "checkout":
        if "--" in rest or "-f" in rest or "--force" in rest:
            return "DESTRUCTIVE"
        return "SAFE"

    if sub == "branch":
        for r in rest:
            if r in ("-d", "-D", "--delete") or r.startswith("-D") or r.startswith("-d"):
                if len(rest) > 1:
                    return "DESTRUCTIVE"
        return "SAFE"

    if sub == "tag":
        if any(r in ("-d", "--delete") for r in rest):
            return "DESTRUCTIVE"
        return "SAFE"

    if sub == "stash":
        if rest and rest[0] in ("drop", "clear"):
            return "DESTRUCTIVE"
        return "SAFE"

    if sub == "remote":
        if any(r in ("rm", "remove", "set-url") for r in rest):
            return "DESTRUCTIVE"
        return "SAFE"

    if sub == "config":
        if any(r in ("--unset", "--unset-all", "--remove-section") for r in rest):
            return "DESTRUCTIVE"
        return "SAFE"

    if sub == "merge":
        return "DESTRUCTIVE"

    if sub in safe_subs:
        return "SAFE"

    return "UNKNOWN"


def classify_gh(tokens):
    """gh (GitHub CLI) — classify by subcommand pair."""
    if len(tokens) < 2:
        return "UNKNOWN"
    sub = tokens[1]
    subsub = tokens[2] if len(tokens) >= 3 else ""

    safe_pairs = {
        ("pr", "view"), ("pr", "list"), ("pr", "diff"), ("pr", "checks"),
        ("pr", "status"),
        ("issue", "view"), ("issue", "list"), ("issue", "status"),
        ("run", "view"), ("run", "list"), ("run", "watch"), ("run", "download"),
        ("workflow", "view"), ("workflow", "list"),
        ("repo", "view"), ("repo", "list"), ("repo", "clone"),
        ("auth", "status"),
        ("release", "view"), ("release", "list"), ("release", "download"),
        ("gist", "view"), ("gist", "list"),
        ("label", "list"),
        ("api",),
        ("search", "repos"), ("search", "issues"), ("search", "prs"),
        ("cache", "list"),
    }
    if (sub,) in safe_pairs or (sub, subsub) in safe_pairs:
        return "SAFE"

    destructive_pairs = {
        ("pr", "create"), ("pr", "close"), ("pr", "merge"), ("pr", "edit"),
        ("pr", "comment"), ("pr", "review"), ("pr", "reopen"),
        ("pr", "ready"), ("pr", "lock"), ("pr", "unlock"),
        ("issue", "create"), ("issue", "close"), ("issue", "edit"),
        ("issue", "comment"), ("issue", "reopen"), ("issue", "delete"),
        ("issue", "lock"), ("issue", "unlock"),
        ("repo", "create"), ("repo", "delete"), ("repo", "edit"),
        ("repo", "fork"), ("repo", "archive"), ("repo", "unarchive"),
        ("workflow", "run"), ("workflow", "enable"), ("workflow", "disable"),
        ("run", "cancel"), ("run", "rerun"), ("run", "delete"),
        ("release", "create"), ("release", "delete"), ("release", "edit"),
        ("release", "upload"),
        ("auth", "login"), ("auth", "logout"), ("auth", "refresh"),
        ("auth", "setup-git"),
        ("gist", "create"), ("gist", "delete"), ("gist", "edit"),
        ("label", "create"), ("label", "delete"), ("label", "edit"),
        ("cache", "delete"),
    }
    if (sub, subsub) in destructive_pairs:
        return "DESTRUCTIVE"

    return "UNKNOWN"


def classify_aws(tokens):
    """aws <service> <verb> — classify by verb shape."""
    if len(tokens) < 3:
        if len(tokens) == 2 and tokens[1] in ("help", "--version", "configure"):
            return "SAFE"
        return "UNKNOWN"

    service = tokens[1]
    verb = tokens[2]

    if verb == "get-session-token":
        return "DESTRUCTIVE"
    if service == "ecr" and verb == "get-login-password":
        return "SAFE"

    explicit_safe = {
        ("sts", "get-caller-identity"),
        ("sts", "decode-authorization-message"),
        ("logs", "tail"),
        ("logs", "filter-log-events"),
        ("logs", "get-log-events"),
        ("logs", "get-query-results"),
        ("s3", "ls"),
        ("dynamodb", "scan"),
        ("dynamodb", "query"),
        ("dynamodb", "get-item"),
        ("dynamodb", "batch-get-item"),
        ("ce", "get-cost-and-usage"),
        ("ce", "get-cost-forecast"),
        ("ce", "get-dimension-values"),
        ("budgets", "describe-budgets"),
        ("pricing", "get-products"),
        ("cloudwatch", "get-metric-data"),
        ("cloudwatch", "get-metric-statistics"),
    }
    if (service, verb) in explicit_safe:
        return "SAFE"

    safe_prefixes = (
        "describe-", "get-", "list-", "head-", "show-",
    )
    safe_exact = {
        "select", "query", "scan", "search",
        "help", "wait",
    }
    if verb.startswith(safe_prefixes) or verb in safe_exact:
        return "SAFE"

    destructive_prefixes = (
        "create-", "delete-", "update-", "put-", "modify-", "terminate-",
        "stop-", "start-", "run-", "invoke-", "publish-", "send-",
        "associate-", "disassociate-", "attach-", "detach-",
        "enable-", "disable-", "tag-", "untag-", "register-", "deregister-",
        "import-", "export-", "restore-", "copy-", "abort-", "cancel-",
        "reboot-", "authorize-", "revoke-", "add-", "remove-",
        "reset-", "rotate-", "replace-", "set-", "upload-",
        "assume-", "decode-",
        "batch-delete-", "batch-write-", "batch-put-", "batch-stop-",
    )
    destructive_exact = {
        "cp", "mv", "rm", "sync", "presign",
        "invoke", "publish", "send", "reset", "rotate", "replace",
        "copy", "move", "abort", "cancel", "reboot", "restore",
        "upload", "download",
    }

    if verb.startswith(destructive_prefixes) or verb in destructive_exact:
        return "DESTRUCTIVE"
    if service == "s3" and verb in destructive_exact:
        return "DESTRUCTIVE"

    return "UNKNOWN"


def classify_terraform(tokens):
    """terraform <subcommand> — plan/show/validate safe, apply/destroy ask."""
    if len(tokens) < 2:
        return "UNKNOWN"
    i = 1
    while i < len(tokens) and tokens[i].startswith("-chdir="):
        i += 1
    if i >= len(tokens):
        return "UNKNOWN"

    sub = tokens[i]
    rest = tokens[i + 1:]

    if sub in ("plan", "show", "validate", "version", "output", "providers",
               "graph", "console"):
        return "SAFE"
    if sub == "fmt":
        return "SAFE" if "-check" in rest else "DESTRUCTIVE"
    if sub == "state":
        if rest and rest[0] in ("list", "show"):
            return "SAFE"
        return "DESTRUCTIVE"
    if sub == "workspace":
        if rest and rest[0] in ("list", "show"):
            return "SAFE"
        return "DESTRUCTIVE"
    if sub in ("apply", "destroy", "import", "taint", "untaint",
               "force-unlock", "refresh", "login", "logout"):
        return "DESTRUCTIVE"
    if sub == "init":
        return "UNKNOWN"
    return "UNKNOWN"


def classify_docker(tokens):
    if len(tokens) < 2:
        return "UNKNOWN"
    sub = tokens[1]

    if sub in ("ps", "images", "logs", "inspect", "version", "info",
               "history", "port", "diff", "top", "stats", "events", "context"):
        return "SAFE"
    if sub == "compose":
        if len(tokens) >= 3 and tokens[2] in ("ps", "logs", "config", "top", "images", "port"):
            return "SAFE"
        return "DESTRUCTIVE"
    if sub in ("volume", "network", "plugin", "secret", "config", "node", "service"):
        if len(tokens) >= 3 and tokens[2] in ("ls", "inspect"):
            return "SAFE"
        return "DESTRUCTIVE"
    if sub == "system":
        if len(tokens) >= 3 and tokens[2] in ("df", "info", "events"):
            return "SAFE"
        return "DESTRUCTIVE"
    return "DESTRUCTIVE"


def classify_chmod(tokens):
    """chmod — safe if the mode is restrictive; dangerous if it's 777/666."""
    mode = None
    for t in tokens[1:]:
        if t.startswith("-"):
            continue
        mode = t
        break
    if mode is None:
        return "UNKNOWN"

    if re.match(r"^[0-7]*[2367][2367]$", mode):
        return "DESTRUCTIVE"
    if re.search(r"(^|,)(o|a|ugo)[+=][^,]*w", mode):
        return "DESTRUCTIVE"
    return "SAFE"


def classify_find(tokens):
    """find — destructive if it uses -delete, -exec, -execdir, -ok."""
    rest = tokens[1:]
    if "-delete" in rest:
        return "DESTRUCTIVE"
    if any(r in ("-exec", "-execdir", "-ok", "-okdir") for r in rest):
        return "DESTRUCTIVE"
    return "SAFE"


def classify_sed(tokens):
    rest = tokens[1:]
    for r in rest:
        if r == "-i" or r == "--in-place":
            return "DESTRUCTIVE"
        if r.startswith("-i"):
            return "DESTRUCTIVE"
    return "SAFE"


def classify_python(tokens):
    """python / python3 — allow `-m pytest`, deny `-c`, unknown for script files."""
    rest = tokens[1:]
    if not rest:
        return "SAFE"
    if rest[0] in ("-c", "--command"):
        return "DESTRUCTIVE"
    if rest[0] == "-m" and len(rest) >= 2:
        mod = rest[1]
        if mod == "pytest":
            return "SAFE"
        if mod in ("pip", "venv", "http.server", "json.tool"):
            return "UNKNOWN"
        return "UNKNOWN"
    return "UNKNOWN"


def classify_node(tokens):
    rest = tokens[1:]
    if rest and rest[0] in ("-e", "--eval", "-p", "--print"):
        return "DESTRUCTIVE"
    return "UNKNOWN"


def classify_npm(tokens):
    if len(tokens) < 2:
        return "UNKNOWN"
    sub = tokens[1]
    safe_subs = {"ls", "list", "view", "info", "show", "config", "version",
                 "help", "root", "prefix", "bin", "whoami", "search",
                 "outdated", "doctor", "ping", "audit", "dedupe"}
    if sub in safe_subs:
        return "SAFE"
    return "DESTRUCTIVE"


def classify_pip(tokens):
    if len(tokens) < 2:
        return "UNKNOWN"
    sub = tokens[1]
    if sub in ("list", "show", "freeze", "check", "help", "config", "debug",
               "search", "index", "inspect"):
        return "SAFE"
    return "DESTRUCTIVE"


def classify_curl_wget(tokens):
    rest = tokens[1:]
    for i, t in enumerate(rest):
        if t in ("-X", "--request") and i + 1 < len(rest):
            method = rest[i + 1].upper().strip("'\"")
            if method in ("POST", "PUT", "DELETE", "PATCH"):
                return "DESTRUCTIVE"
        if t.startswith("--request="):
            method = t.split("=", 1)[1].upper().strip("'\"")
            if method in ("POST", "PUT", "DELETE", "PATCH"):
                return "DESTRUCTIVE"
    if any(t in ("-d", "--data", "--data-raw", "--data-binary",
                 "--data-urlencode", "-F", "--form", "-T", "--upload-file")
           for t in rest):
        return "DESTRUCTIVE"
    return "UNKNOWN"


def _is_load_bearing_path(target):
    """True if target is a path to a load-bearing file/dir (per project config)."""
    if not target:
        return False
    try:
        t = os.path.normpath(target)
    except Exception:
        t = target
    while t.startswith("./"):
        t = t[2:]
    if t == "." or t == "":
        return False
    for prefix in _LOAD_BEARING_RELATIVE_PATHS:
        if t == prefix.rstrip("/") or t.startswith(prefix):
            return True
    return False


def classify_tee(tokens):
    """tee writes stdin to files named as arguments."""
    targets = []
    for t in tokens[1:]:
        if t.startswith("-"):
            continue
        targets.append(t)
    if not targets:
        return "SAFE"
    for tgt in targets:
        if not _is_safe_redirect_target(tgt):
            return "DESTRUCTIVE"
        if _is_load_bearing_path(tgt):
            return "DESTRUCTIVE"
    return "SAFE"


_XARGS_RECURSION_DEPTH = 0
_XARGS_RECURSION_CAP = 4


def classify_xargs(tokens):
    """xargs runs another command for each input item."""
    global _XARGS_RECURSION_DEPTH
    if _XARGS_RECURSION_DEPTH >= _XARGS_RECURSION_CAP:
        return "UNKNOWN"

    i = 1
    single_flags = {"-0", "-r", "-t", "-p", "-s", "-n", "-P", "-L", "-d",
                    "-I", "-J", "-a", "-e", "-E",
                    "--null", "--no-run-if-empty", "--verbose", "--interactive",
                    "--max-chars", "--max-args", "--max-procs", "--max-lines",
                    "--delimiter", "--replace", "--arg-file", "--eof"}
    while i < len(tokens):
        t = tokens[i]
        if not t.startswith("-"):
            break
        if t in single_flags:
            i += 1
            if t in ("-I", "-J", "-a", "-d", "-e", "-E", "-L", "-n", "-P",
                     "-s", "--delimiter", "--replace", "--arg-file",
                     "--max-chars", "--max-args", "--max-procs",
                     "--max-lines", "--eof"):
                if i < len(tokens):
                    i += 1
            continue
        if "=" in t:
            i += 1
            continue
        i += 1
    remainder = tokens[i:]
    if not remainder:
        return "SAFE"
    _XARGS_RECURSION_DEPTH += 1
    try:
        return classify_atom(remainder)
    finally:
        _XARGS_RECURSION_DEPTH -= 1


def classify_awk(tokens):
    """awk is a safe text processor UNLESS the program uses system() or pipes to a shell."""
    joined = " ".join(tokens[1:])
    if "system(" in joined or "system (" in joined:
        return "DESTRUCTIVE"
    if re.search(r'["\']?\s*\|\s*["\'](sh|bash|zsh|ksh|/bin/[a-z]+)', joined):
        return "DESTRUCTIVE"
    for m in re.finditer(r'["\']?\s*>\s*["\']([^"\']+)["\']', joined):
        tgt = m.group(1)
        if _is_load_bearing_path(tgt) or not _is_safe_redirect_target(tgt):
            return "DESTRUCTIVE"
    return "SAFE"


def classify_cp_mv(tokens):
    """cp/mv are destructive when dest is load-bearing or outside /tmp."""
    cmd = tokens[0]
    value_flags = {"-t", "--target-directory", "-T", "--no-target-directory",
                   "--suffix", "--backup"}
    explicit_target = None
    for i, t in enumerate(tokens[1:], start=1):
        if t in ("-t", "--target-directory") and i + 1 < len(tokens):
            explicit_target = tokens[i + 1]
            break
        if t.startswith("--target-directory="):
            explicit_target = t.split("=", 1)[1]
            break
    positional = []
    skip_next = False
    for t in tokens[1:]:
        if skip_next:
            skip_next = False
            continue
        if t in value_flags:
            skip_next = True
            continue
        if t.startswith("-"):
            continue
        positional.append(t)
    if not positional:
        return "UNKNOWN"
    if explicit_target:
        dest = explicit_target
        sources = positional
    else:
        if len(positional) < 2:
            return "UNKNOWN"
        dest = positional[-1]
        sources = positional[:-1]
    if _is_load_bearing_path(dest):
        return "DESTRUCTIVE"
    if not _is_safe_redirect_target(dest):
        if dest.startswith("/"):
            return "DESTRUCTIVE"
        return "UNKNOWN"
    if cmd == "mv":
        for src in sources:
            if _is_load_bearing_path(src):
                return "DESTRUCTIVE"
    return "SAFE"


def classify_tar(tokens):
    """tar is safe for read/list modes; destructive for extract to load-bearing dirs."""
    rest = tokens[1:]
    old_flag = rest[0] if rest and not rest[0].startswith("-") else ""
    is_extract = (
        ("x" in old_flag) or
        any(
            t == "--extract" or t == "--get" or
            (t.startswith("-") and not t.startswith("--") and "x" in t)
            for t in rest
        )
    )
    is_create = (
        ("c" in old_flag and "x" not in old_flag and "t" not in old_flag) or
        any(
            t == "--create" or
            (t.startswith("-") and not t.startswith("--") and "c" in t and "x" not in t and "t" not in t)
            for t in rest
        )
    )
    extract_dir = None
    for i, t in enumerate(rest):
        if t == "-C" and i + 1 < len(rest):
            extract_dir = rest[i + 1]
            break
        if t.startswith("--directory="):
            extract_dir = t.split("=", 1)[1]
            break
    output_file = None
    if old_flag and "f" in old_flag and len(rest) >= 2:
        output_file = rest[1]
    if output_file is None:
        for i, t in enumerate(rest):
            if t == "-f" and i + 1 < len(rest):
                output_file = rest[i + 1]
                break
            if t.startswith("--file="):
                output_file = t.split("=", 1)[1]
                break
            if t.startswith("-") and not t.startswith("--") and "f" in t:
                later = rest[i + 1:]
                for l in later:
                    if not l.startswith("-"):
                        output_file = l
                        break
                break
    if is_extract:
        if extract_dir is None:
            return "UNKNOWN"
        if not _is_safe_redirect_target(extract_dir) or _is_load_bearing_path(extract_dir):
            return "DESTRUCTIVE"
        return "SAFE"
    if is_create:
        if output_file is None:
            return "UNKNOWN"
        if not _is_safe_redirect_target(output_file) or _is_load_bearing_path(output_file):
            return "DESTRUCTIVE"
        return "SAFE"
    return "SAFE"


def classify_archive_write(tokens):
    """zip/unzip/gzip/gunzip — conservative UNKNOWN unless obviously safe."""
    rest = tokens[1:]
    for t in rest:
        if t.startswith("-"):
            continue
        if _is_load_bearing_path(t):
            return "DESTRUCTIVE"
        if t.startswith("/") and not (t.startswith("/tmp/") or t.startswith("/var/tmp/") or t == "/dev/null"):
            return "UNKNOWN"
    return "UNKNOWN"


def classify_ln(tokens):
    """ln -sf can silently overwrite targets."""
    rest = tokens[1:]
    for t in rest:
        if t in ("-f", "--force"):
            return "DESTRUCTIVE"
        if t.startswith("-") and not t.startswith("--") and "f" in t:
            return "DESTRUCTIVE"
    return "SAFE"


# ---------------------------------------------------------------------------
# Atom classifier (dispatch)
# ---------------------------------------------------------------------------

def classify_atom(tokens):
    """Classify a single command atom (after split + unwrap)."""
    if not tokens:
        return "SAFE"

    cmd = tokens[0]

    if cmd in ("sudo", "su", "doas", "pkexec", "runuser", "gosu", "machinectl", "chroot"):
        return "DESTRUCTIVE"
    if cmd in ("eval", "exec"):
        return "DESTRUCTIVE"
    if cmd in ("bash", "sh", "zsh", "ksh", "dash", "ash"):
        if len(tokens) >= 2 and tokens[1] in ("-c", "--command"):
            return "DESTRUCTIVE"
        return "UNKNOWN"
    if cmd in ("source", "."):
        return "UNKNOWN"

    if cmd in DESTRUCTIVE_ALWAYS:
        return "DESTRUCTIVE"

    if cmd in SAFE_ALWAYS:
        return "SAFE"

    def classify_docker_compose(tokens):
        if len(tokens) < 2:
            return "UNKNOWN"
        sub = tokens[1]
        if sub in ("ps", "logs", "config", "top", "images", "port", "version"):
            return "SAFE"
        return "DESTRUCTIVE"

    def classify_rsync(tokens):
        rest = tokens[1:]
        if any(t in ("-n", "--dry-run", "--list-only") for t in rest):
            return "SAFE"
        if any(t.startswith("--delete") for t in rest):
            return "DESTRUCTIVE"
        return "UNKNOWN"

    dispatch = {
        "git": classify_git,
        "gh": classify_gh,
        "aws": classify_aws,
        "terraform": classify_terraform,
        "docker": classify_docker,
        "docker-compose": classify_docker_compose,
        "chmod": classify_chmod,
        "find": classify_find,
        "fd": classify_find,
        "sed": classify_sed,
        "python": classify_python,
        "python3": classify_python,
        "node": classify_node,
        "npm": classify_npm,
        "npx": lambda t: "DESTRUCTIVE",
        "pip": classify_pip,
        "pip3": classify_pip,
        "curl": classify_curl_wget,
        "wget": classify_curl_wget,
        "ssh": lambda t: "UNKNOWN",
        "scp": lambda t: "UNKNOWN",
        "rsync": classify_rsync,
        "make": lambda t: "UNKNOWN",
        "cmake": lambda t: "UNKNOWN",
        "ninja": lambda t: "UNKNOWN",
        "cargo": lambda t: "UNKNOWN",
        "poetry": lambda t: "UNKNOWN",
        "uv": lambda t: "UNKNOWN",
        "tee": classify_tee,
        "xargs": classify_xargs,
        "awk": classify_awk,
        "gawk": classify_awk,
        "mawk": classify_awk,
        "cp": classify_cp_mv,
        "mv": classify_cp_mv,
        "tar": classify_tar,
        "zip": classify_archive_write,
        "unzip": classify_archive_write,
        "gzip": classify_archive_write,
        "gunzip": classify_archive_write,
        "ln": classify_ln,
    }
    fn = dispatch.get(cmd)
    if fn:
        return fn(tokens)

    return "UNKNOWN"


# ---------------------------------------------------------------------------
# Parsing
# ---------------------------------------------------------------------------

_VAR_PREFIX_RE = re.compile(r"^[A-Za-z_][A-Za-z_0-9]*=")


def strip_var_prefix(tokens):
    i = 0
    while i < len(tokens) and _VAR_PREFIX_RE.match(tokens[i]):
        i += 1
    return tokens[i:]


def unwrap_wrappers(tokens):
    if not tokens:
        return tokens

    tokens = strip_var_prefix(tokens)
    if not tokens:
        return tokens

    if tokens[0] == "env":
        i = 1
        while i < len(tokens):
            t = tokens[i]
            if t == "--":
                i += 1
                break
            if t in ("-i", "-0", "--null"):
                i += 1
                continue
            if t in ("-u", "--unset") and i + 1 < len(tokens):
                i += 2
                continue
            if t.startswith("--unset=") or t.startswith("-S"):
                i += 1
                continue
            if "=" in t and _VAR_PREFIX_RE.match(t):
                i += 1
                continue
            break
        if i >= len(tokens):
            return ["env"]
        return tokens[i:]

    return tokens


def _is_safe_redirect_target(target):
    """Allow /dev/null, /tmp/*, /var/tmp/*, fd refs (&N)."""
    if not target:
        return False
    if target.startswith("&"):
        return True
    if ".." in target.replace("\\", "/").split("/"):
        return False
    if target in ("/dev/null", "/dev/stderr", "/dev/stdout"):
        return True
    if target.startswith("/tmp/") or target == "/tmp":
        return True
    if target.startswith("/var/tmp/"):
        return True
    if target.startswith("/"):
        return False
    if _is_load_bearing_path(target):
        return False
    return False


_REDIRECT_RE = re.compile(r"^(\d*>{1,2}|&>|\d*<{1,3})(.*)$")
_FD_RE = re.compile(r"^\d*>&\d+$")


def strip_redirects(tokens):
    cleaned = []
    skip_next = False
    status = "safe"

    for i, t in enumerate(tokens):
        if skip_next:
            skip_next = False
            continue

        if _FD_RE.match(t):
            continue

        m = _REDIRECT_RE.match(t)
        if m:
            op = m.group(1)
            target_inline = m.group(2)
            if ">" not in op:
                if target_inline:
                    continue
                if i + 1 < len(tokens):
                    skip_next = True
                continue
            if target_inline:
                if not _is_safe_redirect_target(target_inline):
                    status = "unsafe"
                continue
            if i + 1 < len(tokens):
                target = tokens[i + 1]
                if not _is_safe_redirect_target(target):
                    status = "unsafe"
                skip_next = True
            continue

        cleaned.append(t)

    return cleaned, status


def _has_command_substitution(atom):
    i = 0
    n = len(atom)
    in_single = False
    in_double = False
    escape = False
    while i < n:
        c = atom[i]
        if escape:
            escape = False
            i += 1
            continue
        if c == "\\" and not in_single:
            escape = True
            i += 1
            continue
        if c == "'" and not in_double:
            in_single = not in_single
            i += 1
            continue
        if c == '"' and not in_single:
            in_double = not in_double
            i += 1
            continue
        if not in_single:
            if c == "$" and i + 1 < n and atom[i + 1] == "(":
                return True
            if c == "`":
                return True
            if not in_double and c in ("<", ">") and i + 1 < n and atom[i + 1] == "(":
                return True
        i += 1
    return False


def split_command_atoms(command):
    if re.search(r"<<-?\w", command):
        return None

    atoms_raw = []
    current = ""
    i = 0
    n = len(command)
    in_single = False
    in_double = False
    escape = False

    while i < n:
        c = command[i]
        if escape:
            current += c
            escape = False
            i += 1
            continue
        if c == "\\" and not in_single:
            current += c
            escape = True
            i += 1
            continue
        if c == "'" and not in_double:
            in_single = not in_single
            current += c
            i += 1
            continue
        if c == '"' and not in_single:
            in_double = not in_double
            current += c
            i += 1
            continue
        if not (in_single or in_double):
            if c == ";":
                atoms_raw.append(current)
                current = ""
                i += 1
                continue
            if c == "|" and i + 1 < n and command[i + 1] == "|":
                atoms_raw.append(current)
                current = ""
                i += 2
                continue
            if c == "|":
                atoms_raw.append(current)
                current = ""
                i += 1
                continue
            if c == "&":
                if i + 1 < n and command[i + 1] == ">":
                    current += c
                    i += 1
                    continue
                if current and current[-1] == ">":
                    current += c
                    i += 1
                    continue
                if i + 1 < n and command[i + 1] == "&":
                    atoms_raw.append(current)
                    current = ""
                    i += 2
                    continue
                atoms_raw.append(current)
                current = ""
                i += 1
                continue
        current += c
        i += 1

    if current.strip():
        atoms_raw.append(current)

    if in_single or in_double or escape:
        return None

    token_lists = []
    for atom in atoms_raw:
        atom = atom.strip()
        if not atom:
            continue
        if _has_command_substitution(atom):
            return None
        try:
            tokens = shlex.split(atom, posix=True)
        except ValueError:
            return None
        cleaned, redir_status = strip_redirects(tokens)
        if redir_status == "unsafe":
            return None
        cleaned = unwrap_wrappers(cleaned)
        token_lists.append(cleaned)

    return token_lists


# ---------------------------------------------------------------------------
# Top-level classifier
# ---------------------------------------------------------------------------

_HARD_DENY_LEAD_TOKENS = {
    "sudo", "su", "doas", "pkexec", "runuser", "gosu", "machinectl", "chroot",
    "eval", "exec",
}


def _is_hard_deny_atom(tokens):
    if not tokens:
        return False
    cmd = tokens[0]
    if cmd in _HARD_DENY_LEAD_TOKENS:
        return True
    if cmd in ("bash", "sh", "zsh", "ksh", "dash", "ash"):
        if len(tokens) >= 2 and tokens[1] in ("-c", "--command"):
            return True
    if cmd in ("python", "python3") and len(tokens) >= 2 and tokens[1] in ("-c", "--command"):
        return True
    if cmd == "node" and len(tokens) >= 2 and tokens[1] in ("-e", "--eval", "-p", "--print"):
        return True
    if cmd == "rm":
        rest = tokens[1:]
        has_rf = any(
            t in ("-rf", "-fr", "-Rf", "-fR") or
            (t.startswith("-") and ("r" in t.lower()) and ("f" in t.lower()))
            for t in rest
        )
        if has_rf and "/" in rest:
            return True
    return False


def classify_command(command):
    atoms = split_command_atoms(command)
    if atoms is None:
        return ("UNKNOWN", False)
    if not atoms:
        return ("SAFE", False)

    verdicts = []
    any_hard_deny = False
    for a in atoms:
        v = classify_atom(a)
        verdicts.append(v)
        if v == "DESTRUCTIVE" and _is_hard_deny_atom(a):
            any_hard_deny = True
        if os.environ.get("BASH_GATE_DEBUG") == "1":
            sys.stderr.write(f"[bash-gate] atom={a!r} verdict={v}"
                             f"{' HARD_DENY' if _is_hard_deny_atom(a) else ''}\n")

    if "DESTRUCTIVE" in verdicts:
        return ("DESTRUCTIVE", any_hard_deny)
    if all(v == "SAFE" for v in verdicts):
        return ("SAFE", False)
    return ("UNKNOWN", False)


def emit_decision(decision, reason):
    output = {
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": decision,
            "permissionDecisionReason": reason,
        }
    }
    print(json.dumps(output))


def main():
    try:
        data = json.load(sys.stdin)
    except (json.JSONDecodeError, ValueError):
        sys.exit(0)
    except Exception:
        sys.exit(0)

    if data.get("tool_name", "") != "Bash":
        sys.exit(0)

    command = data.get("tool_input", {}).get("command", "")
    if not isinstance(command, str) or not command.strip():
        sys.exit(0)

    verdict, hard_deny = classify_command(command)

    if verdict == "SAFE":
        emit_decision(
            "allow",
            "bash-permission-gate: read-only / local-effect command "
            "(auto-approved by classifier in .claude/hooks/bash-permission-gate.py)"
        )
    elif verdict == "DESTRUCTIVE":
        if hard_deny:
            emit_decision(
                "deny",
                "bash-permission-gate: HARD-DENY — opaque code execution, "
                "privilege escalation, or catastrophic command (bash -c, "
                "python -c, eval, sudo, rm -rf /). Not overridable via prompt. "
                "If this is genuinely needed, invoke it outside of Claude Code."
            )
        else:
            emit_decision(
                "ask",
                "bash-permission-gate: destructive command (mutation, remote "
                "write, or workflow-destructive op like git push / terraform "
                "apply / rm -rf <path>). Approve the prompt if intentional."
            )

    sys.exit(0)


if __name__ == "__main__":
    main()
