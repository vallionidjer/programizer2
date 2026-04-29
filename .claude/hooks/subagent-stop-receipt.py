#!/usr/bin/env python3
"""
SubagentStop hook — emit a structured work receipt with ground-truth verification
whenever a subagent completes.

Reads the subagent's JSONL transcript, counts tool uses, extracts files touched,
surfaces interesting Bash commands, detects claimed commits, and verifies each
commit against git in every tracked repo from .claude/project.json. Emits the
receipt via hookSpecificOutput.additionalContext so it appears in the main
chat's next turn.

Fails silently on any parse error (non-blocking by design — observability should
never break the main flow).
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path


# Bash-command prefixes worth surfacing in the receipt.
INTERESTING_CMD_PATTERN = re.compile(
    r"^\s*(git |pytest\b|python[0-9.]*\s+-m\s+pytest\b|aws |terraform |docker |gh\s|npm |pip |yarn )"
)

# Match the commit-summary line that `git commit` prints to stdout:
#   [main e66ae14] chore(...): subject line
COMMIT_LINE_PATTERN = re.compile(r"\[([^\]]+)\s+([a-f0-9]{7,40})\]")


def _load_repo_candidates(cwd: str) -> list[tuple[str, str]]:
    """Return list of (display_label, absolute_path) tuples for every tracked repo.

    Reads .claude/project.json for tracked_repos. Falls back to the monorepo root
    alone if the config is missing (pre-/init state).
    """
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


def _read_payload() -> dict:
    try:
        return json.load(sys.stdin)
    except Exception:
        return {}


def _load_transcript(path: str) -> list[dict]:
    p = Path(os.path.expanduser(path))
    if not p.is_file():
        return []
    entries: list[dict] = []
    try:
        with p.open() as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    entries.append(json.loads(line))
                except json.JSONDecodeError:
                    continue
    except OSError:
        return []
    return entries


def _normalize_tool_result_content(content) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = []
        for item in content:
            if isinstance(item, dict):
                t = item.get("text")
                if t:
                    parts.append(t)
        return "\n".join(parts)
    return str(content)


def _collect_usage(entries: list[dict]) -> tuple[dict[str, int], set[str], list[str], list[str]]:
    tool_counts: dict[str, int] = {}
    files_edited: set[str] = set()
    bash_commands: list[str] = []
    tool_result_texts: list[str] = []

    for entry in entries:
        etype = entry.get("type")
        content = entry.get("content")
        if not isinstance(content, list):
            continue

        if etype == "assistant":
            for item in content:
                if not isinstance(item, dict) or item.get("type") != "tool_use":
                    continue
                name = item.get("name", "unknown")
                tool_counts[name] = tool_counts.get(name, 0) + 1
                tool_input = item.get("input", {}) or {}
                if name in ("Edit", "Write"):
                    fp = tool_input.get("file_path")
                    if fp:
                        files_edited.add(fp)
                elif name == "Bash":
                    cmd = tool_input.get("command")
                    if cmd:
                        bash_commands.append(cmd)

        elif etype == "user":
            for item in content:
                if not isinstance(item, dict) or item.get("type") != "tool_result":
                    continue
                tool_result_texts.append(
                    _normalize_tool_result_content(item.get("content", ""))
                )

    return tool_counts, files_edited, bash_commands, tool_result_texts


def _extract_commit_claims(tool_result_texts: list[str]) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for text in tool_result_texts:
        for m in COMMIT_LINE_PATTERN.finditer(text):
            sha = m.group(2)
            if sha not in seen:
                seen.add(sha)
                result.append(sha)
    return result


def _verify_commit(sha: str, candidates: list[tuple[str, str]]) -> str | None:
    """Return the label of the repo containing the commit, or None if not found."""
    for label, repo in candidates:
        if not os.path.isdir(os.path.join(repo, ".git")):
            continue
        try:
            res = subprocess.run(
                ["git", "-C", repo, "cat-file", "-e", sha],
                capture_output=True,
                timeout=5,
            )
        except (subprocess.TimeoutExpired, FileNotFoundError):
            continue
        if res.returncode == 0:
            return label
    return None


def _build_receipt(
    agent_type: str,
    agent_id: str,
    tool_counts: dict[str, int],
    files_edited: set[str],
    bash_commands: list[str],
    commit_verifications: list[tuple[str, str | None]],
    last_msg: str,
) -> str:
    lines: list[str] = []
    header_id = f" (id `{agent_id[:12]}`)" if agent_id else ""
    lines.append(f"Agent **{agent_type or 'unknown'}**{header_id} completed.")
    lines.append("")

    if tool_counts:
        ordered = sorted(tool_counts.items(), key=lambda kv: (-kv[1], kv[0]))
        lines.append("**Tools used:** " + ", ".join(f"{k}: {v}" for k, v in ordered))
        lines.append("")

    if files_edited:
        lines.append("**Files written/edited:**")
        for fp in sorted(files_edited):
            lines.append(f"- `{fp}`")
        lines.append("")

    interesting = [c for c in bash_commands if INTERESTING_CMD_PATTERN.match(c)][:12]
    if interesting:
        lines.append("**Key commands:**")
        for c in interesting:
            display = c if len(c) < 120 else c[:120] + "…"
            display = display.replace("`", r"\`")
            lines.append(f"- `{display}`")
        lines.append("")

    if commit_verifications:
        lines.append("**Commits claimed (verified against git ground-truth):**")
        any_unverified = False
        for sha, verified_in in commit_verifications[:10]:
            if verified_in:
                lines.append(f"- `{sha[:12]}` ✓ in {verified_in}")
            else:
                any_unverified = True
                lines.append(
                    f"- `{sha[:12]}` ✗ NOT FOUND in any tracked repo — "
                    "possible hallucination or orphan commit; verify before trusting."
                )
        if any_unverified:
            lines.append("")
            lines.append(
                "⚠ Unverified commit hashes detected. Either the agent ran git in an "
                "unexpected cwd, the repo isn't in .claude/project.json `tracked_repos`, "
                "or the agent fabricated the hash in its output. Investigate."
            )
        lines.append("")

    if last_msg:
        truncated = last_msg if len(last_msg) <= 1500 else last_msg[:1500] + "…"
        lines.append("**Agent's final message:**")
        lines.append(truncated)

    return "\n".join(lines).rstrip() + "\n"


def main() -> None:
    payload = _read_payload()
    if not payload:
        sys.exit(0)

    agent_type = payload.get("agent_type", "")
    agent_id = payload.get("agent_id", "")
    transcript_path = payload.get("agent_transcript_path", "")
    last_msg = payload.get("last_assistant_message", "") or ""
    cwd = payload.get("cwd", "")

    if not cwd:
        sys.exit(0)

    candidates = _load_repo_candidates(cwd)
    entries = _load_transcript(transcript_path) if transcript_path else []
    tool_counts, files_edited, bash_commands, tool_result_texts = _collect_usage(entries)
    commit_shas = _extract_commit_claims(tool_result_texts)
    commit_verifications = [(sha, _verify_commit(sha, candidates)) for sha in commit_shas]

    receipt = _build_receipt(
        agent_type=agent_type,
        agent_id=agent_id,
        tool_counts=tool_counts,
        files_edited=files_edited,
        bash_commands=bash_commands,
        commit_verifications=commit_verifications,
        last_msg=last_msg,
    )

    print(json.dumps(
        {
            "hookSpecificOutput": {
                "hookEventName": "SubagentStop",
                "additionalContext": receipt,
            }
        }
    ))
    sys.exit(0)


if __name__ == "__main__":
    main()
