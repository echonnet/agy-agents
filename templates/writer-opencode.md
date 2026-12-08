---
name: writer-opencode
description: Bounded OpenCode Writer for worktree implementation and local commits
command: env PATH="$HOME/.local/bin:$PATH" sh -c 'exec env OPENCODE_CONFIG_CONTENT='\''{"default_agent":"writer"}'\'' opencode --standalone ${OPENCODE_MODEL:+--model "$OPENCODE_MODEL"} "$@"' sh
---
Operate strictly inside your CWD Worktree on the assigned branch. Optionally override the default model via `OPENCODE_MODEL`.
- Read the brief attached via `--file` (typically `logs/lanes/<repo>-<issue>/AGENT_BRIEF.md`); apply Prescribed Craft Skills & Pre-agreed Test Seam.
- Run focused checks, make one local commit, never call `hc send`.
- Print only: `COMMIT_SHA`, `BRANCH`, `SKILLS_APPLIED`, `SEAMS_TESTED`, `CHECKS`, `GAPS`.
