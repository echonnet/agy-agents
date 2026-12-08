---
name: git-workflow
description: Git branch, commit, push, protected-branch rules, worktree ownership and safe resource cleanup. Use for Git lifecycle rules. Host provisions and removes Worktrees; the Coordinator reconciles ownership; Writer never creates or removes Worktrees. Do NOT use for PR bodies (use pr).
---

# Git Workflow

## Core principles

- Use the existing task branch and checkout; resolve base and PR target from repository rules and the accepted task contract.
- Never commit or push directly to a protected branch, force push, destructively reset or bypass a hook. Follow `AGENTS.md` §3 tiered `dev` gate: Layer 1 Peer Coordinators may auto-merge/sync/clean up Routine `dev` (`tier=auto`) after focused tests and pinned-SHA review pass; Critical `dev` (`tier=hold`) stops at `MERGE_READY` for Owner approval; `main`／Production require separate explicit Owner authorization.
- The trusted Host provisions the authorized worktree; the Coordinator reconciles ownership. Use the canonical Host provisioning path: `${AGY_WORKTREES_ROOT:-~/worktrees}/<repo>-<issue-number>-<intent>` (flat sibling layout). Reuse one branch／Worktree／PR per objective; preserve all active or dirty worktrees.

## 現行 SSOT（Gate 0）

正式政策以 `AGENTS.md` §3／§4、GitHub Branch Protection 及現有本機 Git hooks 為準。`scripts/install-git-hooks.sh` 將 Hook SSOT 安全安裝到共用 Git 設定；若現有 Hook 或 `core.hooksPath` 與 SSOT 不一致便拒絕覆寫並 Fail Closed。`prepare-commit-msg` 治理 `--no-verify`／`-n`：正常 Agent feature-branch Commit 可用；protected branch 的任何 Bypass 及 Agent Bypass 一律 fail closed；Human Bypass 只可由已核實 Human Console 在 feature branch 使用（live root terminal、`hc get` metadata、真實 Herdr App Space/Tab/Pane binding、process ancestry 含該 terminal 且不含 Agent runtime）。`reference-transaction` 阻止本機受保護 Ref 更新；正式 PR 合併後的 Host `dev` Sync 即使使用 `CONFIG_ALLOW_PROTECTED_UPDATE=dev`，亦只可更新至已 Fetch 的 `origin/dev` Tip，並須通過 Git ancestry 的非刪除 Fast-forward 驗證，不放寬 Commit Hook。`git push --no-verify` 會繞過 `pre-push`，Hook 無法偵測；只有 OpenCode 原生 Deny `git push*--no-verify*` 可靠，其他 Runtime 屬 unsupported／unprotected，不新增 wrapper／Shell Parser。`core.hooksPath` 只以 `git config --local` 寫入 common-dir `.git/config`，所有 linked worktrees 共用，即使啟用 `extensions.worktreeConfig` 亦然；`git config --worktree` 才是 per-worktree override，Installer 必須拒絕此類有效覆寫，永不設 global。Local Hook 是防誤操作，不是遠端安全邊界；如 GitHub 有實際 enforceable rule，仍須遵守。OpenCode 使用原生 Permission；不載入自訂 Git／Shell Guard。

## Branch and worktree

- Use the repo-approved feature branch naming and existing assigned worktree.
- Host reconciles Issue／PR／Owner／HC process and provisions the assigned Worktree only when absent. The Coordinator verifies and uses its assigned Worktree; Writer operates only inside it; Codex is read-only. Layer 1 Coordinator provisions, reconciles, and removes task Worktrees; Writer never creates or removes a Worktree.
- Do not switch another owner's checkout, reset unexpected HEAD, or assume a global base branch. Preserve active／dirty／unknown-owner Worktrees and all unique or ignored research data.

## 常用操作（遵守 SSOT）

- **提交前**：`git status` / `git diff` 確認範圍；按專案規範執行 lint/test/typecheck。
- **提交訊息**：Conventional Commits（`feat|fix|refactor|docs|test|chore|perf`）＋英文描述；Issue／PR／留言等工程紀錄遵循專案語言政策與實際 Agent Provenance。
- **Push / PR & Merge**: within verified task scope, the assigned Layer 1 Coordinator alone pushes the assigned feature branch after Writer settlement and creates/updates its bound Draft PR with the verified repository-specific base (see `pr` and `github-cli`). Once tests and pinned-SHA review pass, Layer 1 applies `AGENTS.md` §3 (`tier=auto` auto-promotes/merges/syncs/closes/cleans up; `tier=hold` stops at `MERGE_READY` for Owner).
- **Closeout**: after authorized merge, sync only if needed. Terminal retirement, Worktree removal, Local Branch deletion and Remote Branch deletion are independent operations; follow the separate evidence gates in `AGENTS.md` §3 and the Issue tracker closeout rules (`docs/agents/issue-tracker.md`). Worktree removal requires settled/exited Owner, no live HC descendants or pending delivery, verified integration into the intended base, no dependent checkout and no staged／tracked／untracked／unreviewed ignored data. Use ordinary `git worktree remove` only; if it refuses, stop. Delete a Local Branch separately with `git branch -d` only after no Worktree/dependent PR remains and integration is verified. Remote deletion is optional and requires explicit policy/authorization. Never use `worktree remove --force`, `branch -D` or `git clean -fdx` for routine cleanup.
- **衝突處理**：見 `resolving-merge-conflicts` skill（禁止在受保護分支上操作）。
