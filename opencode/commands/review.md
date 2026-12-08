---
description: Review current branch/PR (standards + spec + safety)
agent: build
---

For an explicitly authorized standalone review only, review the current working tree and recent commits. Do not invoke this command from a Coordinator-led Writer or substitute it for the assigned independent Codex reviewer.

Constraints:
- Target branch is `dev` (or the repository's configured integration base), never `main`. Do not merge or push `main`.
- Follow `AGENTS.md`, project docs, and any applicable `docs/adr/*`.
- Prefer `gh` for PR/issue context when needed.
- Load skill `code-review` if useful; otherwise stay read-heavy.

Output:
1. Summary of what changed
2. Risks / ADR conflicts
3. Concrete fix list (ordered)
4. Whether this is ready for human vs agent follow-up
