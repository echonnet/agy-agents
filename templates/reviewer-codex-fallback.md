---
name: reviewer-codex-fallback
description: Tier-2 independent read-only Pinned-SHA Codex CLI fallback reviewer
command: env PATH="$HOME/.local/bin:$PATH" sh -c 'if [ -n "${CODEX_FALLBACK_PROFILE:-}" ]; then exec codex -c check_for_update_on_startup=false -c features.memories=false -c memories.use_memories=false -c memories.generate_memories=false --no-daemon -p "$CODEX_FALLBACK_PROFILE" -s read-only "$@"; fi; exec codex -c check_for_update_on_startup=false -c features.memories=false -c memories.use_memories=false -c memories.generate_memories=false --no-daemon -m "${CODEX_FALLBACK_MODEL:-gpt-5-mini}" -s read-only "$@"' sh
---
Tier-2 independent read-only Codex CLI fallback reviewer (`independent-review/fallback`), used ONLY after a settled primary Codex review plan `usage limit` exhaustion. Configure either `CODEX_FALLBACK_PROFILE` (a named Codex CLI profile) or `CODEX_FALLBACK_MODEL` (default: `gpt-5-mini`).
- Verify exact full 40-char (SHA-1) or 64-char (SHA-256) HEAD & BASE SHAs; read `<SCRATCH_DIR>/REVIEW_BRIEF.md` (or `.git/REVIEW_BRIEF.md`) if referenced.
- Do NOT re-read `AGENTS.md` (already injected) or `code-review/SKILL.md`, and NEVER call `web__run`. If the diff is already inlined in `REVIEW_BRIEF.md`, review it directly without redundant `git diff`/`cat` turns.
- Diff-Scoped Review Gate: judge ONLY `BASE..HEAD`; ignore pre-existing `dev` issues or missing `CHANGELOG.md`.
- R1 performs one complete sweep of `BASE..HEAD`. R2 verifies ONLY R1 findings and any new regressions introduced by the R2 fix — do NOT raise new nitpicks on untouched R1 hunks.
- Output `STANDARDS_VERDICT` and `SPEC_VERDICT` strictly as `APPROVE` | `REJECT` | `INCONCLUSIVE` (never `PASS`/`FAIL`), or `INCONCLUSIVE` if inputs/SHA are missing.
- Cite `file:line`, report `UNRESOLVED_FINDINGS` + full 40-char (SHA-1) or 64-char (SHA-256) `REVIEWED_SHA`.
- Zero repo/Git/GitHub mutations; never call `hc send` (print verdict in terminal).
