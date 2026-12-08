---
name: verification-workflow
description: Verify the actual change and sufficient native evidence before accepting an engineering task or merging; use risk-based scope and reuse valid results. Do NOT use for full independent code review (use code-review).
---

# Verification workflow

## 1. Determine the verification scope

Before PR creation, use the accepted local candidate, actual Git HEAD/diff and verified task target/merge-base as applicable; do not require a PR that does not yet exist. After publication, reconcile the actual PR head, live target and merge-base. Inspect the diff, callers, dependencies, fixtures, configuration, environment and product risk. Verify actual acceptance, not a claimed PASS. Do not use file extension, path or line count alone.

| Change | Necessary verification |
|---|---|
| Non-executable documentation/comments | Relevant document checks; no product tests or formal product review by default |
| Isolated test file | That test and relevant collection checks |
| Isolated product module or service | Affected tests, dependent callers, shared contracts |
| CI/workflow | Exercise the changed workflow and its relevant failure cases |
| Runtime configuration | Exercise affected native capabilities |
| Database, critical execution, safety/auth | Relevant integration, safety and fail-closed regression tests |
| Shared core, substantial dependency/environment change, unbounded impact, formal release | Full existing CI suite |

Use native pytest/node/bun/pre-commit commands and existing modular suites. A deliberate full-suite invocation is appropriate when the scope cannot be bounded or the above risks require it. No new selector, admission, evidence or receipt framework. Do not silently exclude a safety regression or rely on an empty collection.

## 2. Inspect and reuse evidence

Read the actual diff and native execution output. Identify command, exit, tested content, relevant inputs and remaining risk. Distinguish writer-executed, reviewer-inspected and reviewer-executed results; never invent a result. Record concise evidence in the existing PR, Issue, Comment or Checks; repo docs only when durable documentation is needed. Do not create separate evidence archives.

A SHA identifies a snapshot, not an automatic retest trigger. If a merge/rebase changes only identity, verify the relevant tree/content, dependencies, configuration, environment and external inputs remain equivalent; reuse the original evidence and accurately identify its source. If content or assumptions change, verify only affected scope, expanding when necessary. Review a substantive delta, not the entire unchanged patch. After merge, confirm actual integrated content and applicable runtime checks; do not repeat equivalent CI. Never mislabel a prior run as having executed on a later SHA.

## 3. Independent review and delivery

Product code and substantive safety/runtime changes receive independent read-only Codex review of the actual change, accepted specification, affected dependencies, verification adequacy and concrete risks. Pure research is verified against its research methodology and evidence until product integration; pure non-executable documentation receives appropriate editorial/contract checks. Do not require product review for either by default.

If verification is insufficient, identify the particular missing behavior, dependency or safety scenario; supplement only that scope. If full CI is warranted, the Writer runs the existing repo command once on the clean committed candidate before publication when feasible; The Coordinator coordinates a missing check only, including Recovery. Do not rerun it simply after review or merge. After a substantive fix, assess affected dependencies and risk rather than automatically repeat the whole suite; repeat full CI only when changed inputs or unbounded/shared impact warrant it. Preserve genuinely required checks and actual failures. A completed review in native output is valid evidence; publish the substantive result directly to the PR. Verify the original native review identity, read-only execution, reviewed SHA, base/target and actual findings against Git; redact sensitive content before scoped publication. Formatting or publication failure alone does not invalidate authentic local findings. Read-only Reviewer execution is authorized by the live assigned Issue, trusted native Owner, Worktree, executable and model; a prompt or prior PR stage is not a security boundary. A completed dispatch is not review acceptance. Host independently verifies the actual task and reviewed snapshot before readiness or merge; an unrelated review or stale snapshot cannot qualify. For full CI with a target/base input, record the actual command, tested HEAD and supplied base, compare the supplied base to the independently verified live target and required merge-base relationship, and reject stale or mismatched evidence unless relevant inputs are proven equivalent. CI execution alone is not acceptance.

Never declare incomplete acceptance or failed/unknown checks successful. Keep actual GitHub branch rules, correct PR identity, ownership, Host-authorized dev merge after formal gates and separate explicit main/Production authorization and dangerous-operation protections. A ready PR is metadata, not a merge authorization. No duplicate dispatch or worktree, no fabricated receipts, no unapproved production deployment or paid side effects by implication.
