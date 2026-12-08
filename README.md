# `agy-opencode-hc-mattskills-harness`

A portable, open-source multi-agent engineering harness combining **Antigravity (`agy`)**, **OpenCode**, **Herdr (`hc`)**, and **Matt Pocock's engineering workflow skills**.

## 1. Architecture & Components

1. **AGY Plugin (`plugins/agy-harness/`)**
   - **Orchestrator vs Subagent Tier Model (`Neon` / `Hydrogen`)**: This harness uses **`Neon`** to designate the **Primary Orchestrator Tier** (high-reasoning parent coordinator sessions) and **`Hydrogen`** to designate the **Lightweight Subagent Tier** (fast, low-cost worker and reconnaissance subagents invoked with `Model: "flash"` / `"flash_lite"` / `"pro"`). Separating `Neon` planning/approval from `Hydrogen` file edits and bulk log reads preserves orchestrator context and prevents accidental subagent model escalation.
   - **Dual-Mode Architecture**: Daily work stays in `general agy` with full native capabilities; `/agy-master` (`--agent agy-master`) enforces a thin decide-and-approve brain (`edit_file`/`write_file` removed, `run_workflow` denied, `invoke_subagent` limited to read-only `lane-reader`).
   - **Hydrogen Context-Isolation Subagents**: `explore`, `lane-reader`, `coder`, and `cleaner` (`Model: "flash"`, concise `<=1KB` digest replies).
   - **Fail-Closed `PreToolUse` Guard (`scripts/neon_guard_hook.py`)**: Blocks `Model='inherit'` / Neon subagent leakage, blocks direct Neon repo edits outside artifact/brain roots, enforces `agy-master` tool boundaries, and fails closed on malformed payloads or missing/unrecognized session metadata (allowing step-1 repo edits only for explicitly verified write-capable `coder` subagents or explicit non-Neon models).

2. **OpenCode Templates (`opencode/`)**
   - `opencode.json`: Default model (`openai/gpt-5-mini`), runtime fallback plugin skeleton (`opencode-runtime-fallback`), tool output caps, read/shell safety denylists, and default-disabled MCP servers (`context7`, `codegraph`).
   - `agents/{writer,reviewer,triage}.md`: Zero-ASK bounded worktree `writer`, natively read-only pinned-SHA `reviewer`, and read-only Stage 1 `triage` agent.
   - `commands/review.md`: Standalone branch/PR review slash command.

3. **HC Orchestration Engine & Templates (`scripts/lane-run.py`, `scripts/lane_runner/`, `templates/`)**
   - Deterministic Stage 1–4 lane runner: `--triage` (parallel read-only OpenCode brief drafts + 0-token validator), `--issues` / `--batch` (worktree isolation, OpenCode R1/R2 writer, Codex primary/fallback/OpenCode Tier-3 reviewer chain, `tier=auto` merge vs `tier=hold` Draft PR), `--resume`, `--status`, `--dry-run`, `--compact`.
   - `templates/*.md`: Herdr pane templates (`coordinator-agy`, `writer-opencode`, `explore-opencode`, `reviewer-codex`, `reviewer-codex-fallback`, `reviewer-opencode`).

4. **22 Portable Workflow Skills (`skills/`)**
   - Upstream planning & domain skills: `grilling`, `domain-modeling`, `codebase-design`, `to-spec`, `triage`, `handoff`, `research`.
   - Delivery, review & debugging skills: `implement`, `tdd`, `diagnosing-bugs`, `issue-workflow`, `code-review`, `verification-workflow`, `resolving-merge-conflicts`, `pr`, `git-workflow`, `github-cli`.
   - Runtime & governance skills: `hc-handbook`, `opencode-agents`, `opencode-tools`, `opencode-verify`, `context-governance` (plus `_shared/`).

## 2. Configuration (Environment Variables)

| Variable | Default | Purpose |
| --- | --- | --- |
| `AGENTS_HOME` | `~/.agents` | Global agent SSOT root (skills, opencode, herdr templates, closeout/status scripts) |
| `AGY_HARNESS_ROOT` | Repo root | Path to this harness checkout (for `lane-run.py`, `plugins/agy-harness`) |
| `HC_BIN` | `which hc` or `~/.local/bin/hc` | Path to Herdr CLI binary |
| `OPENCODE_BIN` | `which opencode` or `~/.local/bin/opencode` | Path to OpenCode binary |
| `AGY_WORKTREES_ROOT` | `~/worktrees` | Parent directory for isolated lane git worktrees |
| `AGY_SCRATCH_ROOT` | `$AGY_HARNESS_ROOT/logs/lanes` | Scratch directory for briefs, raw logs, and `outcome.json` |
| `AGY_BRAIN_ROOT` | `~/.gemini/antigravity-cli/brain` | Antigravity brain/transcript root for `neon_guard_hook.py` |
| `AGY_HANDS_OFF_GLOBS` | `""` (empty) | Comma-separated globs of untouchable repos/paths/branches (e.g. `vendor/legacy-*`) |
| `CODEX_REVIEW_MODEL` | `gpt-5` | Primary Codex CLI model used by `templates/reviewer-codex.md` and `lane-run.py` |
| `CODEX_FALLBACK_MODEL` | `gpt-5-mini` | Tier-2 Codex CLI fallback model used by `templates/reviewer-codex-fallback.md` |
| `CODEX_FALLBACK_PROFILE` | `""` (empty) | Optional named Codex CLI profile (`-p`) for `templates/reviewer-codex-fallback.md` |
| `OPENCODE_MODEL` | `""` (uses `opencode.json`) | Optional OpenCode model override for `writer` and `triage` runs |
| `OPENCODE_REVIEW_MODEL` | `""` (uses `opencode.json`) | Optional OpenCode model override for Tier-3 read-only `reviewer` runs |

## 3. Installation

Run the portable installer to link or copy `skills/`, `opencode/`, `templates/`, and `plugins/agy-harness/` into `$AGENTS_HOME` (`~/.agents` by default):

```bash
# Preview actions without writing anything
./scripts/install.sh --dry-run

# Install symlinks into ${AGENTS_HOME:-~/.agents}
./scripts/install.sh
```

To copy files instead of symlinking, pass `--copy`. Existing non-symlink targets are backed up with a `.bak` suffix only when `--force` is passed; otherwise the installer leaves them untouched.

## 4. Verification

```bash
# Run unit tests
python3 -m pytest -q tests

# Validate Antigravity plugin strictly (must exit 0 with 0 warnings)
agy plugin validate plugins/agy-harness --strict

# Preview a lane without mutating git/GitHub/Herdr
python3 scripts/lane-run.py --repo-path /path/to/repo --issues 1 --dry-run
```
