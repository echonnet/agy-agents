# Integration details (on-demand)

This reference holds the longer examples that used to sit in `opencode-tools`.
Load it only when the short index is not enough.

## LLM wiki — query and lint

```bash
# Query the hub with citations (no topic flag; topics are hub directories)
wiki query "為什麼 lane 用 dev 做 base"

# Structural lint (no model call)
wiki lint --skip-llm

# Ingest a file into raw/ (compile is a separate step)
wiki ingest <file>              # optional: --all / --yes / --dry-run
```

Rules:

- Do not read the whole `_index.md` on every query. Query first; open only the
  matching article.
- A decision belongs in `wiki/`; the event belongs in a durable ops/report log.
- If the hub is not a git repo with a remote, do not invent a PR; commit
  locally and report.

## agentmemory — retired

AgentMemory and its `:3111` MCP server are retired (`inventory.md`). It is not a
configured MCP server in `opencode/opencode.json`; do not treat it as an
integration or re-introduce `memory_*` calls. Use the wiki for decisions and
native logs for events.

## codegraph — bounded exploration

```text
codegraph_context(task="<task>")
codegraph_explore(symbols=["a","b"])
codegraph_trace(from="A", to="B")
codegraph_impact(symbol="X", depth=2)
codegraph_status()
```

Rules:

- Run `codegraph status` after a branch switch; `codegraph sync` if stale.
- `.codegraph/` is gitignored and rebuildable; never hand-edit it.
- If the MCP times out, check for a parent-directory `.codegraph/` hijacking the
  cwd, and for a deleted worktree path.

## Context7 — one concept per query

```text
resolve-library-id(libraryName="OpenCode", query="plugin hooks")
query-docs(libraryId="/org/project", query="how to register a tool hook")
```

Do not combine unrelated concepts into one query.

## graphify — when a concept graph is actually needed

```bash
graphify query "where is the lane lifecycle defined" --budget 1500
graphify explain "<node>"
```

Use only when `graphify-out/` exists or the user asks for a graph/god-node
analysis. For ordinary code search, use codegraph or grep.
