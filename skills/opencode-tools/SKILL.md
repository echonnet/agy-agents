---
name: opencode-tools
description: Integration index for OpenCode workers (LLM wiki, codegraph, Context7, graphify). Use only when wiring one of these into a worker prompt or troubleshooting that integration. Do NOT use for agent ids/flags (use opencode-agents) or config verification (use opencode-verify).
---

# OpenCode integrations

Load only the section you need. Agent ids, `opencode run` flags and tool names
live in `opencode-agents`; do not duplicate them here.

## MCP availability

The two MCP servers in `opencode/opencode.json` (`context7`, `codegraph`) ship
with `"disabled": true`. They are not live by default: Layer 1 enables a single
server per task with an explicit scope, purpose and budget, then disables it
again. If a section below assumes an MCP tool and it is not enabled, say so and
fall back to native CLI/`grep` rather than pretending the call worked.

## LLM wiki

- Hub: `${LLM_WIKI_HUB:-~/wiki}` (config: `~/.config/llm-wiki/config.json`).
- Topic layout: `topics/<repo>/wiki/**`; decisions are authoritative there.
- Use the `wiki` CLI directly (there is no topic flag; a topic is a hub
  directory `topics/<repo>/wiki/**`, and `wiki query`/`wiki ingest` operate on
  the hub configured in `~/.config/llm-wiki/config.json`):

```bash
wiki query "<question>"          # optional: --save / --page <name>
wiki ingest <file>               # optional: --all / --yes / --dry-run
wiki lint --skip-llm
```

- There is no `opencode run --command` flag. Put the intent in the prompt, or
  run the CLI. Do not wrap 21 commands in a worker card.

## agentmemory (retired)

AgentMemory and its `:3111` MCP server are retired (`inventory.md`); it is not a
configured integration in `opencode/opencode.json` and must not be re-enabled as
an architecture dependency. Use the wiki for decisions and native logs for
events.

## codegraph

- Only when the repo has `.codegraph/`.
- Prefer `codegraph_context` for a task, then one `codegraph_explore`.
- `codegraph_callers` / `callees` / `impact` / `trace` for structure.
- After switching branches, `codegraph sync`; check `codegraph_status` first.
- If a worktree was deleted, MCP may fail with `FileSystem.access`: restart the
  session in an existing cwd.

## Context7

Mandatory for library/framework/API/SDK/config syntax:

1. `context7.resolve-library-id`
2. `context7.query-docs` (one concept per query)

If the MCP is unavailable, report it; do not substitute training data.

## graphify

- On demand only: cross-code/docs concept graph or god nodes.
- Requires `graphify-out/` or an explicit user request.
- `graphify query "<q>" --budget 1500`.
- Not a replacement for codegraph on "who calls what".

## Docker / host probes

`docker logs --since` filters by log-record time, not message time. Confirm with
the timestamps inside the lines. Prefer `python3` over a missing `sqlite3`,
`jq`, `lsof` or `strace`.
