# `agy-harness` Plugin

Project-local Antigravity (`agy`) plugin: always-on rules, explicit `/agy-master` brain, Hydrogen context-isolation subagents, and the `PreToolUse` Neon guard.

## Agents

| Agent | Mode | Model | Purpose |
| --- | --- | --- | --- |
| `agy-master` | `mainAgent` (`--agent agy-master`) | coordinator-chosen (Hydrogen in the template) | Per-Repo decide-and-approve brain. `edit_file`/`write_file` removed; `invoke_subagent` mechanically limited to `lane-reader`; `run_workflow` denied. |
| `explore` | `general agy` subagent | `flash` | Read-only codebase/git/GitHub/ops recon (distinct from OpenCode `explore`); ≤1KB digest. |
| `lane-reader` | `general agy` + `/agy-master` subagent | `flash` | Read-only digest of Issue bodies, settlements, `codex_r*_raw.txt`, diffs, and pane tails; ≤1KB reply. |
| `coder` | `general agy` subagent | `flash` | Edits code/docs/tests, runs checks, creates local commits inside a caller-owned isolated worktree; no push/PR/merge. |
| `cleaner` | `general agy` subagent | `flash` | Pushes the feature branch, opens the PR, enforces the `codex_review_status.py` gate, merges to `dev`, and delegates FF-sync/cleanup to `lane-closeout.sh`; no file edits. |

`define_subagent` is intentionally absent from `agy-master`: `lane-reader` must be already discoverable from this plugin.

## Hooks

`hooks.json` registers the `agy-harness-neon-guard` `PreToolUse` hook for:

- `invoke_subagent` — requires `Model` in `flash`/`flash_lite`/`pro`; when structured `agentName == "agy-master"`, only `TypeName == "lane-reader"` is allowed.
- `run_workflow` — denied when structured `agentName == "agy-master"`; still available in `general agy`.
- `edit_file` / `write_file` / `replace_file_content` / `multi_replace_file_content` / `write_to_file` — blocks direct repo edits from a Neon main agent while allowing the antigravity brain/artifact roots.

`scripts/neon_guard_hook.py` trusts explicit `modelName` first (Neon blocks, verified non-Neon hints such as `flash`/`hydrogen` allow), then inspects the transcript tail (`transcriptPath`, `conversationId`, `parentConversationId`), and allows Neon brain/artifact writes via `artifactDirectoryPath`; unverified `agentName` values (including `coder`) never bypass Neon protection, and when transcript or model metadata is missing or unrecognized, it fails closed (treating the session as Neon-protected).

## Scripts & Tests

- `scripts/neon_guard_hook.py` — the guard evaluated by `hooks.json`.
- `../../tests/test_neon_guard_hook.py` — unit + subprocess coverage for Neon detection, structured `modelName`/`agentName`, `agy-master` whitelist/`run_workflow` denial, and fail-closed behavior.

## Validation

```bash
python3 -m pytest -q tests/test_neon_guard_hook.py
agy plugin validate plugins/agy-harness --strict
python3 "${AGENTS_HOME:-$HOME/.agents}/scripts/harness-contract-lint.py" --plugin-dir plugins/agy-harness
```

## Rules

Always-on behaviour lives in `rules/AGENTS.md`; the explicit `/agy-master` protocol lives in `skills/agy-master/SKILL.md`.
