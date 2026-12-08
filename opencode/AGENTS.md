# OpenCode Engineering Contract

- **Writer 角色**：`writer` primary 搭配唯讀 `explore` subagent。
- 由 Layer 1 Coordinator 透過 `hc`（`templates/writer-opencode.md`）派工；預設使用 `opencode/opencode.json` 設定的模型，或透過 `OPENCODE_MODEL` 環境變數覆寫。
- **Zero-ASK sandbox**：Role-level default-deny + 明確 Scoped Tool Allow + Shell Denylist；`question` tool 停用、不使用 YOLO `--auto`。
- Writer 僅能在單一 Worktree 內探索、實作、跑 focused tests 與 local `git commit`；嚴禁 `git push`、`gh pr*` 或 worktree／branch mutation。
- **Writer model fallback**：`opencode-runtime-fallback` 於單一 Session 內依 `opencode/opencode.json` 設定的 `fallback_models` 處理 429／5xx／timeout（`cooldown_seconds: 300`）。
- 401/auth、Permission Deny、編碼／Review 失敗一律 fail closed。
- **Layer 3 Tier-3 reviewer**：`reviewer`（`--agent reviewer`，可選 `--model "$OPENCODE_REVIEW_MODEL"`）為原生強制唯讀：`edit`／`write` 全禁，`shell` 預設拒絕任何寫入或可修改狀態的指令（含串接、重導向、管道、命令替換、`git -c`／`-C` 覆寫等），僅白名單放行唯讀 `git` 查詢（`git rev-parse HEAD`、`git rev-parse --verify *`、`git status --porcelain`、`git diff*`、`git log*`、`git show*`、`git merge-base*`）及 `read`／`glob`／`grep`，並停用 `question`／`subagent`；不加入 Writer fallback 鏈。
- 僅在 Codex CLI primary 與 Tier-2 fallback 皆耗盡後由 Layer 1 授權呼叫，只發布 `independent-review/fallback`。
- **Scratch**：使用 `<WORKTREE_ROOT>/tmp/opencode/<ISSUE_ID>/`（寫入前以 `git check-ignore -q` 驗證）。
- **MCP**：`mcp.servers`（Context7、CodeGraph）預設 `disabled: true`。
- Layer 1 可按任務授權單一 MCP，明確 Scope／用途／Budget，完成後依 Native Lifecycle 停用。
