# HC Source and Runtime Evidence

## Version pin

On 2026-12-02:

- Installed binary: `hc 0.1.22`.
- Official source tag: `v0.1.22`.
- Exact source commit: `6e2984629fcd600b0165f69b2e5b0bda5985ec1c`.
- The installed `hc --skill` output matched `crates/herdr-core/src/SKILL.md` from that tag.

Official source links:

- [wait.rs](https://github.com/herdrdev/herdr-core/blob/v0.1.22/crates/herdr-core/src/wait.rs)
- [api/waiting.rs](https://github.com/herdrdev/herdr-core/blob/v0.1.22/crates/herdr-core/src/api/waiting.rs)
- [api/types.rs](https://github.com/herdrdev/herdr-core/blob/v0.1.22/crates/herdr-core/src/api/types.rs)
- [cli.rs](https://github.com/herdrdev/herdr-core/blob/v0.1.22/crates/herdr-core/src/cli.rs)
- [runtime.rs](https://github.com/herdrdev/herdr-core/blob/v0.1.22/crates/herdr-core/src/runtime.rs)
- [events.rs](https://github.com/herdrdev/herdr-core/blob/v0.1.22/crates/herdr-core/src/events.rs)

## Implementation evidence

| Finding | Source |
|---|---|
| Every single-terminal Wait creates its own event/output channels and registers a Waiter subscription; registration is removed on return. | `src/wait.rs` lines 108–158, 181–220 |
| A message to the caller terminal can end a single-terminal wait when caller resolves to an HC terminal ID; the message is removed from the shared message slot. | `src/wait.rs` lines 141–190 |
| A bare wait reads the last sent turn keyed by caller and target; timeout preserves it and an ended wait conditionally clears it. | `src/api/waiting.rs` lines 14–39 |
| Each active watch increments a shared counter keyed by caller and target; the counter is decremented when the watch ends. | `src/api/waiting.rs` lines 42–83 |
| Child waits resolve the explicit parent or the caller terminal; `all` uses a busy predicate, while `any` checks unseen news and messages. | `src/api/waiting.rs` lines 115–128, 200–280 |
| CLI caller is the HC terminal ID, otherwise `ppid:<parent-pid>`. | `src/cli.rs` lines 655–658 |
| A plain wait without a terminal uses an interactive picker or returns `needs_target` when non-interactive. | `src/cli.rs` lines 226–254, 346–353 |
| The state stores `last_send`, active `waiting` counts and one message slot per terminal. | `src/runtime.rs` lines 60–70 |
| Waiter subscriptions are distinct event sinks; event dispatch sends matching events to each Waiter sink. | `src/events.rs` lines 99–104, 132–146, 228–242 |

## Test evidence and limits

- `tests/m5.rs` lines 142–176: a wait after send catches the exact turn; a retry after timeout still follows the sent turn.
- `tests/m6.rs` lines 268–299: a child message wakes `--children any`; each queued message wakes one sequential wait.
- `tests/m6.rs` lines 302–325: a message to the parent also wakes a single-terminal wait and `--children all` while the child remains working.
- `tests/m6.rs` lines 412–488: `all` waits for every child; `any` waits for unseen news, including news that predates the wait.
- `src/runtime/tests.rs` lines 325–344: a completed/timed-out wait leaves no event subscription or output watcher registered.

The v0.1.22 source permits multiple concurrent single-terminal Wait subscriptions, but its test suite does not contain a dedicated same-target multi-Wait concurrency test. Treat the concurrency conclusion as implementation-derived, not as a separately proven broadcast guarantee. In particular, shared messages and last-send state are not independent per waiter.
