---
name: init
description: Initialize the programizer orchestration template for a new project. Run once, on first checkout. Asks about project name, repo layout, territories, audit posture, decisions-log style, and optional external-target layer. Writes .claude/project.json, stamps placeholders in CLAUDE.md + state/*.md, disables territory files that aren't in scope, and commits an initial scaffold to git. Safe to re-run with --reconfigure to change answers later.
---

# /init — Initialize programizer for a new project

This skill runs ONCE per new project, on first clone of the programizer template. It asks discovery questions, writes `.claude/project.json`, stamps placeholders in the template files, and removes territory files that aren't in scope.

## When to run

- Immediately after `git clone` of a programizer-derived repo (the SessionStart hook nags you with "Run /init to configure this project" if `.claude/project.json` is missing).
- With `--reconfigure` to change answers later (re-writes `.claude/project.json` but does NOT overwrite already-populated state files).

## What the skill does

Step-by-step, in order. All questions use AskUserQuestion. Never assume defaults without asking.

### Step 1 — Detect initialization state

```bash
test -f .claude/project.json
```

If exists AND no `--reconfigure` arg: say "This project is already initialized. Use /init --reconfigure to change settings." and exit.

If exists AND `--reconfigure`: read current values to pre-fill as defaults in questions.

If not exists: proceed to Step 2.

### Step 2 — Ask the discovery questions

Use AskUserQuestion. One question per round, but batch related questions when the Claude Code UI allows multiple AskUserQuestion calls in one turn.

**Q1 — Project identity:**
- `project_name` (human-readable, e.g. "Acme Platform")
- `project_slug` (lowercase, hyphen-separated, e.g. "acme-platform")
- `project_description` (one sentence — what the project does)

**Q2 — Repo layout:**
Offer two top-level choices:
- `monorepo` — everything in one git repo; orchestration + code + infra in same tree
- `multi-repo` — orchestration/state repo at root; separate checkouts for app + infra (gitignored at root, tracked in their own histories)

**Q2a (only if multi-repo):** how many sub-repos?
Offer presets + custom:
- `2 — app + infra` (most common)
- `3 — app + frontend + infra` (if frontend is a separate repo)
- `custom` — user specifies count and names

**Q2b (multi-repo per-sub-repo):** for each sub-repo ask:
- `label` (e.g., "app", "infra", "frontend")
- `path` (relative to orchestration root, e.g., "app/", "infrastructure/")
- `github_name` (e.g., "acme-app") — used for remote tracking

**Q2c (monorepo):** ask for:
- `app_path` (default: "." — the monorepo root; or "src/" for Python conventions)
- `infra_path` (default: "infrastructure/" — empty if no infra)
- `frontend_path` (default: "frontend/" — empty if no frontend)

**Q3 — Territories in scope:**
Multi-select checkbox:
- [x] `backend` — Python / Node / Go / other application-layer code
- [ ] `frontend` — React / Vue / Svelte / other SPA
- [ ] `infra` — Terraform / Pulumi / other IaC
- [ ] `cicd` — GitHub Actions / GitLab CI / other pipelines

Default: only `backend` checked. User selects whichever apply.

**Q4 — Audit posture:**
- `full-4-lens` (default) — correctness + security + performance + test-quality on every engineer commit. Best for production systems.
- `3-lens-scoped` — correctness + security + test-quality only (skip performance). Good for non-latency-critical work.
- `off` — no audit lenses. Dev/prototype only. The template loses most of its value; warn the user.

**Q5 — Decisions log style:**
- `DEC` (default) — sequential numbered entries in `state/DECISIONS_APPEND.md`. Append-only. Fast.
- `ADR` — one Markdown file per decision under `state/ADR/NNNN-title.md`. Nygard-style.
- `off` — no binding-decisions discipline. The template loses most of its value; warn the user.

**Q6 — External target layer (Layer 1):**
- `none` (default) — project has no external source of truth. Layer 1 is empty.
- `docs-dir` — a directory of Markdown files inside this repo. Asks for path.
- `external-sync` — external source (e.g., `.docx` files) with a sync script. Enables the `_examples/sync-external-docs.sh.example` hook. Asks for source dir + converter script path.

**Q7 — Scribe agent name:**
Default: `state-historian-masterbot`. Allow override if the user wants to rename (rare; most projects accept the default).

**Q8 — GitHub org/user:**
For remote tracking. Default: try `git config user.name` or `gh auth status` to pre-fill. Ask for confirmation.

**Q9 — Main branch name:**
Default: `main`. Allow override (`master`, `trunk`, `develop`).

### Step 3 — Write `.claude/project.json`

```json
{
  "project_name": "...",
  "project_slug": "...",
  "project_description": "...",
  "layout": "monorepo | multi-repo",
  "main_branch": "main",
  "scribe_agent": "state-historian-masterbot",
  "gh_org": "...",
  "tracked_repos": [
    {"label": "monorepo", "path": ".", "github_name": "...", "is_orchestration_root": true},
    {"label": "app", "path": "app/", "github_name": "..."},
    ...
  ],
  "app_path": "...",
  "frontend_path": "...",
  "infra_path": "...",
  "territories": ["backend", "frontend", "infra", "cicd"],
  "audit_posture": "full-4-lens | 3-lens-scoped | off",
  "decisions_log": "DEC | ADR | off",
  "external_target_layer": {
    "enabled": true,
    "type": "docs-dir | external-sync",
    "path": "...",
    "converter_script": "..."
  },
  "load_bearing_paths": [
    "app/",
    "infrastructure/"
  ]
}
```

**`load_bearing_paths`** is the list of paths the bash-permission-gate and cost-guard should treat as write-sensitive. Populated from the chosen territories' paths.

### Step 4 — Stamp placeholders in template files

Use sed (via Bash) to replace `{{PLACEHOLDERS}}` across:

- `CLAUDE.md`:
  - `{{PROJECT_NAME}}` → project_name
  - `{{SCRIBE_AGENT}}` → scribe_agent
  - `{{LAYER_1_PATH}}` → external_target_layer.path or "(none)"
  - `{{LAYER_3_PATHS}}` → comma-joined list of territory paths
  - `{{REPO_LAYOUT_BLOCK}}` → generated paragraph describing the chosen layout
  - `{{ENGINEER_AGENTS_LIST}}` → comma-joined list of enabled engineer agents

- `state/SYSTEM_STATE.md`, `state/STATUS_UPDATE.md`, `state/*_STATE.md`, `state/DECISIONS_APPEND.md`, `state/tasks.md`:
  - `{{PROJECT_NAME}}` → project_name
  - `{{PROJECT_DESCRIPTION}}` → project_description
  - `{{CURRENT_PHASE}}` → "Foundation" (default)
  - `{{APP_PATH}}`, `{{FRONTEND_PATH}}`, `{{INFRA_PATH}}` → as configured
  - `{{SESSION_NUMBER}}`, `{{DATE}}`, `{{SCOPE}}`, etc. → "(not yet set)" or the actual date

Do NOT touch `.claude/agents/*.md` — those are written generically and read `.claude/project.json` at invocation time.

### Step 5 — Disable unused territory files

For each territory NOT in `territories`:
- Delete the corresponding `state/<TERRITORY>_STATE.md` file.
- Delete the corresponding `.claude/rules/<territory>.md` rule file.
- Delete the corresponding `.claude/agents/<territory>-engineer.md` agent file.

This keeps the template minimal — users only see the rules/agents relevant to their project.

**Important:** delete, don't gate. A territory file present but "disabled" creates confusion. If a user later enables a new territory, `/init --reconfigure` can re-scaffold it from the template.

### Step 6 — Handle decisions-log choice

- If `DEC`: keep `state/DECISIONS_APPEND.md`. Delete `state/ADR/` if it exists.
- If `ADR`: delete `state/DECISIONS_APPEND.md`. Create `state/ADR/` with a `README.md` explaining the ADR format.
- If `off`: delete both `state/DECISIONS_APPEND.md` and `state/ADR/`. Warn the user that most of the orchestration template assumes a decisions log; they can always re-init later.

### Step 7 — Handle external target layer

- If `none`: no action.
- If `docs-dir`: create the configured directory with a README explaining what belongs there.
- If `external-sync`: rename `.claude/hooks/_examples/sync-external-docs.sh.example` → `.claude/hooks/sync-external-docs.sh` and stamp the configured source dir / converter path. Wire it up in `.claude/settings.json` under `PostToolUse`.

### Step 8 — Create initial session narrative

Write `state/sessions/2026-MM-DD-session0-init.md` recording:
- Session scope: "Initialize programizer template for {{PROJECT_NAME}}"
- Date + time
- Configuration chosen (all answers to Q1–Q9)
- Baseline commit: TBD (before first commit)
- Status: FINALIZED (session 0 closes itself since no engineer work happened)

This gives the scribe continuity from day 1.

### Step 9 — Generate the first commit

```bash
git add .claude/project.json
git add CLAUDE.md
git add state/
git commit -m "init(programizer): configure {{PROJECT_NAME}}

- Layout: {{LAYOUT}}
- Territories: {{TERRITORIES}}
- Audit posture: {{AUDIT_POSTURE}}
- Decisions log: {{DECISIONS_LOG}}
- External target layer: {{EXTERNAL_TARGET}}

Generated by /init on YYYY-MM-DD."
```

Do NOT push automatically. Tell the user the remote push is their call:
```
Run:
  git push -u origin {{MAIN_BRANCH}}
when you're ready to push to your GitHub remote.
```

### Step 10 — Surface next steps

Print a final summary:

```
Programizer initialized for {{PROJECT_NAME}}.

Enabled territories: {{TERRITORIES}}
Enabled agents: {{ENGINEER_AGENTS}}, 4 auditors, git-historian, runtime-verifier, {{SCRIBE_AGENT}}
Decisions log: {{DECISIONS_LOG}}

Next steps:
1. Review CLAUDE.md — it's now stamped with your project name. Read it top to bottom.
2. Populate state/SYSTEM_STATE.md with your project's current phase, blockers, and immediate next tasks. This is what the scribe and engineers read first on every invocation — seed it well.
3. (Optional) Populate state/INFRA_STATE.md with your cross-workstream spec if infra is enabled.
4. Start your first real work. Main-chat routes to engineers per the territory rules; auditors fire after each commit; scribe records Layer 2.

If you want to pull updates from the upstream programizer template later, run:
  scripts/sync-from-upstream.sh --help
```

## What /init does NOT do

- Does NOT create GitHub remotes (that's a user action — `gh repo create` + `git remote add`).
- Does NOT push to a remote (user action).
- Does NOT install any runtime dependencies for your app — it's purely orchestration scaffolding.
- Does NOT modify `.claude/hooks/*` scripts — the hooks are generic; they read `.claude/project.json` at invocation time.
- Does NOT install any Python packages or Node modules.
- Does NOT run any test suite — there are no tests yet; your project will add them.

## Re-configuration

`/init --reconfigure` re-asks the discovery questions (pre-filling current answers as defaults), re-writes `.claude/project.json`, and re-runs the territory-file enable/disable logic. It does NOT overwrite state files that have been populated with real content — it only touches the template scaffolding.

If you need to re-stamp a specific file (e.g., you renamed the project), run `/init --restamp` instead. That re-runs Step 4 only.

## Troubleshooting

- **Main chat refuses to run because state-write-fence fires.** `/init` writes to `state/**`; the scribe write-fence blocks non-scribe writes. The skill delegates writes to the `state-historian-masterbot` subagent to bypass the fence legitimately. If you see the block, confirm the skill is using the scribe subagent for state writes (not writing directly via the Write tool).
- **SessionStart hook complains about no `tracked_repos`.** You haven't run /init yet, or `.claude/project.json` is malformed. Re-run `/init` or validate the JSON with `jq '.' .claude/project.json`.
- **The git-drift-detector surfaces commits from sub-repos you haven't cloned yet.** Clone the sub-repos into the paths configured in `.claude/project.json tracked_repos`, or remove the entries you don't use.
