#!/usr/bin/env python3
"""
PreCompact hook — block compaction if Layer 2 is behind Layer 3.

Layer 2 (state/sessions/<latest>.md) is the durable record that new conversations
read after compaction. If git has commits the session file hasn't captured, those
commits lose their narrative context during compaction. Blocking compaction forces
the scribe to be fired first.

Also blocks if any tracked repo has uncommitted changes that could be lost to the
compaction summary.

Reads tracked_repos from .claude/project.json. Errors default to allow (a broken
hook shouldn't lock the user out of /compact).
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path


# Untracked-file patterns that never indicate meaningful dirty state
DIRTY_IGNORE_PATTERNS = (
    "__pycache__",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
    ".venv",
    ".DS_Store",
    "node_modules",
    ".terraform",
    ".terraform.lock.hcl",
)


def _load_repo_candidates(cwd: str) -> list[tuple[str, str]]:
    """Return list of (display_label, absolute_path) tuples from project.json."""
    candidates: list[tuple[str, str]] = []
    try:
        config_path = os.path.join(cwd, ".claude", "project.json")
        if os.path.isfile(config_path):
            with open(config_path) as f:
                cfg = json.load(f)
            for repo in cfg.get("tracked_repos", []):
                label = repo.get("label", "")
                path = repo.get("path", "")
                if not label or not path:
                    continue
                abs_path = path if os.path.isabs(path) else os.path.join(cwd, path)
                candidates.append((label, abs_path))
    except Exception:
        pass
    if not candidates:
        candidates.append(("monorepo", cwd))
    return candidates


def _is_noise(status_line: str) -> bool:
    return any(p in status_line for p in DIRTY_IGNORE_PATTERNS)


def _git_status_meaningful(repo: str) -> int:
    try:
        res = subprocess.run(
            ["git", "-C", repo, "status", "--porcelain"],
            capture_output=True,
            text=True,
            timeout=5,
        )
    except Exception:
        return 0
    if res.returncode != 0:
        return 0
    lines = [l for l in res.stdout.splitlines() if l and not _is_noise(l)]
    return len(lines)


def _git_recent_commits(repo: str, n: int = 20) -> list[tuple[str, str]]:
    try:
        res = subprocess.run(
            ["git", "-C", repo, "log", "--pretty=%H%x09%s", f"-{n}"],
            capture_output=True,
            text=True,
            timeout=5,
        )
    except Exception:
        return []
    if res.returncode != 0:
        return []
    out = []
    for line in res.stdout.splitlines():
        if "\t" in line:
            sha, subj = line.split("\t", 1)
            out.append((sha.strip(), subj.strip()))
    return out


def main() -> None:
    try:
        payload = json.load(sys.stdin)
    except Exception:
        sys.exit(0)

    cwd = payload.get("cwd", "")
    if not cwd:
        sys.exit(0)

    sessions_dir = Path(cwd) / "state" / "sessions"
    if not sessions_dir.is_dir():
        # No Layer 2 at all — fresh project, pre-scribe. Allow.
        sys.exit(0)

    session_files = sorted(
        [p for p in sessions_dir.glob("*.md") if p.name != "README.md"],
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )
    if not session_files:
        sys.exit(0)

    latest_session = session_files[0]
    # Scan up to 10 recent session files — a commit recorded in session 9 shouldn't
    # re-flag when we're mid-session 12.
    combined_parts: list[str] = []
    for sf in session_files[:10]:
        try:
            combined_parts.append(sf.read_text())
        except OSError:
            continue
    if not combined_parts:
        sys.exit(0)
    session_content = "\n".join(combined_parts)

    candidates = _load_repo_candidates(cwd)

    # Detect dirty working trees
    dirty_repos: list[tuple[str, int]] = []
    for label, repo in candidates:
        if not os.path.isdir(os.path.join(repo, ".git")):
            continue
        count = _git_status_meaningful(repo)
        if count > 0:
            dirty_repos.append((label, count))

    # Detect commits not recorded in any recent session file
    missing_commits: list[tuple[str, str, str]] = []
    for label, repo in candidates:
        if not os.path.isdir(os.path.join(repo, ".git")):
            continue
        commits = _git_recent_commits(repo, n=20)
        for full_sha, subject in commits:
            short = full_sha[:7]
            if short not in session_content and full_sha not in session_content:
                missing_commits.append((label, short, subject[:80]))

    if not dirty_repos and not missing_commits:
        sys.exit(0)

    parts = [
        "⛔ Compaction BLOCKED by PreCompact gate.",
        "",
        f"The session file `{latest_session.name}` is behind the git state of one or more repos.",
        "Compacting now would lose narrative context for the commits below, because the",
        "scribe has not recorded them in the session file yet.",
    ]

    if missing_commits:
        parts.append("")
        parts.append("**Commits in git that are NOT in the session file:**")
        for label, sha, subj in missing_commits[:10]:
            parts.append(f"- [{label}] `{sha}` — {subj}")
        if len(missing_commits) > 10:
            parts.append(f"- … and {len(missing_commits) - 10} more.")

    if dirty_repos:
        parts.append("")
        parts.append("**Working trees with uncommitted changes:**")
        for label, n in dirty_repos:
            parts.append(f"- [{label}] {n} meaningful file(s) modified or untracked")

    parts.append("")
    parts.append("**To unblock compaction:**")
    if missing_commits:
        parts.append(
            "1. Spawn the scribe (state-historian-masterbot or your configured "
            "`scribe_agent`) in Mode A (if commits are audit-clean) or Mode C "
            "(consistency sweep to back-fill multiple)."
        )
        parts.append(
            "   The scribe will record these commits in the session file and "
            "commit the update to the orchestration repo."
        )
    if dirty_repos:
        parts.append(
            "2. Commit (or explicitly discard) uncommitted changes in the repos "
            "above. If the dirty state is intentional mid-work, acknowledge that "
            "this work will be summarized away and proceed anyway by bypassing "
            "this hook (not recommended)."
        )
    parts.append("")
    parts.append(
        "Then run `/compact` again. This gate protects Layer 2 continuity — "
        "the whole point of the scribe architecture."
    )

    print(json.dumps({
        "decision": "block",
        "reason": "\n".join(parts),
    }))
    sys.exit(0)


if __name__ == "__main__":
    main()
