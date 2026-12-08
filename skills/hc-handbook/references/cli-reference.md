# HC CLI Reference

## Verified baseline

- Installed runtime checked: `hc 0.1.22`.
- Matching official source tag: `v0.1.22`.
- Source commit: `6e2984629fcd600b0165f69b2e5b0bda5985ec1c`.
- The installed `hc --skill` output matched the `v0.1.22` source manual.

Always re-check the target machine's `hc --version` and command help. Do not copy a command contract from another machine or an unpinned upstream branch.

## Command selection and process lifetime

| Task | Command | Contract |
|---|---|---|
| Short command with exact output/exit code | `hc exec <argv...>` | Direct argv; no shell parsing. Default timeout 60 seconds, maximum 600. Timeout ends the command and processes it started. |
| Multi-command shell operation | `hc exec --cwd <repo> zsh -lc '…'` | Invoke the intended shell explicitly and set the working directory. |
| Long test/build/install/CI/server or persistent Agent | `hc run --bg --name <name> --cwd <repo> …` | Creates a terminal that continues after the launch call returns. Retain its address. |
| Wait for a running terminal | `hc wait <terminal>` | Event-based wait; do not substitute `sleep` or rapid polling. |
| Inspect state/output | `hc get <terminal> --json`; `hc read <terminal> --lines N` | `get` is structured state; `read` retrieves terminal output. |

`hc run` checks in after 180 seconds by default. A timeout (often exit 124 with a returned terminal address) does not stop the program. Continue with that exact terminal using `hc wait`, `hc get`, and `hc read`; never relaunch the same task because the launch call timed out.

Agent launches should use `--bg`, a unique name, an explicit CWD, and a fitting existing template. Put the first task in the launch command and inspect `first_message.sent`; if false, read the screen and resolve readiness/trust/permission before sending once.

`hc interrupt` stops the current Agent turn, `hc kill` ends the program, and `hc rm` removes a finished terminal record. Remove only a terminal created by this task after its output is captured and no pending work remains. Do not stop/restart the whole HC server without explicit authorization.

## Wait syntax

```sh
hc wait [OPTIONS] [TERMINAL]
```

| Argument / option | Meaning |
|---|---|
| `[TERMINAL]` | Target terminal for a single-terminal wait. |
| `--children any` | Return on the next unseen child news or a message to the parent. |
| `--children all` | Wait until none of the parent's children is working. |
| `--json` | Emit the structured Wait result. |
| `--output <OUTPUT>` | For programs, return when output printed after the Wait starts contains this text. Blocked, error or exit also ends it. |
| `--timeout <SECONDS>` | Check-in deadline in seconds. Default: config `wait_timeout`, otherwise 180 seconds. |

A child wait may be written with an explicit parent:

```sh
hc wait --children any --timeout 180
hc wait --children all --timeout 180
hc wait t1s2 --children all --timeout 180
```

With no explicit parent, `--children` uses the caller terminal. This is useful inside an HC-managed terminal where `HC_TERMINAL_ID` identifies the parent. Outside such a caller, specify the parent; otherwise HC returns `needs_target`.

A plain `hc wait` with no target does not default to the caller's children. In an interactive terminal it opens the target picker. In a non-interactive call it returns `needs_target` and asks for an address or name.

## Send and wait

```sh
hc send --wait review "Recheck the fix" --timeout 180
hc wait review --timeout 180 --json
```

`hc send --wait` waits for the exact turn started by that send. A later bare `hc wait <target>` from the same caller also follows the caller's last send turn. See [Wait and settlement semantics](wait-and-settlement.md).

## Wait result

The JSON result includes:

| Field | Meaning |
|---|---|
| `terminal` | Target terminal address. |
| `ended` | Whether the requested wait condition ended. False on timeout or message interruption. |
| `reason` | `status`, `exit`, `output`, `timeout`, `not_started`, `children` or `message`. |
| `status` | Exact reported status word, when available. |
| `turn` | Target terminal turn. |
| `exit_code` / `signal` | Process exit details, when available. |
| `children` | Per-child results for a child wait. |
| `from` | Sender address for a message interruption; message text is already in caller input. |

For a child result, `reason=running` means the child is still working.

## Related inspection commands

```sh
hc ls --json
hc ls --all --json
hc get <terminal> --json
hc read <terminal> --lines 100
hc schema --json
hc --skill
```

- `hc ls` lists live terminals; `--all` includes finished records.
- `hc get` is the structured snapshot for one terminal and includes foreground process details.
- `hc read` reads terminal output/history. It is not a way to retrieve a message already delivered to the caller's input.
- `hc schema --json` is the installed API schema. Use it when a CLI help excerpt is insufficient.
- `hc --skill` is the installed agent manual; use it for the current installed runtime, not a stale copy in a different repo.
