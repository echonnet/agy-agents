---
name: hc-handbook
description: "Use when operating HC terminals/processes: hc exec/run, Agent launch, send/wait, state/turn correlation, process ownership, recovery and settlement. Do NOT use for Herdr layout, generic shell waits, OpenCode internal subagents or Pi issue orchestration (use pi-orchestration)."
compatibility: "Requires the HC CLI on the target machine and shell/process inspection access. Re-check installed version and help; operational baseline verified against HC 0.1.22."
metadata:
  owner: "ChatGPT Engineering Supervisor"
  last_verified: "2026-12-04"
  verified_hc_version: "0.1.22"
  source_commit: "6e2984629fcd600b0165f69b2e5b0bda5985ec1c"
---

# HC Handbook

## Purpose and boundary

This skill documents the native HC CLI/API and the process lifecycle of HC-managed terminals.

- `hc` means **herdr-core**, the terminal/process runtime.
- `herdr` / Herdr App means the separate workspace, tab and pane interface.
- OpenCode internal subagents are native OpenCode sessions, not HC child terminals. Do not use `hc wait` to wait for an internal OpenCode subagent.
- HC reports runtime facts. It does not make the Host's Git, PR, delivery or cleanup settlement decision.
- Layer 1 Peer Coordinators (`Antigravity` / `Pi` / `ChatGPT`) are active and share this one HC runtime; launching any of them through their templates is valid. `OMP` is retired — there is no OMP Coordinator or OMP Reviewer, so do not attribute process ownership, waits or reviews to OMP.
- When HC launches Codex CLI, include `--no-daemon` (including templates); otherwise the command may execute outside the HC terminal.

Use this skill before launching, inspecting, sending input to, waiting on, recovering, or cleaning up HC-managed terminals and processes.

## Operating sequence

### 1. Confirm the installed contract (on demand)

Do **not** front-load `--help`/version probes on every task. The examples below are pinned to HC `0.1.22`; rely on them directly during normal operation. Only when an unexpected result appears (unknown flag, changed output shape, a version bump, or a recovery where the CLI disagrees with this skill) run the installed binary's probes as troubleshooting:

```sh
command -v hc
hc --version
hc --help
hc wait --help
hc send --help
hc --skill
hc schema --json
```

If the installed version differs, re-check that version's CLI help, schema and source before applying version-specific conclusions. Do not treat the latest upstream branch as proof of the installed binary's behaviour.

### Choose the execution primitive

- Use `hc exec` for bounded, short commands that need exact output and an exit code. It runs argv directly, not through a shell; for multi-command shell work, explicitly invoke `zsh -lc` and set `--cwd`. Its default timeout is 60 seconds (maximum 600); a timeout ends the command and the processes it started.
- Use `hc run --bg` for long tests, builds, installs, CI, servers, or persistent Agents. Set a unique name and explicit `--cwd`; retain the returned terminal address.
- A foreground `hc run` checks in after 180 seconds by default. A timeout (often exit 124 with a terminal address) leaves the program running. Continue with that exact terminal using `hc wait`, `hc get`, and `hc read`; never relaunch the same task because the initial call timed out.
- For Agent launches, inspect `hc templates` and reuse a fitting role. `hc run` takes the template name positionally — `hc run [OPTIONS] <template> '<task>'` — not `--template`. Launch interactively with `--bg`, a name and exact CWD; put the first task in the launch command and inspect `first_message.sent`. If false, read the screen and resolve readiness/trust/permission before sending once.
- OpenCode workers must run the full TUI with `--standalone` (not the deprecated `mini` subcommand), so Herdr reports working/idle status and turns. Match the launch to the role template: `writer-opencode` sets `OPENCODE_CONFIG_CONTENT='{"default_agent":"writer"}'`; `explore-opencode` sets `default_agent:"explore"` (promoted to `mode:primary`); `reviewer-opencode` runs `--standalone --agent reviewer`.
- A read-only `reviewer-codex` cannot call `hc send` (os error 30); it prints its verdict for the parent to read. On a new worktree trust dialog it may need `hc keys <id> enter` plus one `hc send`.
- Use `hc wait` instead of `sleep` or rapid polling. Wait reports the condition/status; `hc get` provides structured state and `hc read` retrieves terminal output.
- `hc interrupt` stops the current Agent turn, `hc kill` ends the program, and `hc rm` removes a finished terminal record. Remove only terminals created by this task after output is captured and no work or delivery remains. Do not stop/restart the whole HC server without explicit authorization.

### 2. Reconcile the existing terminal before waiting

```sh
hc ls --json
hc ls --all --json
hc get <terminal> --json
```

Record the terminal address, parent, terminal state, reported status, turn, foreground PID/argv/CWD and any first-task delivery state. A terminal name, pane label or expected owner is not sufficient evidence.

Identify both sides of the relationship:

- **OS owner**: the runtime/process that spawned the `hc wait` CLI process; trace its PID/PPID ancestry.
- **HC caller**: the identity sent to HC (`HC_TERMINAL_ID` or `ppid:<parent-pid>`); this is not the OS owner.
- **Wait target**: the terminal whose state or output is being watched.

Never infer the Wait owner from the target terminal's agent name.

### 3. Find and preserve an existing Wait

For a Linux process started with the HC CLI:

```sh
pgrep -af '[h]c wait'
ps -o pid,ppid,stat,etime,args -p <wait-pid>
pstree -aps <wait-pid>
tr '\0' '\n' < /proc/<wait-pid>/environ | grep '^HC_TERMINAL_ID='
```

The last command is Linux-specific; inspect only the relevant variable, not the entire process environment.

If the original Wait process is still alive, keep it and follow its existing owner/session. Do not start another Wait merely because a different Chat, remote desktop session, or UI cannot see its output.

An external remote session handle and an arbitrary OS process are different resources. Use the same remote session handle only when that controller actually lists that process session. If the Wait is a child of a coordinator or OpenCode and is not managed by that controller, do not try to resume it through the controller; preserve the original process and inspect it read-only.

### 4. Select the wait condition deliberately

- One terminal: `hc wait <terminal>`.
- Next child news or a message: `hc wait --children any`.
- Until no child is working: `hc wait --children all`.
- Program output: `hc wait <program> --output <text>`.
- Send and wait for the turn started by that send: `hc send --wait <terminal> "<task>"`.
- Never schedule polling loops (or `sleep` timer loops) to watch HC children; use a background `hc wait`.
- When Layer 0 watches a Layer 1 AGY Coordinator, intermediate `done` turns can occur while Layer 1 waits on background jobs; treat an explicit settlement message as completion.

Pass the parent explicitly when the caller context is unavailable. With `--children` and no parent argument, HC uses the caller terminal; this requires a valid HC terminal caller. A plain `hc wait` without a target opens an interactive picker or returns `needs_target` in a non-interactive context. It does not silently mean “wait for my children”.

### 5. Interpret the result before deciding what to do

Read `ended`, `reason`, `status`, `turn`, `exit_code`, `signal`, `children` and `from` together.

- `reason=timeout` with `ended=false` is a check-in, not completion.
- `reason=message` means the message is already delivered to the caller terminal's input when the caller is an HC terminal ID; it is not something to retrieve with `hc read`.
- `reason=status` means the target stopped reporting `working`; it may still be a live terminal and process.
- `reason=exit` means the terminal ended or was lost.
- `reason=not_started` means a sent task did not begin; it is not a successful completion.

Read [Wait and settlement semantics](references/wait-and-settlement.md) before retrying or coordinating multiple waiters.

### 6. Separate runtime state from settlement

Use [Process lifecycle](references/process-lifecycle.md) to distinguish:

1. Agent-reported status.
2. HC terminal state and parent/child relationship.
3. Foreground OS process and Wait process.
4. Wait result.
5. Host settlement and formal delivery.

A `done` or `idle` status is not proof that the foreground process exited, Git work was committed, a PR was reviewed, or delivery is complete. HC has no separate project-settlement command.

### 7. Report the evidence

For an operational answer, report:

- HC version and machine.
- Caller/Wait owner and its evidence.
- Wait PID/PPID, if a CLI Wait process exists.
- Target terminal and parent relationship.
- Wait mode, timeout and caller/turn context.
- Actual Wait result and current HC/OS process state.
- Settlement conclusion, remaining work and next legal action.

Load the relevant reference only when needed:

- [CLI reference](references/cli-reference.md): exact syntax, flags and JSON fields.
- [Wait and settlement](references/wait-and-settlement.md): caller/turn, parallel waits, messages and timeout.
- [Process lifecycle](references/process-lifecycle.md): status, process ownership, remote sessions and settlement.
- [Troubleshooting](references/troubleshooting.md): common Wait results and recovery.
- [Source evidence](references/source-evidence.md): pinned source files, tests and verified runtime observation.

## Ownership

Owner: ChatGPT Engineering Supervisor
Last verified: 2026-12-02
Verified HC baseline: 0.1.22
