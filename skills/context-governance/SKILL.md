---
name: context-governance
description: Manage native session context and task evidence when context grows or artifacts need archival. Do NOT use as an additional commit gate or for git mechanics (git-workflow).
---

# Context governance

Use native compaction before considering takeover. Keep the existing Issue Owner, worktree, exact SHA, PR, pending-turn state, tests and unresolved findings. Use the handoff skill only for an actual settled ownership transfer. Do not create a second context tree or copy native session histories.

For task artifacts, use the existing repository's evidence locations and retention policy. Preserve active, dirty and unverified evidence. Archive screenshots before deletion; retain at least two weeks and until the related Issue is closed. Do not delete or relocate historical context solely to meet a token or file-size threshold.

Read only relevant sections and bounded log windows; no duplicate mandatory pre-commit context sweep.
