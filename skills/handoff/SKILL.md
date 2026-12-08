---
name: handoff
description: Compact the current conversation into a handoff document for another agent to pick up. Use when work must continue in a fresh session or another harness; Do NOT use for a runtime status report or a code review (use code-review).
argument-hint: "What will the next session be used for?"
---

> **Scope note:** This is the global handoff skill. Handoff files are Worktree-scoped by default; cross-Worktree transfer should use native Session messaging whenever possible.

## Output path

- Same Worktree: save the handoff at <WORKTREE_ROOT>/tmp/opencode/<ISSUE_ID>/handoff.md (or adhoc-<task-slug> when there is no Issue). Verify the exact path with git check-ignore before writing.
- Cross Worktree: prefer passing the handoff content through the receiving native Session. If a durable file is necessary, use $XDG_DATA_HOME/opencode/handoffs/<repo-slug>/<issue-id>/handoff.md (XDG_DATA_HOME unset: $HOME/.local/share) only after the Host explicitly authorizes that exact destination and native External Directory Permission allows it. If authorization is absent, do not write an external file; use native Session transfer or request the exact authorization.
- User-facing output: deliver the handoff inline when practical. A preview belongs under tmp/opencode/<ISSUE_ID>/outputs/; a persistent file outside the Worktree requires an exact user-selected destination and native External Directory Permission.
- Do not use OS Temp directories for handoff artifacts.

## Content

Include:

- Goal and current state (done / in progress / blocked)
- Decisions and why (link ADRs/specs/commits; do not restate them)
- Exact next actions, with commands
- Suggested skills for the next agent
- Open questions and risks

Do not duplicate artifacts; reference them by path or URL. If the user passed arguments, treat them as the next session's focus.

## Redaction (mandatory)

Redact API keys, passwords, tokens and PII. After writing, scan the file:

```bash
grep -nEi 'api[_-]?key|token|password|secret|BEGIN [A-Z ]+PRIVATE KEY' <file>
```

Any hit means rewrite before handing off.

## Recovery

Default: write the handoff only. For engineering, preserve the single Issue Owner, existing worktree, exact SHA, PR, unresolved findings, actual native turn and test/review evidence. Do not launch a new agent from this skill. The trusted Host may reconcile and transfer ownership at a settled boundary only; no duplicate Coordinator or Worker, and no pending turn may be lost.
