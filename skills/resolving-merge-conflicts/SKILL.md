---
name: resolving-merge-conflicts
description: "Resolve an in-progress git merge or rebase conflict on a feature branch: find each hunk's primary source, preserve both intents, run the project's typecheck, tests and format, then finish the merge. Do NOT use on main, dev or any protected branch (stop and report) or for authoring new behaviour."
---

**Gate 0:** If the in-progress merge/rebase is on `main`, `dev`, or any protected branch, STOP and report to the user. Do not stage-and-commit.

1. **See the current state** of the merge/rebase. Check git history, and the conflicting files.

2. **Find the primary sources** for each conflict. Understand deeply why each change was made, and what the original intent was. Read the commit messages, check the PRs, check original issues/tickets.

3. **Resolve each hunk.** On a feature branch, preserve both intents where possible. Where incompatible, pick the one matching the merge's stated goal and note the trade-off. Do **not** invent new behaviour. On a feature branch, always resolve; never `--abort`. If the conflict is on a protected branch, stop per Gate 0.

4. Discover the project's **automated checks** and run them — typically typecheck, then tests, then format. Fix anything the merge broke.

5. **Finish the merge/rebase — feature branch only.** Stage everything and commit, then continue the rebase until all commits are rebased. On a protected branch, do not stage-and-commit; stop and report.
