---
name: pr
description: Write the PR body with Summary, Evidence and Merge Danger, using verifiable native results, source references or existing artifacts against the verified repo-specific base. Do NOT use for git branch/commit mechanics (use git-workflow) or for reviewing a diff (use code-review).
metadata:
  credits:
    skill: show-me
    author: Dex Horthy
    organisation: Humanlayer
    url: "https://github.com/humanlayer/skills/blob/main/plugins/show-me/skills/show-me/SKILL.md"
---

Use the following optional structure, translating human-readable prose/headings according to `AGENTS.md` (if the project configures a non-English engineering language). The native evidence and technical identifiers remain unchanged; this is not a publishing gate.

```markdown
## Summary

<diagram, diff-sketch, or tree>

## Evidence

- **Before:** <screenshot/output/failing test run>
  **After:** <screenshot/output/passing test run>

## Merge Danger

**Door:** <one-way or two-way>

<optional: description>

**Blast Radius:** <one-word description>

<optional: potential ramifications of merge>
```

For Issues requiring post-merge deployment or runtime acceptance, link with `Refs #<issue>` (not a closing keyword); follow the canonical Issue tracker closeout rules in `docs/agents/issue-tracker.md`.

## Evidence contract (this control plane)

- Record actual command, exit, tested content and relevant inputs for executed checks; native settlement, source references, existing PR/Issue/Comment or Checks and existing artifacts are valid evidence as applicable. Do not create an artifact path or export solely to satisfy a template.
- Use formal Traditional Chinese for engineering records, retain technical identifiers and raw errors, and attribute each contribution to actual Agent, Role and Model (UNVERIFIED if unknown); independent review also identifies Reviewed SHA. Formatting is not an authorization gate.
- Do not ship placeholders (`<screenshot>`, `<output>`); replace them or delete
  the bullet.
- A UI claim needs a real browser run; a test claim needs the test output. A
  screenshot alone is not a runtime proof.
- State the verified PR base ref, base SHA, and the head SHA the evidence belongs to.
- If a check was not run, write `NOT RUN` and why; never imply it passed.

## PR Body publication

Compose the complete Markdown body in memory. Create or update the PR by passing it directly on stdin:

    printf '%s\n' "$PR_BODY" | gh pr create --base <verified-base> --body-file -
    printf '%s\n' "$PR_BODY" | gh pr edit <number> --body-file -

Do not create a PR Body file for ordinary publication or updates. If multi-step editing genuinely requires a file, use <WORKTREE_ROOT>/tmp/opencode/<ISSUE_ID>/pr-body.md and verify the exact path with git check-ignore before writing. Cross-Worktree handoff and user-facing outputs follow the scratch policy in `AGENTS.md` §4 (Scratch & PR Body) and `git-workflow`; never use a shared OS Temp path.

## Sections

Skip all preambles and keep prose brief. Use the user's domain language from `GLOSSARY.md`.

### Summary

Pick the smallest view that makes the key point clear.

- Show logic or an algorithm as pseudocode:

```text
on(save)
  if content is unchanged
    return cached result
  write new content
  return fresh result
```

- Show runtime control flow as a call tree:

```text
submitForm
  createSession
    persistPrompt
    launchAgent
  navigateToSession
```

- Show UI structure as a component tree, including state and module boundaries that matter:

```text
<SessionPage> (apps/example/src/routes/session.tsx)
  useSessionEvents()
  <SessionToolbar>
    <RunSkillButton> (packages/ui)
```

- Show file responsibility or a broad refactor as a shallow file tree:

```text
src/
├── commands/       # parses user actions
├── sessions/       # owns session state
└── transport/      # sends API requests
```

- Show component interaction, control flow, or data flow with Mermaid:

```mermaid
sequenceDiagram
    participant User
    participant UI
    participant Daemon
    User->>UI: choose command
    UI->>Daemon: send expanded prompt
    Daemon-->>UI: stream result
```

- Use `diff` when the point is what changes and the surrounding shape already exists. Match the diff shape to the topic.

For a component change:

```diff
 <SessionPage>
   useSessionEvents()
   <SessionToolbar>
+    <RunSkillButton />
   <SessionTimeline>
+    <SkillResultCard />
```

For a file-layout change:

```diff
 src/
 ├── commands/
+│   └── show-me.ts       # expands the slash command
 ├── sessions/
-└── transport.ts
+└── transport/
+    ├── client.ts
+    └── stream.ts
```

For a call-tree or call-stack change:

```diff
 submitForm
   createSession
     persistPrompt
+    expandSkillMention
     launchAgent
-  navigateToSession
+  navigateToSession
+    subscribeToEvents
```

For a state or control-flow change:

```diff
 on(save)
-  write content
+  if content is unchanged
+    return cached result
+  write new content
+  invalidate cache
```

- Show the whole block when most of it is new, when omitted context would hide ownership or order, or when the user needs a copyable target shape:

```ts
function expandSkill(command: string): string {
  const skillName = command.slice(1);
  return `use the ${skillName} skill`;
}
```

#### Guidance

Place each visual next to the short text it supports. Keep only the calls, files, props, states, and boundaries needed to answer the user's current question or the options to resolve the current discussion point.

You may use one of these, you may use several, it is unlikely you will use all of them. Use your judgement and don't overwhelm the user.

### Evidence

Concrete evidence that the change works. Show a before and after.

Screenshots are S-tier - when the environment is set up for it and the change is visual.

Execution-based evidence is A-tier. Test results, console output. Show the exact test that now fails and passes, using pseudocode.

### Merge Danger

Describe whether it's a one-way or two-way door. You can walk back through two-way doors, but not one-way doors. A PR that is cheap to roll back is lower risk. Changes that involve destructive actions or hard-to-reverse decisions are one-way doors.

The blast radius is the potential impact or scope of the changes introduced by this PR. Consider all possibilities. Examples are layout shift, breakages for consumers, mobile responsiveness, etc.
