"""Command-line interface, argument validation and exit-code mapping."""

from __future__ import annotations

import argparse
import dataclasses
import json
import pathlib
import signal
import subprocess
import sys
from typing import Any

from .constants import (
    DEFAULT_COMMAND_TIMEOUT,
    DEFAULT_SCRATCH_ROOT,
    DEFAULT_STALL_TIMEOUT,
    DEFAULT_STATUS_LIMIT,
    DEFAULT_TIMEOUT_WORKER,
    DEFAULT_WORKTREES_ROOT,
    EXIT_BLOCKED,
    EXIT_INFRA,
    EXIT_OK,
    EXIT_USAGE,
    GIT_LOCK_TIMEOUT_DEFAULT,
    MAX_PARALLEL_TRIAGE,
    PROTECTED_BASE_BRANCHES,
    WAIT_CHUNK_SECONDS,
)
from .errors import SafetyError, _TerminationRequested
from .parsing import (
    assert_not_hands_off,
    derive_gh_repo,
    parse_batch_file,
    parse_issues_arg,
    validate_gh_repo,
)
from .proc import default_runner
from .runner import LaneRunner, _execute_chains, _exit_code

def _positive_int(value: str) -> int:
    """argparse type for strictly positive integers (invalid -> exit 2, no side effects)."""
    try:
        parsed = int(value)
    except (TypeError, ValueError) as exc:
        raise argparse.ArgumentTypeError(f"expected a positive integer, got {value!r}") from exc
    if parsed < 1:
        raise argparse.ArgumentTypeError(f"expected a positive integer >= 1, got {parsed}")
    return parsed


class _ArgumentParser(argparse.ArgumentParser):
    """Standard argparse usage-error semantics (exit 2) for invalid CLI input."""

    def error(self, message: str) -> None:  # type: ignore[override]
        self.print_usage(sys.stderr)
        self.exit(2, f"{self.prog}: error: {message}\n")


def build_parser() -> argparse.ArgumentParser:
    parser = _ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--repo-path", required=True, type=pathlib.Path, help="Primary repository path")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument(
        "--issues",
        help="Comma-separated issue numbers in serial Chain order (e.g. 1418 or 1418,1419)",
    )
    mode.add_argument(
        "--batch",
        type=pathlib.Path,
        help="Chain file (lines `chain: 1,2,3` or JSON [{chain, issues}]); up to 3 chains run in parallel across repos, same-repo chains are serialized",
    )
    mode.add_argument("--status", action="store_true", help="Print a compact digest of this repo's lanes and exit")
    parser.add_argument(
        "--triage",
        action="store_true",
        help="Stage 1: run read-only OpenCode triage panes for --issues and write AGENT_BRIEF_DRAFT.md files",
    )
    parser.add_argument("--resume", action="store_true", help="Reuse preserved worktrees of BLOCKED lanes")
    parser.add_argument("--gh-repo", default=None, help="GitHub owner/repo (auto-derived from origin if omitted)")
    parser.add_argument("--base", default="dev", help="Base branch (default: dev)")
    parser.add_argument(
        "--allow-protected-base",
        action="store_true",
        help="Explicitly allow merging into a protected production base (main/master); refused otherwise",
    )
    parser.add_argument("--chain", default=None, help="Optional Chain name override")
    parser.add_argument("--scratch-root", type=pathlib.Path, default=DEFAULT_SCRATCH_ROOT)
    parser.add_argument("--worktrees-root", type=pathlib.Path, default=DEFAULT_WORKTREES_ROOT)
    parser.add_argument("--brief-file", type=pathlib.Path, default=None, help="Single-issue Agent Brief override")
    parser.add_argument("--tier-override", choices=("auto", "hold"), default=None)
    parser.add_argument("--timeout-worker", type=int, default=DEFAULT_TIMEOUT_WORKER)
    parser.add_argument("--timeout-reviewer", type=int, default=300)
    parser.add_argument(
        "--wait-chunk",
        type=_positive_int,
        default=WAIT_CHUNK_SECONDS,
        help="Seconds per hc wait chunk (default: %(default)s)",
    )
    parser.add_argument(
        "--max-parallel-triage",
        type=_positive_int,
        default=MAX_PARALLEL_TRIAGE,
        help="Maximum concurrent triage panes (default: %(default)s)",
    )
    parser.add_argument(
        "--limit",
        type=_positive_int,
        default=DEFAULT_STATUS_LIMIT,
        help="Max lanes reported by --status (default: %(default)s)",
    )
    parser.add_argument(
        "--git-lock-timeout",
        type=int,
        default=GIT_LOCK_TIMEOUT_DEFAULT,
        help="Seconds to wait for the per-repo git flock before BlockedError(git_lock_timeout)",
    )
    parser.add_argument(
        "--stall-timeout",
        type=int,
        default=DEFAULT_STALL_TIMEOUT,
        help="Seconds of unchanged worker pane output before BLOCKED as stalled (0 disables)",
    )
    parser.add_argument(
        "--stack-on-hold",
        action="store_true",
        help="Continue advancing the Chain as stacked Draft PRs when an issue stops at MERGE_READY",
    )
    parser.add_argument(
        "--parent",
        default=None,
        help="Optional Herdr parent terminal ID (defaults to $HC_TERMINAL_ID)",
    )
    parser.add_argument(
        "--no-mission-labels",
        action="store_true",
        help="Disable best-effort `hc label` Mission-Control sync on the root terminal",
    )
    parser.add_argument("--dry-run", action="store_true", help="Print planned actions without mutating anything")
    output = parser.add_mutually_exclusive_group()
    output.add_argument("--json", action="store_true", help="Emit full machine-readable JSON")
    output.add_argument("--compact", action="store_true", help="Emit ONE line of JSON (recommended for AGY)")
    return parser


def _emit_compact_error(exit_code: int, exc: BaseException) -> None:
    payload = {
        "exit": exit_code,
        "counts": {"ERROR": 1},
        "lanes": [
            {
                "repo": "unknown",
                "issue": 0,
                "chain": "error",
                "status": "BLOCKED",
                "tier": "hold",
                "reason": f"{type(exc).__name__}: {exc}"[:240],
                "next": "inspect error",
                "failed_stage": "infra",
            }
        ],
    }
    print(json.dumps(payload, ensure_ascii=False, separators=(",", ":")))


def _install_signal_handlers() -> None:
    """Convert SIGTERM/SIGINT into a controlled unwind so `finally` cleanup always runs."""
    for sig in (signal.SIGTERM, signal.SIGINT):
        try:
            signal.signal(sig, _handle_signal)
        except (ValueError, OSError):  # non-main thread / unsupported platform
            continue


def _handle_signal(signum: int, frame: Any) -> None:  # noqa: ARG001
    raise _TerminationRequested(f"received signal {signum}")


def main(argv: list[str] | None = None) -> int:
    if argv is None:
        _install_signal_handlers()
    parser = build_parser()
    args = parser.parse_args(argv)

    # Reject protected production bases before any worktree/branch mutation.
    if args.base.strip().lower() in PROTECTED_BASE_BRANCHES and not args.allow_protected_base:
        print(
            f"ERROR: refusing protected base '{args.base}'; pass --allow-protected-base for explicit authorization.",
            file=sys.stderr,
        )
        return EXIT_USAGE

    try:
        issues = parse_issues_arg(args.issues) if args.issues else []
        if args.brief_file and (args.batch or len(issues) > 1):
            parser.error("--brief-file can only be used with a single issue in --issues")
        if args.triage and not args.issues:
            parser.error("--triage requires --issues")
    except ValueError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return EXIT_USAGE

    repo_path = args.repo_path.resolve()
    assert_not_hands_off(repo_path, args.scratch_root, args.worktrees_root, args.gh_repo)

    remote_res = default_runner(
        ["git", "-C", str(repo_path), "remote", "get-url", "origin"],
        timeout=DEFAULT_COMMAND_TIMEOUT,
    )
    top_res = default_runner(
        ["git", "-C", str(repo_path), "rev-parse", "--show-toplevel"],
        timeout=DEFAULT_COMMAND_TIMEOUT,
    )
    same_repo = False
    if top_res.returncode == 0 and top_res.stdout.strip():
        try:
            same_repo = pathlib.Path(top_res.stdout.strip()).resolve() == repo_path
        except OSError:
            same_repo = False
    origin_repo: str | None = None
    if same_repo and remote_res.returncode == 0:
        try:
            origin_repo = derive_gh_repo(remote_res.stdout)
        except ValueError:
            origin_repo = None

    if args.gh_repo:
        if not validate_gh_repo(args.gh_repo):
            print(f"ERROR: --gh-repo must be 'owner/repo': {args.gh_repo!r}", file=sys.stderr)
            return EXIT_USAGE
        gh_repo = args.gh_repo.strip()
        if origin_repo and origin_repo.lower() != gh_repo.lower():
            print(
                f"ERROR: --gh-repo {gh_repo!r} disagrees with origin {origin_repo!r}; fail-closed.",
                file=sys.stderr,
            )
            return EXIT_USAGE
    else:
        if remote_res.returncode != 0 or not origin_repo:
            print(
                f"ERROR: failed to resolve origin remote for {repo_path}: {remote_res.stderr.strip()}",
                file=sys.stderr,
            )
            return EXIT_INFRA
        gh_repo = origin_repo

    def make_runner(chain: str | None) -> LaneRunner:
        return LaneRunner(
            repo_path=repo_path,
            gh_repo=gh_repo,
            base=args.base,
            chain_override=chain,
            scratch_root=args.scratch_root,
            worktrees_root=args.worktrees_root,
            brief_file=args.brief_file,
            tier_override=args.tier_override,
            timeout_worker=args.timeout_worker,
            timeout_reviewer=args.timeout_reviewer,
            stack_on_hold=args.stack_on_hold,
            dry_run=args.dry_run,
            parent_terminal=args.parent,
            resume=args.resume,
            stall_timeout=args.stall_timeout,
            wait_chunk=args.wait_chunk,
            git_lock_timeout=args.git_lock_timeout,
            mission_labels=not args.no_mission_labels,
            max_parallel_triage=args.max_parallel_triage,
        )

    try:
        if args.status:
            digest = make_runner(args.chain).status_digest(limit=args.limit)
            print(json.dumps({"lanes": digest}, ensure_ascii=False, separators=(",", ":")))
            return EXIT_OK

        if args.triage:
            results = make_runner(args.chain).run_triage(issues)
            if args.compact or not args.json:
                print(json.dumps({"triage": results}, ensure_ascii=False, separators=(",", ":")))
            else:
                print(json.dumps(results, ensure_ascii=False, indent=2))
            return EXIT_BLOCKED if any(r["status"] == "FAILED" for r in results) else EXIT_OK

        if args.batch:
            chains = parse_batch_file(args.batch)
            outcomes = _execute_chains(
                lambda name: make_runner(name or args.chain), chains
            )
        else:
            outcomes = make_runner(args.chain).run_chain(issues)

        code = _exit_code(outcomes)
        if args.compact:
            counts: dict[str, int] = {}
            for outcome in outcomes:
                counts[outcome.status] = counts.get(outcome.status, 0) + 1
            print(
                json.dumps(
                    {"exit": code, "counts": counts, "lanes": [o.compact() for o in outcomes]},
                    ensure_ascii=False,
                    separators=(",", ":"),
                )
            )
        elif args.json:
            print(json.dumps([dataclasses.asdict(o) for o in outcomes], ensure_ascii=False, indent=2))
        else:
            for outcome in outcomes:
                print(outcome.format_card())
                if outcome.dry_run_steps:
                    for step in outcome.dry_run_steps:
                        print(f"  -> {step}")
                print()
        return code
    except _TerminationRequested as exc:
        if args.compact:
            _emit_compact_error(EXIT_BLOCKED, exc)
        else:
            print(f"TERMINATED: {exc}", file=sys.stderr)
        return EXIT_BLOCKED
    except (SafetyError, subprocess.TimeoutExpired) as exc:
        if args.compact:
            _emit_compact_error(EXIT_INFRA, exc)
        else:
            print(f"ERROR: {type(exc).__name__}: {exc}", file=sys.stderr)
        return EXIT_INFRA
    except ValueError as exc:
        if args.compact:
            _emit_compact_error(EXIT_USAGE, exc)
        else:
            print(f"ERROR: {exc}", file=sys.stderr)
        return EXIT_USAGE


if __name__ == "__main__":
    sys.exit(main())

