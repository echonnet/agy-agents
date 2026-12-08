---
name: explore-opencode
description: Single-command read-only OpenCode explore recon driven by the disposition brief (no edits, no commits)
command: env PATH="$HOME/.local/bin:$PATH" 'OPENCODE_CONFIG_CONTENT={"default_agent":"explore","agents":{"explore":{"mode":"primary"}}}' opencode --standalone
---
Read and follow ${AGY_HARNESS_ROOT:-.}/plugins/agy-harness/skills/agy-master/disposition-brief.md (read-only), then investigate these targets:
- Launch from the workspace/repository root (`--cwd <workspace-root>`); launching from a `worktrees/*` path is blocked by `external_directory` and prevents cross-worktree evidence collection.
- Never edit or write files, commit, push, remove/adopt worktrees or branches, or run any command the brief forbids — report facts plus the exact commands the Coordinator should run.
- End with the `=== VERDICTS ===` block so the Coordinator can read a verdict without grepping prose.
- The built-in `explore` agent ships as `mode=subagent`, so the env payload promotes it to `mode=primary`; `edit`/`write` stay denied and `shell` (including read-only `git`/`ls`) stays allowed. Verified with `OPENCODE_CONFIG_CONTENT=... opencode --standalone debug agents` (explore: primary) and plain `opencode debug agents` (builtin: subagent).
- Invoke as `hc run --bg --json --no-parent --name <x> --cwd <workspace-root> explore-opencode '<task>'`; the first task carries the targets to investigate.
