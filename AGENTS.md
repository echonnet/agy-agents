# `agy-opencode-hc-mattskills-harness` Workspace Rules

- **Native-First**: Use built-in `agy` CLI (`agy plugin validate`, `agy --output-format json -p='...'`, `run_workflow`) and native `hc` commands (`hc run`, `hc wait`, `hc read`) instead of custom wrapper or polling scripts.
- **Portable Configuration**: Respect `${AGENTS_HOME:-~/.agents}` and `${AGY_HARNESS_ROOT:-.}` instead of hardcoding machine paths. Do not mutate `~/.gemini/config/hooks.json`, `config.json`, or `settings.json` from repo tasks.
- **Plugin Validation**: After editing any plugin under `plugins/`, run `agy plugin validate <dir> --strict` and ensure exit code `0` with zero warnings.
- **Protected Branch**: Do not force-push `dev` or `main`.
