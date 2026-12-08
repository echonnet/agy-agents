---
name: opencode-agents
description: Use when looking up OpenCode agents, run flags, tools or worker dispatch contracts. Do NOT use for MCP integrations (opencode-tools) or live config checks (opencode-verify).
---

# OpenCode agents and CLI

Model defaults live in `opencode/opencode.json` and can be overridden per run with `OPENCODE_MODEL` (for `writer`/`triage`) and `OPENCODE_REVIEW_MODEL` (for `reviewer`).

## Real agents (`opencode debug agents`)

| id | mode | Use |
|---|---|---|
| `writer` | primary | Zero-ASK sandbox Writer (`question` disabled, no `git push*`, no `gh pr*`). |
| `reviewer` | primary | Read-only Layer 3 Tier-3 fallback reviewer (`edit`/`write` denied). |
| `triage` | primary | Read-only Stage 1 Issue triage agent (`lane-run.py --triage`); inspects the embedded Issue snapshot and drafts a ≤1.5KB `## Agent Brief` Gate Card into lane logs only. |
| `build` | primary | Default built-in executor. |
| `plan` | primary | Read-only planning. Not dispatchable as a subagent. |
| `compaction` | primary | Internal context compaction. |
| `summary` | primary | Internal summarisation. |
| `title` | primary | Internal title generation. |
| `explore` | subagent | Fast codebase search. |
| `general` | subagent | Multi-step research/execution. |

The harness defines `writer`, `reviewer` and `triage` under `opencode/agents/` (`implementer` and `issue-refiner` are retired in VNext 3.0; Layer 1 Coordinators own bounded Issue refinement and `gh issue*` writes). Use `opencode debug agents` to verify the live effective inventory. The following do **not** exist in this runtime: `implementer`, `sisyphus`, `oracle`, `metis`, `momus`, `prometheus`, `hephaestus`, `atlas`, `librarian`, `multimodal-looker`, `sisyphus-junior`, `issue-refiner`.

Command:

```bash
opencode debug agents
opencode debug agents | jq -r '.[] | "\(.id) \(.mode)"'
```

`opencode agents` and `opencode agent list` are not commands.

## Dispatch & CLI reference

Layer 1 Coordinators dispatch OpenCode Writers via native `hc` using `templates/writer-opencode.md` (`--agent writer`, optionally `--model "$OPENCODE_MODEL"`). Inside OpenCode, `writer` / `build` delegates substantive subtasks via the native `subagent` tool (`explore`); internal child sessions settle in OpenCode without creating HC child IDs. Never use `--auto`.

### `opencode run` flags (verified)

```text
--continue, -c        continue the last session
--session, -s         session id
--fork                fork before continuing
--model, -m           provider/model#variant
--agent               agent id
--format              default | json
--file, -f            attach a file
--title               session title
--archived            create the session archived (out of session lists; scripted/CI + hc exec headless runs)
--thinking            show thinking
--auto                auto-approve non-denied permissions (PROHIBITED in VNext 3.0)
```

`--standalone` is a global flag (run with a private server instead of the shared background service) and is what the Herdr templates pass so orphaned workers do not attach to another session. `--pure`, `--dir` and `--command` do **not** exist. Put slash-command text in the prompt, or call the underlying CLI directly.

### Headless Recon (`opencode run`)

For a bounded, non-interactive reconnaissance pass without a Writer lane, dispatch the built-in read-only agents headless — `--agent plan` for read-only planning and `--agent explore` for fast codebase search — and capture stdout:

```bash
OPENCODE_CONFIG_CONTENT='{"default_agent":"plan"}' opencode run --standalone --archived --agent plan "<recon question>"
```

Use `hc exec --timeout 600` for a bounded run and `hc run --bg` when expected runtime exceeds 600s. Recon agents are read-only; they never commit or publish.

## Model & Runtime Fallback

Configure the default Writer model and optional `opencode-runtime-fallback` list in `opencode/opencode.json`:
- `opencode/opencode.json` sets `"model"` / `"small_model"` (default `openai/gpt-5-mini`) and configures `opencode-runtime-fallback` (`retry_on_errors: [429, 500, 502, 503, 504]`, `cooldown_seconds: 300`, per-agent `fallback_models`).
- Override models per invocation via `OPENCODE_MODEL` (Writer/Triage) or `OPENCODE_REVIEW_MODEL` (Tier-3 `reviewer`).
- `401/auth`, native permission denial, coding/review failures, and exhausted fallback chains fail closed. `reviewer` remains strictly read-only and separate from Writer execution.

## Tool names in this harness

| Tool | Notes |
|---|---|
| `shell` | Runs commands (`command`, `workdir`, `timeout`, `background`). Not `bash`. Prefer native background for long gates and bind the original Job ID to its completion notification. |
| `read` / `write` / `edit` | Files. `edit` needs a unique `oldString`. |
| `grep` / `glob` | Content and path search. |
| `execute` | Code Mode JS. `tools.shell()` is **not** available inside it. |
| `subagent` | Dispatch; `agent` + `prompt` (not `task()`). |
| `skill` | Load a skill by id. |

`lsp_diagnostics`, `interactive_bash`, `task()` and `bash(command=...)` belong to other harnesses and fail at runtime.

## Diagnostic checklist

1. Let OpenCode own Writer model routing and runtime fallback via `opencode/opencode.json` (and optional `OPENCODE_MODEL`); Layer 3 `reviewer` uses `--agent reviewer` (and optional `--model "$OPENCODE_REVIEW_MODEL"`).
2. Verify `--agent` in the effective native inventory (`writer`, `reviewer`).
3. No `task()`, `bash`, `lsp_diagnostics`, `interactive_bash`, or `--auto`.
4. `--format json` if the caller needs a session id.
5. Outer `timeout` for any worker run.
