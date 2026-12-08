# Process Lifecycle and Ownership

## Keep the state layers separate

| Layer | Source | What it proves | What it does not prove |
|---|---|---|---|
| Agent-reported status | Program Status Protocol (OSC 7501), surfaced by `hc get` | Exact word reported: `idle`, `working`, `done`, `blocked` or `error` | Process exit, Git delivery or formal settlement |
| HC terminal state | `hc ls` / `hc get` | Terminal record is `live` or `finished`; parent and turn are observable | That a live terminal's foreground agent is still doing useful work |
| Foreground process | `hc get` foreground fields and OS process inspection | Current PID, argv and CWD where available | That the process is the Wait owner or the target's logical Agent |
| Wait process | `pgrep` / `ps` / `pstree` or a direct API request trace | Which OS process issued a CLI Wait, or which runtime issued an API call | Task completion by itself |
| Host settlement | Git, PR, CI, Session transcript and operator decision | Whether the task is accepted, delivered and safe to clean up | A state that HC itself reports |

HC status comes from the program, not screen-text guessing. A plain program that never reports status is considered working until it exits.

## Find the process that owns a CLI Wait

`hc wait` is a normal CLI process. The process that launches it is the OS owner of that Wait process. The terminal being waited on is only the target. Keep three identities separate: the Wait PID, its OS parent/owner, and the HC caller identity (`HC_TERMINAL_ID` or `ppid:<parent-pid>`).

```sh
pgrep -af '[h]c wait'
ps -o pid,ppid,stat,etime,args -p <wait-pid>
pstree -aps <wait-pid>
```

On Linux, inspect the caller identity without dumping the full environment:

```sh
tr '\0' '\n' < /proc/<wait-pid>/environ | grep '^HC_TERMINAL_ID='
```

Interpret the evidence:

- If the Wait PID is a child of a Layer 1 Coordinator (`Antigravity` / `Pi` / `ChatGPT`) or another runtime, that runtime owns the CLI Wait even when the target terminal runs OpenCode.
- If the Wait PID's process ancestry leads to an OpenCode process or its shell, OpenCode owns that CLI Wait.
- If a runtime calls the HC API method `terminal.wait` directly, there may be no separate `hc wait` OS process. Attribute that request from the caller runtime's own tool/process trace.
- `HC_TERMINAL_ID` identifies the HC caller terminal. It does not replace the OS PID/PPID evidence.

Never infer ownership from the target terminal's agent name, the parent label in a UI, or the fact that a process is waiting for a particular child.

## External remote session continuity

External remote session handles and OS processes are not interchangeable.

1. Query the remote controller's own session inventory.
2. Compare the returned process/session IDs with the Wait PID from `pgrep`/`ps` output.
3. If the Wait PID is present as a controller-managed session, continue using that same session handle and its output/read controls.
4. If it is absent, the remote controller does not own a resumable session handle for that process. Do not fabricate one and do not start a duplicate Wait. Preserve the actual owner and inspect HC/OS state read-only.

A Wait owned by a Layer 1 Coordinator (`Antigravity` / `Pi` / `ChatGPT`) or another live runtime remains with that owner. A remote observer may inspect the process tree and terminal state, but must not claim to have resumed the owner's process.

## Agent status versus process completion

- `working`: the program reports active work.
- `idle`: the program reports no active turn and may be ready for another input.
- `done`: the program reports task completion; its terminal/process may remain live.
- `blocked`: inspect the screen and approval/question state. Do not bypass a permission decision.
- `error`: inspect the error and process output before deciding recovery.
- No status reported: a plain program remains working from HC's perspective until it exits.
- `finished`: HC's terminal record has ended. Inspect exit code/signal and preserve useful output before removal.

A status change away from `working` can end `hc wait` while the terminal is still `live`. Therefore, a completed Wait is not necessarily a completed process.

## HC CLI Wait versus framework-native background waits

Keep these operations separate in transcripts, process inventories and call counts:

- `hc wait <terminal>` launches or invokes the HC Wait operation against an HC terminal. A CLI invocation has an OS process owner, an HC caller identity and a target terminal.
- A caller framework may expose its own background-job wait that wraps a command such as `hc wait <terminal>`. That is a separate tool call and job identity, not the HC Wait operation itself.
- A framework's `Still Running` response is not an HC `reason=timeout` result. Automatic result delivery belongs to that framework's tool contract, not the HC CLI contract.

Do not infer a caller framework's polling or retry semantics from HC source. When such a framework says a running job's result will be delivered automatically, follow that framework's own instructions and preserve its job identity. This handbook remains authoritative only for HC CLI semantics, caller/turn association and HC process evidence.

## Cleanup gate

Only consider `hc kill` / `hc rm` or Worktree cleanup after the original owner is settled, the foreground process is no longer needed, the terminal state is understood, and Git/PR evidence confirms no unique or unmerged work is being removed.
