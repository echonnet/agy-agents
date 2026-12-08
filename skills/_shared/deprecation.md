# Skill 退役與別名政策

只加不減會令 catalog 膨脹、觸發互相競爭。本目錄的規則：

## 狀態

| Status | 意思 | 能否被模型載入 |
|---|---|---|
| `active` | 現行 skill | 可以 |
| `legacy` | 只保留一行 alias，指向替代品 | 可以（alias 內容極短） |
| `retired` | 目錄已刪除，只留在 `inventory.md` 的退役表 | 不可以 |

## 退役流程

1. 在 `inventory.md` 的「退役與合併」表登記：舊名、處置、替代品、日期。
2. 明確退役且現行引用已核對者直接刪除；不確定時保留短 alias。
3. 保留 Git 歷史及退役記錄；不得留下失效活躍引用。
4. 更新所有 active 引用（`grep -rn '\`<old>\`' skills rules`）。
5. 執行 `python3 ~/.agents/scripts/skill-inventory-lint.py`，必須 0 FAIL。

## 合併流程

1. 先確認兩個 skill 的觸發語重疊（用 `scripts/skill-trigger-test.sh`）。
2. 以較窄、較常用者為宿主，把另一份的獨有步驟併入，不整份貼上。
3. 舊名降為 alias 一個週期，或直接列入退役表（若 alias 只會製造雙重載入）。
4. 更新 `inventory.md`。

## 新增門檻

新增 skill 必須附：

- 要解決的重複錯誤，附次數與 session 證據
- 要刪／併哪個舊 skill（沒有就明寫「無，理由如下」）
- 3 個正例＋3 個反例觸發測試（`evals.json`）
- owner 與 last verified

四項缺一，不得新增。

## 禁止

- 禁止只改 `description` 就當成新 skill。
- 禁止用 `disable-model-invocation` 當唯一防護；harness 未必支援。
- 禁止新增自訂 Guard、Shell Parser 或 Plugin；原生工具、OpenCode Permission、GitHub Branch Protection 及既有本機 Git hooks 已負責的責任交還原生工具。
