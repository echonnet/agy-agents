---
name: implement
description: "Implement a piece of work based on a spec or set of tickets. Do NOT use for turning a discussion into a spec (use to-spec) or for charting work too large for one session (split it into smaller tickets first)."
---

Implement the work described by the user in the spec or tickets.

If the user or the dispatch passes a ticket/brief reference, read it from the provided tracker or `AGENT-BRIEF.md` and state its title before starting. Zero-ASK: never ask interactive questions; if the reference or scope is ambiguous, or a needed permission/dependency is missing, stop and report the blocker in the final Settlement (`GAPS`) for the Layer 1 Coordinator to resolve.

Call the Skill tool with "tdd" where possible, at pre-agreed seams.

Apply verification-workflow to the accepted ticket: TDD, focused and required precommit checks, affected dependencies and safety contracts. Inspect the actual diff and acceptance directly, including related callers, shared invariants, negative paths and applicable type/lint checks. Diagnose the root cause of related findings together and fix concrete gaps in the same Writer turn; do not return an incomplete candidate after only the narrow symptom passes. This self-check is implementation, not independent review: do not load code-review or delegate Standards/Spec from an assigned Coordinator-led Writer.

Commit the work to the assigned branch of the assigned Worktree; never `git push`, `gh pr*`, `gh issue*`, merge or close the Issue. Complete any risk-required full existing CI on the clean committed candidate before publication when feasible; report a concise final settlement with committed SHA, actual commands, exits, tested content, relevant native model/skill provenance and gaps; do not reproduce the tool transcript. The Layer 1 Coordinator owns only the missing checks, publication and merge. If recovering an existing commit, reconcile acceptance and evidence before making changes; do not redo completed work. For independent review findings, fix the actionable delta under the same Issue and return the new candidate and affected verification. The Layer 3 Reviewer chain (`Codex CLI` primary -> `Codex CLI` fallback -> read-only `OpenCode` `reviewer`) is commissioned by the Layer 1 Coordinator and runs against the pinned SHA; do not self-approve or delegate Standards/Spec to another agent. A Layer 2 `writer` reports its native HC settlement; the Layer 1 Coordinator arranges the independent review.
