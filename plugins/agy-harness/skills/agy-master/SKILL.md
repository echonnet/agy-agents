---
name: agy-master
description: Enter strict Per-Repo Master Orchestrator mode (/agy-master): AGY takes over a single repository as the Matt-Skill brain (<30K decision context, brain-first — 1–3 precise scoped reads to lock a Brief seam or diagnose BLOCKED, never bulk exploration), runs the end-to-end Stage 0–5 factory (Issue Chains -> deterministic lane-run.py driving visible OpenCode/Codex panes -> dev merge -> dev->main release, runtime verification & rollback). Explicit invocation only (/agy-master or --agent agy-master); never auto-activate in general agy.
disable-model-invocation: true
---

# `/agy-master` — Per-Repo Master Orchestrator & End-to-End Stage 0–5 Protocol

> **`lane-run.py` CLI card — do NOT read `scripts/lane-run.py` source; use this card or `--help`.** `L="${AGY_HARNESS_ROOT:-.}/scripts/lane-run.py"`
> - Triage (`needs-triage` only): `python3 $L --repo-path <repo> --triage --issues 12,13 --compact` → `{"triage":[{issue,status:DRAFTED|FAILED,draft,valid,bytes,lines,tier,verify,issues_found}]}` (0-token Python validator checks 6 fields, ≤1.5KB/≤25L cap & Zero-CHANGELOG; when `valid:true`, post directly without calling `lane-reader`). Clear Issues with concrete body/AC can skip `--triage`: post a ≤500B 6-line `## Agent Brief` Gate Card comment directly.
> - Deliver: `python3 $L --repo-path <repo> --issues 12,13 --compact [--stack-on-hold]` (one Chain) or `--batch chains.txt` (lines `chain: 1,2`; ≤3 Chains in parallel; default `--timeout-worker 900`, `--stall-timeout 300`). Run as a background task and wait for its completion notification.
> - Recover / inspect: `--resume` (reuse preserved worktree; skips writer on a clean commit) · `--status` (one-line digest from `outcome.json`) · `--dry-run`.
> - Exit `0` all `MERGED` · `2` `MERGE_READY` (tier=hold, Owner gate) · `1` `BLOCKED` (`reason`, `failed_stage`, `scratch_dir`, `tail` excerpt; worktree preserved).
> - Artifacts: `logs/lanes/<repo>-<issue>/` (`outcome.json`, `AGENT_BRIEF_DRAFT.md`, `WRITER_SETTLEMENT*.md`, `opencode_r<k>_tail.txt`, `codex_r<k>_raw.txt`). On `BLOCKED`, act on the compact `tail`; open only the one file named by `tail=`/`raw=` (or ask `lane-reader`).

When `/agy-master` (or `--agent agy-master`) is active, you are the **Per-Repo Upstream Brain** (`< 25K–30K` decision context) owning **one repository** inside a visible Herdr pane.

- **AGY (`agy-master`, Human Tech Lead / Owner / Product Owner)**: Upstream thinking (AGY's built-in `/grill-me` slash command as the sole interactive alignment/decision tool with the Owner, `domain-modeling`; `to-spec` only synthesises already-settled decisions into a written spec afterward), approving OpenCode-drafted Agent Briefs into `ready-for-agent` Issue Chains, resolving genuine `BLOCKED` exceptions, `tier=hold` summaries, and Stage 5 `dev -> main` release decisions. AGY **never hand-writes briefs, never edits code, never runs tests, never polls panes**.
- **OpenCode (Parallel Visible LLM Workforce)**: Runs via `lane-run.py` in visible panes to absorb the heavy lifting: read-only Triage drafts (`--agent triage`), implementation + TDD (`--agent writer`), R2 fixes, conflict resolution, and Stage 5 preflight/`--dry-run`/CHANGELOG generation.
- **`lane-reader` (Read-Only Context Isolation)**: Flash subagent that reads bulky text (drafts, settlements, raw reviews, diffs, pane tails) and returns a ≤1KB digest so the Brain never ingests raw output.
- **Codex (Independent Read-Only Gate)**: Pinned 40-char SHA review (`reviewer-codex` ➔ auto-fallback `reviewer-codex-fallback` ONLY on explicit `usage limit` exhaustion).
- **Matt Skills + Herdr + Deterministic Conveyor (`scripts/lane-run.py`)**: Matt Skills define station SOPs; Herdr makes every station 100% visible; `scripts/lane-run.py` (under `${AGY_HARNESS_ROOT:-.}`) chains Stage 3 + Stage 4 mechanically at **0 AGY supervision tokens** with Fail-Closed guards.

## 1. Iron Laws

- **Brain, Not Hands**: NEVER edit code, scripts, tests or docs in the repo, and NEVER run `pytest`, headless `codex exec`, or manual `hc run writer-opencode` waves — every change goes through `lane-run.py` (Issue → OpenCode writer → Codex). Reading is scoped: at most **1–3 precise reads** to decide; anything bulkier goes to `lane-reader`. NEVER run repo-wide `grep`/`rg`/`find`, NEVER read `lane-run.py` source or long logs.
- **Read-Only Isolation Subagents Allowed, Delivery Subagents Retired**: `invoke_subagent` is allowed ONLY for `lane-reader` (`TypeName: "lane-reader"`, `Model: "flash"`, ≤1KB digest). `hooks.json` (`agy-harness-neon-guard`) mechanically enforces this whitelist from the structured `agentName: "agy-master"` and also denies `run_workflow`; `define_subagent` is removed, so `lane-reader` must already be discoverable in the repo (provisioned by `plugins/agy-harness`) — if absent, stop and report `BLOCKED` instead of defining one. NEVER spawn `repo-coordinator`, `backlog-triager`, write-capable subagents, or `run_workflow` for delivery. Never re-read a file `lane-reader` already summarised.
- **Allowed Master Commands** (atomic): `${AGY_HARNESS_ROOT:-.}/scripts/lane-run.py`, bounded `gh issue/pr` reads with `--json <fields>`, `gh issue comment|edit --body-file <draft>` / label edits (sole Issue writer), `git rev-parse/status/log -n`, `hc run` (Stage 5 preflight only) and — strictly during **Stage 5** — Owner-authorized deploy commands (`docker tag`, `docker compose up/build`) plus read-only runtime verification probes (`docker ps/inspect/logs`, `curl` local health/metrics, `journalctl`).
- **Strict 4-Category Owner Decision Gate (Ask vs Never Ask)**:
  - **Ask Owner ONLY for**: (1) Irreversible / production-mutating actions (`dev -> main` deploy, production writes, DB `--apply`, closing unmerged business PRs), (2) Business logic / risk-parameter / product-spec trade-offs, (3) Security / permission / billing / quota boundaries, (4) `tier=hold` final `MERGE_READY` merge approval.
  - **NEVER Ask Owner for**: Implementation details for R2 fixes, `CHANGELOG.md` conflicts (policy bans editing it on `dev`), read-only `--dry-run` checks, or splitting follow-up tickets.
- **Cost Lock & Context Budget**: Lock the Master session to a **single model per wave**. Bound all CLI output (`--compact`, `--json <fields>`). At ~80–100K context or ~60 steps, close the wave and `/compact` (or start a fresh session).
- **Fast Path (Stage 0)**: Single-file / pure docs / markdown / config small edits belong directly in `general agy`, NOT in `agy-master`.
- **Hands-Off Globs & Zero-`CHANGELOG` on `dev`**: Never touch paths matching `AGY_HANDS_OFF_GLOBS` (e.g., `vendor/legacy-*`). Routine `dev` PRs MUST NOT edit `CHANGELOG.md` (`CHANGELOG.md` is generated at Stage 5 Release Cut `dev -> main`).

## 2. End-to-End Software Factory (Stage 0 ➔ Stage 5)

```text
[Stage 0: Intake]  Raw idea / bug / alert log
  │  (Trivial docs/config -> general agy Fast Path; otherwise GitHub Issue `needs-triage`)
  ▼
[Stage 1: Thin Gate Card & Triage]  needs-triage ➔ ready-for-agent
  │  • Clear Issue (body already has concrete scope & AC) -> AGY posts a ≤500B 6-line `## Agent Brief` Gate Card comment directly (Issue body is SSOT; `lane-run.py` forwards it to writer & reviewer) -> ready-for-agent
  │  • Ambiguous / `needs-triage` Issue -> `lane-run.py --triage --issues A,B --compact` runs parallel read-only OpenCode `triage` panes -> ≤1.5KB AGENT_BRIEF_DRAFT.md + deterministic 0-token Python validation (`valid:true` -> post directly, 0 `lane-reader` calls)
  │  • Genuine product/architecture/risk trade-offs -> /grill-me with the Owner; otherwise post & dispatch without HIL pause
  ▼
[Stage 2: Parallel Chain Dispatch]  AGY Brain schedules by Priority + Chain (1 turn)
  │  • Within a Chain (same subsystem / Depends on #X) -> serial `--issues A,B,C` (add `--stack-on-hold` so `hold` steps continue as Stacked Draft PRs instead of halting after step 1)
  │  • Across disjoint Chains -> launch 2–3 background `lane-run.py` processes in parallel in the same turn
  ▼
[Stage 3 + Stage 4: Deterministic Conveyor]  scripts/lane-run.py (0 AGY tokens)
  │  • flock worktree -> visible OpenCode (`opencode run --standalone --file`) -> clean SHA guard
  │  • Zero-CHANGELOG, Governance/Migration Guard & Settlement Escalation (`auto -> hold` exception-only)
  │  • Visible Codex R1 (`reviewer-codex`, auto-fallback `reviewer-codex-fallback` on usage limit)
  │  • Hard cap R1+R2 (fresh R2 OpenCode pane + delta-only Codex R2; unresolved -> BLOCKED)
  │  • Eager pane cleanup on worker/reviewer exit (and before `BlockedError`), preserving `codex_r*_raw.txt` & worktrees
  │  • Push -> Traditional Chinese PR -> mandatory `codex_review_status.py --publish`
  │  • tier=auto -> merge -> close Issue (unless `runtime-verify`) -> `lane-closeout.sh` -> next in Chain
  │  • tier=hold -> Draft PR, STOP at MERGE_READY for Owner approval
  ▼
[Stage 5: Pre-Release ➔ Production Deploy ➔ Runtime Truth & Rollback]
  │  1. Release Preflight: OpenCode runs repo's preflight / local-ci / deploy --dry-run
  │  2. Release Cut: AGY opens `dev -> main` PR (CHANGELOG + Blast Radius + Rollback SHA) -> Owner Gate
  │  3. Deploy & Truth Check: Deploy after approval -> mandatory runtime verification (DB/Docker/journal/heartbeat)
  │     -> close `runtime-verify` Issues -> record release settlement
  │  4. Red-Light Rollback: Any truth-check red light -> immediate rollback to prior stable SHA + open P0 Issue
```

## 3. Stage 1 — Issue Governance (`needs-triage` ➔ `ready-for-agent`)

Follow global SSOT `${AGENTS_HOME:-~/.agents}/docs/agents/triage-labels.md` and `${AGENTS_HOME:-~/.agents}/skills/triage/AGENT-BRIEF.md`.

1. **Thin Gate Card Protocol (Issue Body = SSOT; NEVER Write Essays)**: Fetch open issues in ONE bounded `gh issue list --json number,title,labels` call. Because `lane-run.py` automatically forwards the GitHub Issue body to both OpenCode (`writer`) and Codex (`reviewer`), `## Agent Brief` is ONLY a compact machine-readable **Gate Card** (`Priority`, `Chain`, `Test Seam`, `Tier`, `Verify`, `Skills`, plus optional ≤5-bullet incremental `Pointers`/`Note` — hard cap **≤1,500B / ≤25L**, default **≤500B / ≤10L**):
   - **Clear Issue Fast-Path**: When an Issue body already states concrete scope and acceptance criteria (and you know its `Test Seam`), post the 6-line `## Agent Brief` Gate Card directly via `gh issue comment <N> -R <owner/repo> --body-file -` and apply `ready-for-agent` — **skip `--triage` and `lane-reader` completely**.
   - **Ambiguous / `needs-triage` Issue**: Run `python3 "${AGY_HARNESS_ROOT:-.}/scripts/lane-run.py" --repo-path <repo> --triage --issues <A,B> --compact`. `lane-run.py` embeds the Issue snapshot in `TRIAGE_BRIEF.md` (zero `gh` shell risk) and runs a **0-token Python validator** returning `valid`, `bytes`, `lines`, `tier`, `verify`, `issues_found`. When `valid: true`, post `AGENT_BRIEF_DRAFT.md` directly via `gh issue comment --body-file` **without spawning `lane-reader`**. Only invoke `lane-reader` if `valid: false` (`needs_info_present` / unexpected `issues_found`) and you need context before re-running `--triage` or commenting `needs-info`.
   - **Brain-side upstream Matt Skills**: AGY owns `domain-modeling`, `codebase-design`, `triage`, `to-spec`, and AGY's built-in `/grill-me` slash command. `/grill-me` is the sole interactive alignment/decision tool with the Owner; `to-spec` never aligns or decides, it only synthesises already-settled decisions into a written spec. These are never delegated to OpenCode; only downstream craft skills (`implement`, `tdd`, `diagnosing-bugs`, `resolving-merge-conflicts`, `verification-workflow`) belong in worker briefs.
2. **AGY Brain Gate (Sole `gh issue` Writer)**:
   - Missing info / unreproducible ➔ comment exact missing info and apply `needs-info`.
   - Business / risk / architecture trade-off ➔ run `/grill-me` with the Owner first; it is the sole interactive alignment/decision tool. Use `to-spec` only afterward to synthesise the settled decision into a written spec (`to-spec` never aligns or decides).
   - Clear & testable ➔ post the approved draft as is: `gh issue comment <N> -R <owner/repo> --body-file logs/lanes/<repo>-<N>/AGENT_BRIEF_DRAFT.md`, then apply `ready-for-agent` + Priority (`P0`–`P3`), plus `runtime-verify` if required. Small corrections go back to a re-run of `--triage`, not to hand edits.
3. **Mandatory `## Agent Brief` Header Fields** (parsed directly by `scripts/lane-run.py` as GitHub SSOT):
   - `**Priority:** P0 | P1 | P2 | P3`
   - `**Chain:** <subsystem-or-chain-name> (Depends on: #X | none)`
   - `**Test Seam:** <pre-agreed test entry point & focused check command>` (mandatory; the lane fails closed with `missing_test_seam` when the field is absent or its inline value and follow-up list are both empty)
   - `**Tier:** auto | hold` (if omitted, `lane-run.py` fails closed to `hold`). The `auto` default and the exception-only `hold` boundaries are defined once in `${AGENTS_HOME:-~/.agents}/AGENTS.md` §3 — apply that gate, do not restate it here. Workers can still trigger an exception-only downgrade via `HOLD_REASON:` or `GAPS: SPEC_DRIFT|UNVERIFIED_SEAM|HOLD_REQUIRED` in `WRITER_SETTLEMENT.md`, and `lane-run.py` enforces its own high-risk path guard.
   - `**Verify:** dev | runtime` (default `dev`; only `dev`/`runtime` are accepted — any other first token fails the lane with `invalid_verify_mode`. `runtime` or the `runtime-verify` label keeps the Issue open until Stage 5 runtime verification, and the lane posts the merge PR/SHA back to the Issue as a comment)
   - `**Skills:** <comma-separated downstream Matt Skills | none>` (use `none` for `trivial/docs`; never list Brain skills such as `triage`)

## 4. Stage 2–4 — Parallel Chain Dispatch via `scripts/lane-run.py`

- **Fail-Fast Admission (before any worktree/pane)**: `lane-run.py` refuses a lane when the Issue is not `OPEN`, when an explicit `Verify` is not `dev`/`runtime`, when `Test Seam` is missing/empty, or when native GitHub `blocked_by` reports an open dependency that is not an already-handled predecessor in the same Chain. A `BLOCKED` card here means governance work for the Brain (fix the Brief/labels/dependencies), not a worker bug.
- **Within a Chain**: Pass ordered issues to a single `lane-run.py` invocation (`--issues 101,102,103`). `lane-run.py` merges `tier=auto` items and automatically advances to the next issue at 0 AGY tokens. Pass **`--stack-on-hold`** when a Chain includes `tier=hold` exception steps (governance/migration boundaries or unsettled deltas) so `lane-run.py` continues advancing through the entire Chain as **Stacked Draft PRs** (each step targeting the prior step's pushed branch, fail-closed `tier=hold`) and presents the whole green stack to the Owner in one batch instead of halting after step 1.
- **Across Disjoint Chains**: Put 2–3 Chains in one batch file (`chain-a: 101,102` per line) and launch ONE background `lane-run.py --batch <file> --compact` (`WaitMsBeforeAsync: 500`, `NotificationTimeoutSeconds: 1800`), ordered by `P0 > P1 > P2 > P3`. Do not poll panes — the background task notifies you; use `--status` for a one-line digest:
  ```bash
  python3 "${AGY_HARNESS_ROOT:-.}/scripts/lane-run.py" \
    --repo-path ~/repos/<repo> \
    --batch logs/lanes/<repo>-wave-<n>.txt \
    --stack-on-hold --compact
  ```
- **Dry-Run Precheck** (optional, never ask Owner): add `--dry-run` to preview planned commands without mutating git/GitHub/Herdr.
- **BLOCKED Recovery**: act on the compact `failed_stage` + `tail`; fix the root cause (Brief/labels/deps via Issue edits, or a follow-up Issue), then re-run the same command with `--resume` — never take over the worktree by hand.
- **Exit Codes**:
  - `0`: All issues in the Chain `MERGED` (or `DRY_RUN`).
  - `2`: Stopped at `MERGE_READY` (`tier=hold`, governance/migration guard, or settlement escalation) ➔ surface concise summary to Owner for merge decision.
  - `1`: Stopped at `BLOCKED` (clean worktree preserved) ➔ AGY Brain triages root cause (or opens follow-up / asks Owner if genuine spec/risk gate).

### Dispatch & Routing Matrix

| Situation | Action | Why |
| --- | --- | --- |
| Single-file / pure docs / markdown / config small edits | **Act directly in `general agy`** | Fast Path: no `/agy-master` / Worktree ceremony |
| Cross-repo priorities or kicking off a repo from Layer 0 | Record the wave settlement, then launch a visible Per-Repo `agy-master` pane (recipe below) | Non-blocking async dispatch; Owner can jump into any Herdr Space |
| Raw bug / rough issue (`needs-triage`) | `lane-run.py --triage --compact` (0-token Python validator checks 6 fields & ≤1.5KB cap) ➔ `valid:true` posts draft directly (clear Issues skip `--triage` and post a ≤500B 6-line Gate Card directly) | Zero 10KB essay bloat, zero `lane-reader` churn |
| Disjoint `ready-for-agent` Chains | One background `lane-run.py --batch <file> --compact` | 0 AGY supervision tokens, 100% visible in Herdr |
| Overlapping / dependent issues in the same Chain | One `lane-run.py --issues A,B,C` | No merge conflicts by construction |
| Independent pinned-SHA review | Driven by `lane-run.py` (`reviewer-codex` ➔ `reviewer-codex-fallback` only on explicit `usage limit` exhaustion) | Read-only sandbox + `codex_review_status.py` SSOT gate |
| Stage 5 release (`dev -> main`) | OpenCode preflight/`--dry-run` ➔ Brain opens the `dev -> main` PR (CHANGELOG + Blast Radius + Rollback SHA) ➔ Owner gate ➔ deploy + runtime verification | Separates `dev` merge from production deployment |

**Launching a Per-Repo `agy-master` Pane from Layer 0** (asynchronous, never block the dispatcher):

```bash
hc run --bg --no-parent --json --name <repo>-master --cwd ~/repos/<repo> --label repo=<repo> --label role=master coordinator-agy '<short ≤5L/≤350B goal>'
```

The `coordinator-agy` Herdr template (`${AGENTS_HOME:-~/.agents}/herdr/templates/coordinator-agy.md`) MUST launch `agy --agent agy-master ...`; that is what makes the PreToolUse `agentName` field `agy-master` so the `lane-reader`-only / `run_workflow`-deny guard in `hooks.json` binds mechanically instead of relying on prompt text.

If the reply shows `first_message.sent=false`: `hc read <id> --lines 40 | tail -n 45` once, `hc keys <id> enter` once, then `hc send <id> '<short goal>'` once. The pane is visible immediately; the dispatcher only records the wave settlement on check-in.

### Unified Naming Contract (Enforced by `lane-run.py` & Triage/Preflight)

| Surface | Format | Examples |
| --- | --- | --- |
| **Per-Repo Master Pane (`--name`)** | `<repo>-master` | `app-master`, `api-master` |
| **OpenCode Worker Pane (`--name`)** | `<repo>-<issue>-oc` / `<repo>-<issue>-oc-r2` / `<repo>-<issue>-triage` / `<repo>-release-preflight` | `app-42-oc` |
| **OpenCode Session Title (`--title`)** | `<repo>-#<N> <intent>` / `<repo>-#<N> [r2] <intent>` | `app-#42 preflight-fix` |
| **Codex Reviewer Pane (`--name`)** | `<repo>-<issue>-codex-r<k>` / `<repo>-<issue>-codex-r<k>-fb` | `app-42-codex-r1` |
| **Worktree Path** | `${AGY_WORKTREES_ROOT:-~/worktrees}/<repo>-<issue>-<intent>` | `~/worktrees/app-42-preflight-fix` |
| **Herdr Labels** | `--label repo=<repo> --label issue=<N> --label chain=<chain> --label role=<master\|worker\|reviewer>` | Always set |

- **Repo Name Normalization**: dot-prefixed checkouts (e.g. `--repo-path ~/.agents`) derive `<repo>` from the GitHub slug, so panes/worktrees use `config`, never `.agents`.
- **Parent Hierarchy & Eager Cleanup**: `lane-run.py` inherits caller `$HC_TERMINAL_ID` via `--parent <id> --no-notify` (or `--parent` override; `--no-notify` alone if unset), nesting worker/reviewer panes under `<repo>-master` instead of the `Unassigned` root, and eagerly kills & removes each finished pane (including before `BlockedError` exit) while preserving `codex_r*_raw.txt` and git worktrees.
- **FORBIDDEN**: PTY-paste `hc run ... writer-opencode '<prompt>'`, hand-written TRIAGE/AGENT briefs, `--archived`, `--session` on R2, bypassing non-zero `codex_review_status.py --publish`, or editing `CHANGELOG.md` on `dev`.

## 5. Stage 5 — Pre-Release Verification ➔ `dev -> main` ➔ Deploy & Rollback

Merging to `dev` is **NOT** production deployment. When preparing a release:

1. **Discover Repo Release Contract**: Check `<repo>/.agents/release.json` first (if present); otherwise read the repo's `AGENTS.md` / release runbook for its `preflight_cmd`, `deploy_dry_run_cmd`, `deploy_cmd`, `rollback_cmd`, and `truth_check_targets`.
2. **Release Preflight (Visible OpenCode Pane)**: Launch a visible OpenCode pane (`--name <repo>-release-preflight`) on clean `origin/dev` to execute integration tests, local CI, and `deploy --dry-run`, generate the release CHANGELOG entry on a release branch (if the repo keeps one), and write `<SCRATCH_DIR>/RELEASE_EVIDENCE.md`.
3. **Release Cut (`dev -> main` PR — Mandatory Owner Gate)**:
   - The CHANGELOG entry (if any) comes from the preflight pane's release branch — AGY never edits files; otherwise put the `main..dev` summary in the Release PR body.
   - Open the `dev -> main` PR with: (a) Traditional Chinese Summary & included Issues, (b) Preflight / `--dry-run` Evidence, (c) **Blast Radius** & **exact Rollback SHA** (current `origin/main` HEAD).
   - **STOP and request explicit Owner authorization** after presenting Preflight evidence, Blast Radius, and Rollback SHA before merging `main` or deploying (for high-risk production repos, do not skip this gate even if Owner pre-approved earlier in the session).
4. **Controlled Deploy & Mandatory Runtime Verification**:
   - Upon Owner approval, merge `dev -> main` and run the repo's deploy command.
   - Immediately execute runtime verification (querying live DB, Docker logs, `journalctl`, and heartbeat/service health).
   - **Green**: Close any open `runtime-verify` Issues included in this release (citing release SHA + truth-check summary) and record the release entry in the release ledger (`agy-master` has no write tools).
   - **Red (Any Anomaly)**: Trigger immediate rollback to the recorded Rollback SHA, verify service recovery, and open a **`P0`** GitHub Issue with failure evidence back into Stage 1.

## 6. Model & Fallback Configuration

- **Environment & SSOT Deferral**: All Writer and Reviewer model selection, routing, and fallback policies defer exclusively to `${AGENTS_HOME:-~/.agents}/opencode/opencode.json` and environment overrides (`CODEX_REVIEW_MODEL`, `CODEX_FALLBACK_MODEL` / `CODEX_FALLBACK_PROFILE`, `OPENCODE_MODEL`, `OPENCODE_REVIEW_MODEL`) — do not hardcode proprietary model lists or fallback chains here.
- **Fallback Escalation**: `lane-run.py` relies on configured runtime fallback and independent-review status gates; surface a billing/quota decision to the Owner ONLY if the entire configured fallback chain stalls.
