# Wait and Settlement Semantics

## Single-terminal wait

`hc wait <terminal>` watches one terminal. It returns when the terminal is no longer working, exits or is lost, a matching `--output` string appears, a message reaches the caller terminal (when caller resolves to an HC terminal ID), or the timeout expires.

- A terminal that is already not working returns immediately.
- A program that has never reported an agent status is treated as working until it exits.
- A status transition away from `working` can end the wait with `reason=status`, including `idle`, `done`, `blocked` or `error`.
- A status clear while the terminal remains live can also end a wait; a finish/loss event is reported as `reason=exit`.
- `--output` is for programs, not agents, and matches output emitted after the wait starts.

## Child wait modes

### `--children all`

Wait until no child is busy. A child counts as busy when it is live and any of these applies:

- It has not reported a status yet.
- It still has a sent first task pending delivery/completion.
- Its reported status is `working`.

An idle child counts as stopped unless it still has a pending first task. The result lists the child states, including finished children.

### `--children any`

Return on the next unseen child news, or a message to the parent when the caller is that parent terminal. News includes a turn ending, blocked/error state or exit. An idle child with no new event does not make this mode return. Previously unseen news can be returned even if it occurred before the wait began.

The parent receives the message as its next input when the caller is that parent HC terminal. If an explicit parent differs from the caller, messages to that parent do not wake this waiter. Do not use `hc read` to fetch the message body.

## Caller and turn association

The HC CLI sets a caller identity for `terminal.send` and `terminal.wait`:

1. If the process is running inside an HC terminal, the caller is that terminal's ID from `HC_TERMINAL_ID`.
2. Otherwise, the caller is `ppid:<parent-pid>`.

For a normal send, HC stores the latest sent turn under the pair `(caller, target-terminal)`. A bare wait from the same caller to the same target uses that turn as its `after_turn` condition.

- A timeout keeps the turn association so a retry by the same caller still waits for that send's turn.
- Once the wait ends, HC clears that association only if no newer send replaced it.
- `hc send --wait` passes the exact turn returned by its own send and is the clearest one-command form when the caller wants to send and wait together.
- If a send reports `not_started`, do not treat the task as completed or blindly resend it.
- A wait from a different caller does not automatically inherit another caller's last-send association.

Keep the same caller context when retrying a wait after a send. If the process is moved to another terminal or a new shell, re-check `HC_TERMINAL_ID` and do not assume the previous caller/turn key still applies.

## Multiple concurrent waits

The v0.1.22 implementation creates a separate event channel and `Sink::Waiter` subscription for each single-terminal wait. It does not enforce a single global Wait per target; multiple requests can coexist and each can receive the target's status/exit events.

That does **not** make all shared caller state independent:

- The active-wait counter is keyed by `(caller, target-terminal)`. Parent notes for that child are suppressed while one or more waits from that caller are active.
- A message to a caller is stored in one shared caller message slot. Multiple waits can wake on the change, but one waiter removes/consumes the queued message. Do not expect the same message to satisfy every concurrent waiter.
- The last-send turn is one slot per `(caller, target-terminal)`. Concurrent sends from the same caller to the same target can replace that bare-wait association.
- `--children any` uses shared unseen-news/seen state. The sequential regression test confirms that already-seen news is not returned again; the source does not provide a broadcast guarantee for concurrent `any` waiters.

Operational rule: keep one authoritative Wait per caller/target unless there is a deliberate reason for concurrent watchers and each caller understands the shared message/turn semantics. Never create a duplicate just because another UI cannot see the original Wait process.

## Settlement is outside HC

HC reports runtime facts and wait conditions. It does not decide whether engineering work is delivered.

Before settlement or cleanup, independently verify:

1. The actual Agent status and whether it is still accepting work.
2. The HC terminal's `live`/`finished` state, parent, turn and foreground process.
3. The OS process tree and whether the Wait process itself is still alive.
4. The actual output, Git diff/commit/worktree and any PR/review/CI evidence required by the task.
5. Whether any unique or dirty work remains protected.

A Wait result of `status` or an Agent status of `done` is not a Merge, Sync, Close or Cleanup receipt.
