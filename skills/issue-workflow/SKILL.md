---
name: issue-workflow
description: "Deliver an authorized Issue under VNext 3.0 tiered dev gate (tier=auto auto-merges; tier=hold stops at MERGE_READY). Reuse a suitable Issue; refine in Layer 1 only when needed. Do NOT use for direct implementation, review-only, triage or spec-only planning."
metadata:
  owner: "Harness Maintainer"
  last_verified: "2026-12-05"
---

# Issue Workflow (VNext 3.0)

Own one authorized delivery Issue under the Three-Layer Model (`AGENTS.md`): **Layer 1 Coordinators** (`Antigravity` / `agy-master`) → **Layer 2 Zero-ASK OpenCode Writer** (`writer` + `explore`) → **Layer 3 Pinned-SHA Read-Only Reviewer Chain** (`Codex CLI` primary -> `Codex CLI` fallback -> `OpenCode` `reviewer`). This is one consistent Issue lifecycle, not a choice between orchestration modes.

## 1. Select the delivery Issue (Layer 1)

- If the user supplies an Issue reference, inspect that exact item first. Resolve a bare number using the repository's tracker convention (`docs/agents/issue-tracker.md`); if it is a PR, identify its linked Issue and actual delivery state.
- Without an explicit reference, search only for Issues relevant to the requested outcome. Do not inventory the whole backlog for one task.
- Reuse an Issue when its accepted objective and scope match the requested outcome, acceptance is testable, and material dependencies and risk constraints are understood. A label or absent assignee does not prove that an Issue is suitable or unowned.
- **Conditional bounded refinement (Layer 1 only):** `opencode/agents/issue-refiner.md` is retired in VNext 3.0 so Layer 2 OpenCode retains zero `gh issue*` write authority. Perform bounded Issue refinement directly in Layer 1 **only when no suitable existing Issue exists** or the closest candidate materially lacks executable scope/acceptance, following `docs/agents/issue-tracker.md` and `skills/triage/AGENT-BRIEF.md`. Preserve accepted intent; do not invent product decisions.
- If refinement exposes a material decision the user has not made, ask that specific question. Use `to-spec` only when the scope genuinely requires further product decisions; decomposition goes through `triage` / smaller tickets, not another delivery lifecycle.
- If the user asks only to prepare/refine an Issue, stop at the accepted agent-ready Issue. Otherwise continue to delivery.

## 2. Reconcile ownership and checkout (Layer 1)

Before dispatch, reconcile the Issue's active Owner, `hc` Root and child terminals, Worktree, branch, commit, PR, review findings and verification.

- Continue a valid active Owner. Reuse its Worktree, branch, PR, candidate and valid evidence; do not create a competing Owner or Writer. Treat any live lane owned by another Layer 1 Peer as read-only unless explicitly handed over.
- **1 Issue = 1 Active Coordinator Owner = at most 1 Active Writer = 1 Worktree = 1 Herdr Space = 1 feature branch = 1 PR.**
- A timed-out, idle or apparently finished Writer is not reusable until native `hc` process exit / OpenCode session settlement and Git side effects establish its actual state. Never duplicate an uncertain dispatch.
- One invocation owns one Issue. A request covering multiple Issues is not a Batch workflow: run this same contract as separate per-Issue invocations, serially by default. Parallel work is permitted only where each Issue has a distinct Owner, Worktree, Herdr Space, branch and PR, with no conflicting writes or unmet dependencies.
- If an outcome cannot be represented as one coherent, independently verifiable Issue/PR, clarify or refine the delivery boundary before implementation. Do not invent a shared Integration Branch, multi-Issue PR or Merger Worker.
- **Same-file fragment consolidation:** overlapping fragment tickets that touch the same file are consolidated into one delivery lane and linked with `Refs #A, #B` (not parallel Writers editing one file). Consolidate only when they share a file and a coherent scope; otherwise keep separate per-Issue lanes.

## 3. Implement the accepted Issue (Layer 2 Zero-ASK OpenCode Writer)

Layer 1 Coordinators dispatch one external Zero-ASK OpenCode Writer (`templates/writer-opencode.md`, `--agent writer`) via native `hc` inside the assigned Worktree (`--cwd == WORKTREE_ROOT`).

- Layer 1 provisions or reuses the Worktree, feature branch, and Herdr Space (`1 Git Worktree = 1 Herdr Space`). The Writer never creates, moves or deletes Worktrees/branches or changes another checkout.
- The Writer implements the accepted scope, uses TDD where appropriate (`implement` contract), runs focused regression and applicable checks, inspects `git diff` and `git status`, and commits locally to the assigned branch.
- Inside OpenCode, `writer` may invoke only its allowed native subagents (`explore`) within the same Worktree; OpenCode owns internal child session settlement without creating separate HC Child IDs.
- **Zero-ASK & zero publication authority:** `question` tool is disabled, `--auto` is prohibited, and the Writer has zero `git push`, `gh pr*`, `gh issue*`, merge, deploy or Issue-closure authority.
- Never run concurrent product Writers in the same Worktree. Layer 1 may inspect the checkout while the Writer is active, but must not write concurrently. Any Layer 1-side correction requires verified Writer settlement first.

## 4. Layer 1 Integration and PR publication

The assigned Layer 1 Peer Coordinator is the sole Integrator and Publisher for the Issue.

1. Wait for Writer completion via native `hc wait` (never timer/sleep polling) and confirm HC process exit, OpenCode session settlement, and Git side effects.
2. Verify the committed HEAD belongs to the assigned Issue branch, is based on the approved repository target (`dev` unless repository rules specify otherwise), and contains only the accepted scope. Reconcile dirty/untracked changes; preserve any uncertain or unique work.
3. Run or reuse risk-based verification against the actual committed candidate (`verification-workflow`). Evidence must match the candidate, dependencies, configuration and environment.
4. Accept the exact Writer commit on the assigned Issue branch. There is no second Integration Branch, cross-Worker cherry-pick stage, shared checkout or Merger Subagent.
5. If a correction is required, dispatch the follow-up fix to the same Issue lane only after the previous Writer has settled and no active Writer remains, reusing the same Issue, Worktree and branch. Follow `opencode/opencode.json` (and optional `OPENCODE_MODEL`) for Writer model fallback (401/auth, permission denial, coding/review failures and exhausted fallback chains fail closed).
6. Layer 1 alone performs authorized non-force `git push` and creates or updates the single Draft PR bound to the Issue and verified target branch. Reconcile an existing PR before creating one; never duplicate it. Link with `Refs #<issue>` and post the PR URL on the Issue once if missing (`docs/agents/issue-tracker.md`).
7. Compose PR Body content in memory and pass it directly through stdin (`gh pr create --body-file -` or `gh pr edit <number> --body-file -`). Do not create a PR Body file for ordinary publication; if multi-step editing genuinely requires one, use `<WORKTREE_ROOT>/tmp/opencode/<ISSUE_ID>/pr-body.md` after verifying `git check-ignore -q`.

If a Coordinator stops progressing, reconcile the actual HC Root/Child processes, pending input, and Git/PR state before resuming or handing off. Prefer preserving the existing Worktree, branch, commit and PR; never start a competing Owner.

## 5. Independent Review and verification (Layer 3)

- Select tests and checks by actual diff, dependencies, configuration, runtime and risk (`verification-workflow`). Reuse valid same-candidate evidence; do not run unrelated full suites.
- **Local-First Review is the default/preferred path:** run the Pinned-SHA Review on the LOCAL committed SHA BEFORE any `git push` / `gh pr create`, then push and open the PR only after `APPROVE`. This avoids 2x–3x push and `gh pr edit` churn; a PR-head review is a fallback only when local review cannot be done.
- Every substantive product PR receives an independent, read-only Pinned-SHA Review bound to the actual PR head SHA, base and target (`templates/reviewer-codex.md`). A Writer self-check or advisory subagent result is not an independent Review.
- The Review must assess correctness, accepted scope, regression impact and sufficiency of verification (separate Standards and Spec verdicts). Record the actual verdict and 40-char reviewed SHA.
- If a fix changes the PR head, review the new candidate or a verified substantive delta covering every changed part. A stale SHA cannot qualify the current PR.
- `codex/independent-review` Commit Status follows `scripts/codex_review_status.py`. Verify Codex identity/model, read-only execution, native settlement, exact reviewed SHA and current PR head before publishing. A successful `POST .../statuses/<SHA>` returns HTTP 201 whose response JSON `.state` and `.context` match the posted values, which verifies publication without a redundant `GET .../status`; a `GET` dedupe read is only for retry/recovery. Stale SHA never receives `success`; the same SHA/context/state is not republished; a clean APPROVE needs no extra PR comment.
- When, and only when, a settled primary Codex review attempt (`CODEX_REVIEW_MODEL`) is classified as plan `usage limit` exhaustion (not auth, permission, timeout, network or unknown), Layer 1 may use the authorized Layer 3 fallback chain: Tier-2 `Codex CLI` fallback (`templates/reviewer-codex-fallback.md`, configured via `CODEX_FALLBACK_PROFILE` or `CODEX_FALLBACK_MODEL`, retaining OS-level `-s read-only` sandbox), then Tier-3 independent read-only `OpenCode` (`--agent reviewer`, optionally `--model "$OPENCODE_REVIEW_MODEL"`). Publish Commit Status exclusively via `scripts/codex_review_status.py --publish` (never hand-post `gh api .../statuses/`); fallback publishes only `independent-review/fallback`, never `codex/independent-review`, is scoped to the exact SHA, and requires recorded exhaustion evidence, unchanged checkout verification and explicit acknowledgement. A new head returns to the primary route first; exhausted fallback chains fail closed.
- Pure documentation and research follow their domain-specific acceptance; do not impose product-code Review/CI where it does not apply.
- Hosted CI is not created or triggered. Use repository-approved local checks and the existing risk-based policy.

## 6. MERGE_READY and Tiered `dev` Delivery Gate (`AGENTS.md` §3)

An Issue reaches **MERGE_READY** only when all applicable conditions are evidenced:

- The Issue scope and acceptance are accepted and satisfied.
- Exactly one active delivery lane is bound to the Issue: its Owner, Writer settlement, Worktree, branch and PR are reconciled.
- The committed candidate and PR head/target/base are verified and correspond.
- Required focused/integration/safety checks pass, with evidence tied to the actual candidate.
- Independent pinned-SHA Review is `APPROVE` (both Standards and Spec `APPROVE`, `UNRESOLVED_FINDINGS: 0`) for substantive product changes, via `codex/independent-review` or eligible `independent-review/fallback` with required evidence and acknowledgement.
- No unresolved dependency, dirty-state ambiguity, active competing Writer or other material blocker remains.

Once **MERGE_READY** is verified, apply the Tiered `dev` Gate in `AGENTS.md` §3:

- **Upstream-Settled `dev` (`tier=auto` — Default)**: Any Issue with an accepted `## Agent Brief` (decisions/trade-offs settled upstream via `/grill-me` / `to-spec` + verifiable `Test Seam`), including core application/service/infrastructure/Docker module changes targeting `dev`, bug fixes, behavior-preserving refactors, test additions/`[quarantine]` fixes, monitoring/dashboards/logs/scripts/docs/skills, Herdr mods, and templates -> Layer 1 **automatically** promotes the PR (`gh pr ready`), merges to `dev`, fast-forward syncs local `dev` (`CONFIG_ALLOW_PROTECTED_UPDATE=dev`), reconciles Issue closure per `docs/agents/issue-tracker.md` (closing the Issue via `gh issue close` when merge itself completes acceptance, or leaving `runtime-verify` Issues OPEN with merge SHA and remaining Stage 5 runtime/deploy action), and safely cleans up Worktree, local branch, `hc` child terminals and ephemeral Issue Space.
- **Exception-Only `dev` (`tier=hold`)**: Reserved strictly for (1) spec/direction drift from the accepted brief or unsafe production/live default parameter activation not isolated behind Stage 5/`main`/env, (2) missing or unverifiable pre-merge `Test Seam`, (3) destructive DB schema/migration changes, or (4) `~/.agents` (harness config) security, billing, permission, CI/workflow, or git-hook boundaries -> keep PR at `MERGE_READY` (`stage=merge_ready`, `tier=hold`) and stop for explicit Owner approval before promoting/merging/closing.
- **`main` / Production / Live Release**: Permanently require explicit separate Owner authorization; never infer deployment or production promotion from `dev` merge.

Continue until the applicable gate (`DELIVERED` for `tier=auto`, `MERGE_READY` for `tier=hold`) or a genuine external blocker prevents the next legal action. Do not stop prematurely at Issue selection, refinement, dispatch, commit or an intermediate Draft PR.

## 7. Routing boundaries

- `issue-workflow` is the single delivery-first entry for one Issue.
- Conditional Issue preparation/refinement is performed directly by Layer 1 (using `docs/agents/issue-tracker.md` and `skills/triage/AGENT-BRIEF.md`); `opencode/agents/issue-refiner.md` is retired.
- `implement` remains the lower-level single-Issue implementation contract for the Layer 2 Writer.
- `triage` remains broad backlog/PR queue triage.
- `to-spec` is a conditional planning tool, not an alternative delivery route; decomposition goes through `triage`/smaller Issues.
- No mandatory A–D stages, Batch route, Spec Ticket Graph route, shared Integration Branch, nested Coordinator or Merger Agent.
