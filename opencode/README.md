# OpenCode Configuration

This directory provides portable OpenCode agent definitions and configuration templates for `agy-opencode-hc-mattskills-harness`. Run `./scripts/install.sh` from the repository root to link or copy these files into `${AGENTS_HOME:-~/.agents}/opencode/`.

## Files

| File | Purpose |
|---|---|
| `opencode.json` | Default model, runtime fallback plugin options, permissions, and default-disabled MCP servers |
| `AGENTS.md` | OpenCode-specific engineering rules |
| `agents/writer.md` | Zero-ASK bounded worktree `writer` agent |
| `agents/reviewer.md` | Natively enforced read-only pinned-SHA `reviewer` agent |
| `agents/triage.md` | Read-only Stage 1 `triage` agent |
| `cli.json` | CLI diff and session settings |
| `tui.json` | TUI configuration |
| `lsp-install-decisions.json` | Explicit LSP install decisions |
| `commands/*.md` | Reusable slash commands |

## Never Tracked

- `service.json`, `*.env`, `*.env.*`, `*.pem`, `*.key` — credentials and machine-local runtime state
- `node_modules/`, `package.json`, `bun.lock` — install artifacts
- `plugin-packages/`, `plugins/` — runtime package artifacts

## Model Configuration & Environment Overrides

- `opencode/opencode.json` ships with a generic public default (`openai/gpt-5-mini`) and an `opencode-runtime-fallback` plugin configuration (`retry_on_errors: [429, 500, 502, 503, 504]`, `cooldown_seconds: 300`, `fallback_models: []`).
- Customize `model`, `small_model`, and per-agent `fallback_models` in `opencode.json` for your configured providers, or override per run via environment variables:
  - `OPENCODE_MODEL`: Optional model override passed to `writer` and `triage` runs (used by `scripts/lane-run.py` and `templates/writer-opencode.md`).
  - `OPENCODE_REVIEW_MODEL`: Optional model override passed to the Tier-3 read-only `reviewer` agent (used by `scripts/lane-run.py` and `templates/reviewer-opencode.md`).
- Credential (`401`/auth), permission denial, and coding/review failures fail closed. `reviewer` stays strictly read-only and separate from Writer execution. Start a new OpenCode session to pick up configuration edits.
