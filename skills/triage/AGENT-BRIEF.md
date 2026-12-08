# Writing Agent Briefs (Thin Gate Card Protocol)

An agent brief is a **compact, machine-readable Gate Card** posted as a comment on a GitHub Issue or PR. **The GitHub Issue body is the SSOT for requirements and acceptance criteria** — `lane-run.py` automatically forwards the Issue body alongside the `## Agent Brief` comment to both OpenCode (`writer`) and Codex (`reviewer`).

## Size Budget (Hard Cap)

- **Default (Clear Issue)**: **≤ 10 lines / ≤ 500 bytes** — ONLY the `## Agent Brief` heading, the 6 machine-parsed gate fields (`Priority`, `Chain`, `Test Seam`, `Tier`, `Verify`, `Skills`), and at most 1–2 lines of incremental notes (e.g. Zero-`CHANGELOG.md` reminder).
- **Ambiguous / `needs-triage` Issue**: **≤ 25 lines / ≤ 1,500 bytes** maximum — add only concise `Pointers` (`file:symbol`, ≤ 5 bullets) or `NEEDS_INFO:` missing facts that are NOT already in the Issue body.
- **NEVER repeat or rewrite the Issue body** (`Current behavior`, `Desired behavior`, `Acceptance criteria`, long background prose). Duplicating a clear Issue into an 8–11KB essay wastes wall-clock time, review turns, and downstream context.

## Thin Gate Card Template (Default — Clear Issue, ≤ 500B)

```markdown
## Agent Brief

- **Priority:** P0 | P1 | P2 | P3
- **Chain:** <subsystem-or-chain-name> (Depends on: #X | none)
- **Test Seam:** `<exact focused test / typecheck command>`
- **Tier:** auto | hold
- **Verify:** dev | runtime
- **Skills:** implement, tdd, verification-workflow
- **Note:** Zero-CHANGELOG on `dev`; Issue body is SSOT.
```

> If the Issue body is incomplete (`needs-triage`), append at most a 5-bullet `**Pointers:**` list (verified file paths / Out-of-Scope boundary) or a `**NEEDS_INFO:**` line, staying strictly within **≤ 25 lines / ≤ 1,500 bytes**.

## Two-Tier Brief（兩層 Brief）

A brief is written in two passes. Tier 1 keeps the contract durable while an Issue waits in the backlog; Tier 2 pins the execution seams at dispatch. Do not force Tier 2 precision onto a backlogged Issue, and do not dispatch a `ready-for-agent` Issue without Tier 2.

### Brief Tier 1 — Backlog refinement

Written when the Issue is still being shaped (triage / `to-spec` / `/grill-me`). Optimise for durability: the codebase may change for days or weeks before dispatch.

- **Do** describe interfaces, types and behavioral contracts.
- **Do** name specific types, function signatures, config shapes and acceptance criteria.
- **Do** record scope boundaries and Non-Goals in behavioral terms.
- **Don't** depend on file paths or line numbers that will go stale.
- **Don't** assume the current implementation structure will remain the same.

### Brief Tier 2 — `ready-for-agent` dispatch

Written (or amended) immediately before an agent is dispatched. Precision is mandatory here: an under-specified dispatch is GIGO, and the agent must not guess the verification surface.

Tier 2 **must** pin:

- **`Test Seam`**: the actual test entry point and focused verification command(s), including the base SHA when the command needs one.
- **Key file paths / interfaces**: the files, modules or symbols the change is expected to touch, plus the interfaces that must stay stable. Tier 1 avoided these; Tier 2 adds them back because they are verified at dispatch time.
- **`Verify: dev | runtime`**: whether acceptance closes on the `dev` merge or requires post-deploy runtime evidence.
- **Explicit `Out of scope` / Non-Goals**: what must not change, including adjacent features and known-fragile surfaces.

If any of these cannot be pinned, stop and refine the Issue instead of dispatching a guess.

## Principles

### Behavioral, not procedural

Describe **what** the system should do, not **how** to implement it. The agent will explore the codebase fresh and make its own implementation decisions.

- **Good:** "The `SkillConfig` type should accept an optional `schedule` field of type `CronExpression`"
- **Bad:** "Open src/types/skill.ts and add a schedule field on line 42"
- **Good:** "When a user runs `/triage` with no arguments, they should see a summary of issues needing attention"
- **Bad:** "Add a switch statement in the main handler function"

Tier 2 may name file paths as *dispatch-time anchors*, but still must not prescribe the implementation line by line.

### Complete acceptance criteria

The agent needs to know when it's done. Every agent brief must have concrete, testable acceptance criteria. Each criterion should be independently verifiable.

- **Good:** "Running `gh issue list --label needs-triage` returns issues that have been through initial classification"
- **Bad:** "Triage should work correctly"

### Explicit scope boundaries

State what is out of scope. This prevents the agent from gold-plating or making assumptions about adjacent features. In Tier 2, call this section `Out of scope` / `Non-Goals` and make each entry checkable.

## Full Legacy Template (Only When Issue Body Is Blank / Unstructured)

Use the expanded structure ONLY if the GitHub Issue itself has no usable body (otherwise stick to the ≤ 500B Thin Gate Card above and keep total size ≤ 1,500 bytes):

```markdown
## Agent Brief

**Category:** bug / enhancement
**Priority:** P0 | P1 | P2 | P3
**Chain:** <subsystem-or-chain-name> (authoritative prerequisites live in GitHub native issue dependencies; list `Blocked by: #X` only as fallback if native dependencies are unavailable, and verify prerequisites are actually completed before dispatch)
**Tier:** auto | hold
**Verify:** dev | runtime          <!-- Brief Tier 2: required -->
**Summary:** one-line description of what needs to happen

**Current behavior:**
Describe what happens now. For bugs, this is the broken behavior.
For enhancements, this is the status quo the feature builds on.

**Desired behavior:**
Describe what should happen after the agent's work is complete.
Be specific about edge cases and error conditions.

**Key interfaces:**
- `TypeName`: what needs to change and why
- `functionName()` return type: what it currently returns vs what it should return
- Config shape: any new configuration options needed
- Brief Tier 2: concrete file paths / modules expected to be touched

**Test Seam:**
- Brief Tier 1: the intended verification surface in behavioral terms
- Brief Tier 2: the exact test entry point and focused command(s), with any base SHA

**Acceptance criteria:**
- [ ] Specific, testable criterion 1
- [ ] Specific, testable criterion 2
- [ ] Specific, testable criterion 3

**Out of scope / Non-Goals:**
- Thing that should NOT be changed or addressed in this issue
- Adjacent feature that might seem related but is separate
```

### Tier & Verify Selection (Exception-Only Hold)

- **Tier: auto** (default): Stamp `auto` whenever upstream `/grill-me` / `to-spec` / accepted Issue contract already settled requirements and a concrete `Test Seam` exists (including `core/`, `services/`, `infra/`, or Docker changes targeting `dev`, as production deployment remains gated at Stage 5 `dev -> main`).
- **Tier: hold** (exception-only): Stamp `hold` ONLY for (1) spec/direction drift or un-isolated production/live default activation, (2) missing/unverifiable pre-merge `Test Seam`, (3) destructive DB schema/migration, or (4) harness security, permission, billing, CI/workflow, or git-hook boundaries.
- **Verify: dev | runtime**: Default `dev` (closes on `dev` merge); use `runtime` (or `runtime-verify` label) when post-deploy runtime verification is required before closing.

## Examples

### Good agent brief (bug)

```markdown
## Agent Brief

**Category:** bug
**Summary:** Skill description truncation drops mid-word, producing broken output

**Current behavior:**
When a skill description exceeds 1024 characters, it is truncated at exactly
1024 characters regardless of word boundaries. This produces descriptions
that end mid-word (e.g. "Use when the user wants to confi").

**Desired behavior:**
Truncation should break at the last word boundary before 1024 characters
and append "..." to indicate truncation.

**Key interfaces:**
- The `SkillMetadata` type's `description` field: no type change needed,
  but the validation/processing logic that populates it needs to respect
  word boundaries
- Any function that reads SKILL.md frontmatter and extracts the description

**Test Seam:**
- `python3 -m unittest scripts/test_skill_inventory_lint.py` plus a focused test
  for the description truncation helper

**Acceptance criteria:**
- [ ] Descriptions under 1024 chars are unchanged
- [ ] Descriptions over 1024 chars are truncated at the last word boundary
      before 1024 chars
- [ ] Truncated descriptions end with "..."
- [ ] The total length including "..." does not exceed 1024 chars

**Out of scope / Non-Goals:**
- Changing the 1024 char limit itself
- Multi-line description support
```

### Good agent brief (enhancement)

```markdown
## Agent Brief

**Category:** enhancement
**Summary:** Add `.out-of-scope/` directory support for tracking rejected feature requests

**Current behavior:**
When a feature request is rejected, the issue is closed with a `wontfix` label
and a comment. There is no persistent record of the decision or reasoning.
Future similar requests require the maintainer to recall or search for the
prior discussion.

**Desired behavior:**
Rejected feature requests should be documented in `.out-of-scope/<concept>.md`
files that capture the decision, reasoning, and links to all issues that
requested the feature. When triaging new issues, these files should be
checked for matches.

**Key interfaces:**
- Markdown file format in `.out-of-scope/`: each file should have a
  `# Concept Name` heading, a `**Decision:**` line, a `**Reason:**` line,
  and a `**Prior requests:**` list with issue links
- The triage workflow should read all `.out-of-scope/*.md` files early
  and match incoming issues against them by concept similarity

**Test Seam:**
- Focused triage fixture test: a known rejection file plus a matching issue
- `gh issue list --label needs-triage` smoke check after the change

**Acceptance criteria:**
- [ ] Closing a feature as wontfix creates/updates a file in `.out-of-scope/`
- [ ] The file includes the decision, reasoning, and link to the closed issue
- [ ] If a matching `.out-of-scope/` file already exists, the new issue is
      appended to its "Prior requests" list rather than creating a duplicate
- [ ] During triage, existing `.out-of-scope/` files are checked and surfaced
      when a new issue matches a prior rejection

**Out of scope / Non-Goals:**
- Automated matching (human confirms the match)
- Reopening previously rejected features
- Bug reports (only enhancement rejections go to `.out-of-scope/`)
```

### Good agent brief (PR)

For a PR, "Current behavior" describes the state of the diff, and the brief asks the agent to finish or fix it rather than build from scratch.

```markdown
## Agent Brief

**Category:** enhancement
**Summary:** Finish the contributor's `--json` output flag for `triage list`

**Current behavior:**
The PR adds a `--json` flag that serializes the issue list to JSON. The happy
path works and the diff matches the project's command structure. Two gaps
remain: errors are still printed as human text (not JSON), and the new flag has
no test coverage.

**Desired behavior:**
With `--json`, all output (including errors) is well-formed JSON on stdout,
and the command's exit codes are unchanged. The existing human-readable output
is untouched when the flag is absent.

**Key interfaces:**
- The command's error path should emit `{ "error": string }` under `--json`
  instead of the plain-text error
- Reuse the existing serializer the PR already added; don't introduce a second

**Test Seam:**
- The PR's `triage list` test file, extended with `--json` success and error cases

**Acceptance criteria:**
- [ ] `triage list --json` emits valid JSON for both success and error cases
- [ ] Exit codes match the non-JSON command
- [ ] A test covers the `--json` success output and one error case
- [ ] Default (non-JSON) output is byte-for-byte unchanged

**Out of scope / Non-Goals:**
- Adding `--json` to any other command
- Changing the JSON shape of the success payload the PR already defined
```

### Bad agent brief

```markdown
## Agent Brief

**Summary:** Fix the triage bug

**What to do:**
The triage thing is broken. Look at the main file and fix it.
The function around line 150 has the issue.

**Files to change:**
- src/triage/handler.ts (line 150)
- src/types.ts (line 42)
```

This is bad because:
- No category
- Vague description ("the triage thing is broken")
- No `Test Seam` and no verifiable acceptance criteria
- No scope boundaries / Non-Goals
- No description of current vs desired behavior
- Line numbers are neither durable (Tier 1) nor a verified dispatch-time anchor (Tier 2)

## Accepted intent and revisions

The Issue body may be the accepted contract for tickets produced by the accepted `triage` / `to-spec` flow; an explicitly accepted Agent Brief or later approved amendment supersedes only the affected requirements. Identify the authoritative accepted body/comment revision and link it in delivery evidence. Preserve historical context; conflicting or unapproved changes are not silently adopted. Include priority, real prerequisites, testable acceptance, scope boundaries and any required deployment/runtime acceptance. Existing unchanged accepted tickets do not need a duplicate brief.
