# HC Wait Troubleshooting

## `reason=timeout` and `ended=false`

This is a check-in, not a completion result. The timeout alone does not establish the target's current state; it may have changed at or around the deadline. Verify the latest state before deciding whether another Wait is needed.

1. Read `hc get <target> --json` and compare the current state/turn with the Wait result.
2. Inspect the original Wait PID with `pgrep`, `ps` and `pstree`.
3. If the original Wait process is still alive, preserve it; do not start another.
4. If the CLI Wait has returned and the target is still active and requires further waiting, retry with the same caller and target. After a send, HC retains the last-send turn association through timeout.

## `reason=message`

When Wait was issued from an HC terminal, the message is already in that caller terminal's next input. `from` identifies the sender when available. Process the message and decide whether work remains. Do not fetch it with `hc read`. One shared message is consumed by one waiter; do not expect every concurrent Wait to receive it.

## `reason=status`

The target stopped reporting `working`. Read the exact `status` and `turn`, then inspect `hc get` and the foreground process. `idle` or `done` does not prove that the terminal or process exited.

## `reason=exit`

The target ended or was lost. Inspect `exit_code`, `signal`, terminal history and any retained screen before deciding to remove the terminal.

## `reason=not_started`

The sent task did not start. Inspect `hc get`, the screen and first-message delivery fields. Do not mark it complete or blindly send the same task again.

## `needs_target`

- For one terminal, pass its address/name: `hc wait t7`.
- For children, run inside the parent HC terminal or pass the parent explicitly: `hc wait t7 --children all`.
- A plain `hc wait` without a target is a picker only in an interactive terminal; non-interactive use requires an explicit target.

## Several Wait processes appear

Do not kill them by pattern and do not assume the runtime rejected duplicates.

1. List each Wait PID, PPID, elapsed time and full argv.
2. Trace each PPID to a Layer 1 Coordinator (`Antigravity` / `Pi` / `ChatGPT`), OpenCode, or another caller.
3. Compare caller identity, target and timeout.
4. Check whether they are deliberate independent watchers or accidental duplicates.
5. Preserve the canonical owner. Only stop a duplicate after its owner and purpose are known and the authorized owner confirms it is safe.

Multiple single-terminal waits can coexist in HC v0.1.22, but caller messages and last-send association are shared as documented in [Wait and settlement semantics](wait-and-settlement.md).

## HC core restart or crash

An unchanged final status word/turn after a core crash is not sufficient proof that a first launch task completed. Re-check first-task delivery, a later root report, current process state or exit. Use the installed `hc --skill` manual for version-specific recovery caveats.
