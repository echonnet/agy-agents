---
name: code-review
description: Review pinned branch/PR/commit diffs against Standards and Spec separately; use optional independent sub-agents for high-risk or disputed cases, Do NOT use for routine status updates or test-only verification.
---

## Role selection — local adaptation

This Skill is for independent review or an explicitly authorized standalone review, not the assigned Writer's direct self-check, commit recovery or review-fix. In issue-workflow, the Layer 1 Coordinator commissions the required pinned-SHA Codex read-only review; no custom native Reviewer Agent substitutes for that formal gate. The only authorized substitute is the recorded Codex usage-limit fallback chain, applied only after a settled primary Codex attempt is classified as plan `usage limit` exhaustion: Tier-2 `Codex CLI` fallback (`templates/reviewer-codex-fallback.md`, configured via `CODEX_FALLBACK_PROFILE` or `CODEX_FALLBACK_MODEL`, retaining OS-level `-s read-only` sandbox), then Tier-3 separate read-only OpenCode `reviewer` (`templates/reviewer-opencode.md`, optionally `--model "$OPENCODE_REVIEW_MODEL"`). Both publish only `independent-review/fallback` exclusively via `scripts/codex_review_status.py --publish`, never `codex/independent-review`, and require recorded exhaustion evidence; 401/auth, permission, timeout, network or unknown failures fail closed. The reviewer reports findings without editing, approving delivery on behalf of the Host, or dispatching another reviewer. The assigned Writer fixes actionable findings under the same Issue; verification-workflow governs evidence reuse.

Two-axis review of the diff between `HEAD` and a fixed point the user supplies:

- **Standards**: does the code conform to this repo's documented coding standards?
- **Spec**: does the code faithfully implement the originating issue / spec?

Default to **one bounded independent Reviewer** evaluating Standards and Spec as separate axes. In Coordinator-led work, Coordinator/Host may commission additional independent read-only coverage for concrete high-risk changes (state-mutating execution, billing/payments, security/permissions, data loss), disputed findings, or explicitly requested independent corroboration. A separately authorized standalone review may use independent subagents if its native environment and scope permit. Never rerun the same review merely for a different summary style.

The issue tracker should have been provided to you. If not, read the tracker/label mapping from `docs/agents/issue-tracker.md`. A read-only Reviewer that cannot access it and cannot ask (the `reviewer` agent denies `question`/`subagent`) records the missing mapping as `INCONCLUSIVE` rather than inventing labels or blocking interactively.

## Process

### 1. Pin the fixed point

Resolve the fixed point from the actual Task Contract or existing PR base (verify with `gh pr view --json baseRefName,headRefOid` when a PR exists); honor an explicitly supplied fixed point. **Never assume `origin/dev`**, nor silently choose `main`. If it cannot be established reliably, return `INCONCLUSIVE` and do not approve.

Capture the diff once: `git diff --unified=3 <fixed-point>...HEAD` (against the merge-base), and `git log <fixed-point>..HEAD --oneline`. Start with diff stat and changed paths; expand only relevant functions, callers and tests when needed. Do not dump broad context (for example --unified=80), recursive keyword matches, or previously read files without a concrete unanswered review question. Risk, not a token ceiling, determines necessary depth. Pin both the exact base SHA and the exact reviewed head SHA; check the current PR head if applicable. For the current delivery, distinguish the verified live target tip from the merge-base. Accept a trusted Host snapshot containing repo, PR, HEAD, target and base when the read-only sandbox cannot query GitHub; verify local Git identities against it. If neither live metadata nor a trusted snapshot is available, do not claim remote verification or APPROVE an unbound review. Record the actual source or failed command, never invent a network failure.

Record the exact head SHA:

```bash
base=$(git merge-base <fixed-point> HEAD)
head=$(git rev-parse HEAD)
echo "base=$base head=$head"
```

The review records the actual pinned head, base and target. If identity changes, reconcile the actual content and assumptions; review only substantive affected delta and reuse equivalent evidence. The Coordinator verifies actual PR publication; the reviewer does not self-approve.

Before going further, confirm the fixed point resolves (`git rev-parse <fixed-point>`) and the diff is non-empty. A bad ref or empty diff should fail here, not inside two parallel sub-agents.

### 2. Identify the spec source

Look for the originating spec, in this order:

1. Issue references in the commit messages (`#123`, `Closes #45`, GitLab `!67`, etc.), fetched via the workflow in the tracker doc.
2. A path the user passed as an argument.
3. A spec file under `docs/`, `specs/`, or `.scratch/` matching the branch name or feature.
4. If no spec file exists, use the authorized Issue / Task Acceptance as the Spec source. If neither a spec nor an explicit accepted task contract is available, Spec is **INCONCLUSIVE**, not implicitly APPROVE. The accepted Issue/Task acceptance should supply the exact excerpt and its source (issue URL or committed spec revision), not an informal Writer summary. If GitHub is unavailable, use the verified input excerpt; if missing, report the gap. Do not re-fetch or reread a verified excerpt solely for repetition.

### 3. Identify the standards sources

Locate standards filenames first using tracked paths and applicable AGENTS.md ancestry; read the applicable rules, not broad content searches across unrelated directories. When `CODING_STANDARDS.md` or `CONTRIBUTING.md` exists, it must be on the list.

On top of whatever the repo documents, the Standards axis always carries the **smell baseline** below: a fixed set of Fowler code smells (_Refactoring_, ch.3) that applies even when a repo documents nothing. Two rules bind it:

- **The repo overrides.** A documented repo standard always wins; where it endorses something the baseline would flag, suppress the smell.
- **Always a judgement call.** Each smell is a labelled heuristic ("possible Feature Envy"), never a hard violation. Like any standard here, skip anything tooling already enforces.

Each smell reads *what it is* → *how to fix*; match it against the diff:

- **Mysterious Name**: a function, variable, or type whose name doesn't reveal what it does or holds. → rename it; if no honest name comes, the design's murky.
- **Duplicated Code**: the same logic shape appears in more than one hunk or file in the change. → extract the shared shape, call it from both.
- **Feature Envy**: a method that reaches into another object's data more than its own. → move the method onto the data it envies.
- **Data Clumps**: the same few fields or params keep travelling together (a type wanting to be born). → bundle them into one type, pass that.
- **Primitive Obsession**: a primitive or string standing in for a domain concept that deserves its own type. → give the concept its own small type.
- **Repeated Switches**: the same `switch`/`if`-cascade on the same type recurs across the change. → replace with polymorphism, or one map both sites share.
- **Shotgun Surgery**: one logical change forces scattered edits across many files in the diff. → gather what changes together into one module.
- **Divergent Change**: one file or module is edited for several unrelated reasons. → split so each module changes for one reason.
- **Speculative Generality**: abstraction, parameters, or hooks added for needs the spec doesn't have. → delete it; inline back until a real need shows.
- **Message Chains**: long `a.b().c().d()` navigation the caller shouldn't depend on. → hide the walk behind one method on the first object.
- **Middle Man**: a class or function that mostly just delegates onward. → cut it, call the real target direct.
- **Refused Bequest**: a subclass that ignores or overrides most of what it inherits. → drop the inheritance, use composition.

### 4. Run the bounded two-axis review

Run Standards and Spec in **one** Reviewer by default; keep each verdict, citations, findings and uncertainty separate. For high-risk or disputed Coordinator-led cases, Coordinator/Host commissions and aggregates any additional independent reviewers; do not delegate from inside the assigned Codex reviewer. Only in a separately authorized standalone review may the reviewer use permitted independent subagents. Do not spawn sub-agents just because the skill was invoked. If independent execution is unavailable, report the limitation rather than claim two independent reviews occurred.

**Standards assignment (only when additional independent coverage is warranted)** should include:

- The full diff command and commit list.
- The list of standards-source files you found in step 3, **plus the smell baseline from step 3** pasted in full (the sub-agent has no other access to it).
- The brief: "Report, per file/hunk where relevant, (a) every place the diff violates a documented standard: cite the standard (file + the rule); and (b) any baseline smell you spot: name it and quote the hunk. Distinguish hard violations from judgement calls: documented-standard breaches can be hard, but baseline smells are always judgement calls, and a documented repo standard overrides the baseline. Skip anything tooling enforces. Under 400 words."

**Spec assignment (only when additional independent coverage is warranted)** should include:

- The diff command and commit list.
- The path or fetched contents of the spec.
- The brief: "Report: (a) requirements the spec asked for that are missing or partial; (b) behaviour in the diff that wasn't asked for (scope creep); (c) requirements that look implemented but where the implementation looks wrong. Quote the spec line for each finding. Under 400 words."

If the accepted Spec / Task Acceptance is missing, mark the Spec axis INCONCLUSIVE and block Review PASS.

### 5. Aggregate

Present Standards and Spec separately without hiding, merging, or reranking their findings. Every actionable finding names severity, file:line, concrete failing evidence or reproducible counterexample, and remediation. Keep **pre-existing/out-of-delta risks** visible and explicitly separate from this delta's verdict; do not declare a release safe because one patch was approved.

An overall product review requires both axes APPROVE with no blocking/major findings, completed independent native evidence and applicable PR publication. Review adequacy includes affected dependencies, risk and verification scope; cite concrete gaps rather than demand the full suite by default. Record actual reviewed snapshot; equivalent evidence may be reused after verifying applicability. Keep repository-relative paths and exclude sensitive data. Follow the harness engineering record conventions: formal Traditional Chinese engineering records (or the repository's configured language), original technical identifiers/errors, actual Agent/Role/Model (UNVERIFIED if unknown), actual fallback and Reviewed SHA. Reporting format is not authorization. Missing substantive evidence is INCONCLUSIVE; formatting alone is not REJECT. Preserve unresolved findings. Merge authorization remains separate.

Native review substance is authoritative. The following fields are optional reporting guidance, not a parser contract or fix prerequisite. Publish verified findings through the authorized scoped GitHub operation; never fabricate fields or rerun review for formatting.
```text
REVIEWED_SHA: <full HEAD SHA>
BASE_SHA: <full merge-base SHA>
TARGET_SHA: <full verified PR target tip SHA>
STANDARDS_VERDICT: APPROVE | REJECT | INCONCLUSIVE
STANDARDS_EVIDENCE: <concrete file:line or verified command/artifact>
SPEC_VERDICT: APPROVE | REJECT | INCONCLUSIVE
SPEC_EVIDENCE: <accepted requirement and concrete file:line/test artifact>
UNRESOLVED_FINDINGS: <integer>
FINDING: <severity, file:line, counterexample, remediation; repeat for each unresolved finding>
```
Use `UNRESOLVED_FINDINGS: 0` with no FINDING lines only if none remain. Do not print contradictory overall APPROVE when an axis is inconclusive or rejected.

For the `codex/independent-review` Commit Status, `scripts/codex_review_status.py` governs the verdict mapping, success gate and Host-only publication/read-back. The Reviewer reports the actual Standards/Spec verdicts; the Host verifies the reviewer identity/model, read-only execution, native settlement and exact current PR head before publishing. A clean APPROVE needs no extra PR comment, and a Commit Status never changes `reviewDecision`. The Writer and Reviewer must not claim to publish this Host status.

## Verdict schema (standalone review)

Each axis returns:

```
VERDICT: APPROVE | REJECT | INCONCLUSIVE
CONFIDENCE: HIGH | MEDIUM | LOW
FINDINGS: <severity: blocking|major|minor> <file:line> <evidence> <remediation>
```

No substantive verifiable evidence (source line, native execution result, or applicable existing artifact) → `INCONCLUSIVE`. A `REJECT` must name a
blocking or major finding; a bare style preference is not blocking.

## Why two axes

A change can pass one axis and fail the other:

- Code that follows every standard but implements the wrong thing → **Standards pass, Spec fail.**
- Code that does exactly what the issue asked but breaks the project's conventions → **Spec pass, Standards fail.**

Reporting them separately stops one axis from masking the other.
