# Credits & Upstream Attributions

`agy-opencode-hc-mattskills-harness` is licensed under the [MIT License](LICENSE) and builds on or adapts several open-source projects, specifications, and workflows.

**Repository Licensing Scope:** 100% of the files distributed in this repository—including `plugins/agy-harness/*`, `scripts/*`, `opencode/*`, `templates/*`, and `skills/*`—are original or adapted open-source implementations licensed under `MIT` (with compatible open-source SPDX upstream references such as `Apache-2.0` noted below). External CLI tools such as Google Antigravity CLI (`agy`) are user-installed external host runtimes; this repository does not contain or distribute any proprietary code.

## Upstream Projects & Open-Source References

| Component / Reference | Repository / Reference | License (SPDX) | Role in This Harness |
| --- | --- | --- | --- |
| **Matt Pocock Skills (`mattpocock/skills`)** | <https://github.com/mattpocock/skills> | `MIT` | Core planning, design, domain modeling, TDD, debugging, review, PR, and issue-workflow craft skills (adapted for multi-layer worktree orchestration). |
| **HumanLayer (`humanlayer/humanlayer` & `humanlayer/skills`)** | <https://github.com/humanlayer/humanlayer> · <https://github.com/humanlayer/skills> · [`show-me`](https://github.com/humanlayer/skills/blob/main/plugins/show-me/skills/show-me/SKILL.md) | `Apache-2.0` (`humanlayer`) / `MIT` (`skills`) | Visual summary menu (call trees, file trees, Mermaid, diffs) and Merge Danger framing adapted into `skills/pr/` (see also [`skills/pr/CREDITS.md`](skills/pr/CREDITS.md)). |
| **Herdr (`herdrdev/herdr-core`)** | <https://github.com/herdrdev/herdr-core> | `Apache-2.0` | Visible terminal/pane process orchestration (`hc`) and wait/settlement semantics documented in `skills/hc-handbook/`. `templates/*.md` in this repository are original `MIT`-licensed prompt templates authored for this harness. |
| **OpenCode (`opencode.ai`)** | <https://opencode.ai> · <https://github.com/anomalyco/opencode> | `MIT` | Standalone CLI (`opencode`), config schema (`https://opencode.ai/config.json`), agent permissions, and `opencode-runtime-fallback` integration in `opencode/`. |
| **`plugins/agy-harness/*` (for external host runtime Google Antigravity CLI `agy`)** | Original harness files targeting the external `agy` plugin & hook interface | `MIT` | Original `MIT`-licensed plugin manifest (`plugin.json`), `agents/*.md`, `rules/AGENTS.md`, and `PreToolUse` hook (`scripts/neon_guard_hook.py`) in `plugins/agy-harness/`. Google Antigravity CLI (`agy`) is strictly a user-installed External Host Runtime and is not distributed in this repository. |

## `skills/` Source Mapping

All 22 skill directories (plus `_shared/` and the plugin-bundled `agy-master` skill) are mapped below:

| Directory | Upstream Source | Adaptation / Notes |
| --- | --- | --- |
| `skills/grilling/` | `mattpocock/skills` (`grill-me`) | Adapted as non-interactive-safe design-tree grilling skill. |
| `skills/domain-modeling/` | `mattpocock/skills` | Domain glossary, ADR format, and multi-context glossary conventions. |
| `skills/codebase-design/` | `mattpocock/skills` | Deep-module vocabulary, seam design, and design-it-twice workflow. |
| `skills/to-spec/` | `mattpocock/skills` | Synthesizes settled decisions into tracker specs. |
| `skills/triage/` | `mattpocock/skills` | Adapted with the compact Thin Gate Card `## Agent Brief` protocol. |
| `skills/handoff/` | `mattpocock/skills` | Session compaction and ownership handoff document workflow. |
| `skills/research/` | `mattpocock/skills` | Primary-source bounded research workflow. |
| `skills/tdd/` | `mattpocock/skills` | Red-green-refactor workflow, seam testing, and mocking guidance. |
| `skills/diagnosing-bugs/` | `mattpocock/skills` | Tight feedback-loop bug diagnosis discipline and HITL loop template. |
| `skills/implement/` | `mattpocock/skills` | Adapted for isolated-worktree Zero-ASK implementation and settlement. |
| `skills/issue-workflow/` | `mattpocock/skills` | Adapted for Three-Layer delivery, pinned-SHA review, and tiered `dev` gate. |
| `skills/code-review/` | `mattpocock/skills` | Adapted for two-axis (Standards vs Spec) pinned-SHA independent review. |
| `skills/resolving-merge-conflicts/` | `mattpocock/skills` | Feature-branch merge/rebase conflict resolution with protected-branch Gate 0. |
| `skills/pr/` | `mattpocock/skills` + `humanlayer/skills` (`show-me`) | Incorporates visual summary framing from Dex Horthy's `show-me` skill. |
| `skills/_shared/` | `mattpocock/skills` | Shared grounding, deprecation, and reference helpers. |
| `skills/git-workflow/` | Original (`agy-opencode-hc-mattskills-harness`) | Git branch, worktree ownership, hook, and closeout lifecycle rules. |
| `skills/github-cli/` | Original (`agy-opencode-hc-mattskills-harness`) | Atomic `gh` CLI patterns for issues, PRs, and Actions diagnostics. |
| `skills/verification-workflow/` | Original (`agy-opencode-hc-mattskills-harness`) | Risk-based verification scope and evidence-reuse rules. |
| `skills/context-governance/` | Original (`agy-opencode-hc-mattskills-harness`) | Context compaction and artifact retention rules. |
| `skills/hc-handbook/` | Original (referencing `herdrdev/herdr-core`) | Native `hc` CLI, process lifecycle, wait/settlement, and troubleshooting guide. |
| `skills/opencode-agents/` | Original (referencing `opencode.ai`) | OpenCode agent inventory, CLI flags, and runtime fallback guidance. |
| `skills/opencode-tools/` | Original (`agy-opencode-hc-mattskills-harness`) | Optional MCP/wiki/codegraph integration index for OpenCode workers. |
| `skills/opencode-verify/` | Original (`agy-opencode-hc-mattskills-harness`) | OpenCode configuration and runtime verification checklist. |
| `plugins/agy-harness/skills/agy-master/` | Original (`agy-opencode-hc-mattskills-harness`) | Per-repo thin orchestrator protocol driving `scripts/lane-run.py`. |
