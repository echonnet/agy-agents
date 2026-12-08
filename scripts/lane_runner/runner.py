"""LaneRunner: one Issue -> worktree -> writer -> review -> publish -> land."""

from __future__ import annotations

import contextlib
import dataclasses
import heapq
import json
import os
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile
import time
from collections import deque
from collections.abc import Callable
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, as_completed, wait
from datetime import datetime, timezone
from typing import Any

from . import proc
from .constants import (
    ANSI_ESCAPE_RE,
    CODEX_FALLBACK_MODEL,
    CODEX_REVIEW_MODEL,
    CODEX_REVIEW_STATUS,
    CONTROL_CHARS_RE,
    DEFAULT_COMMAND_TIMEOUT,
    DEFAULT_SCRATCH_ROOT,
    DEFAULT_STALL_TIMEOUT,
    DEFAULT_STATUS_LIMIT,
    DEFAULT_TIMEOUT_WORKER,
    DEFAULT_WORKTREES_ROOT,
    EXIT_BLOCKED,
    FULL_SHA_RE,
    EXIT_INFRA,
    EXIT_MERGE_READY,
    EXIT_OK,
    GIT_LOCK_FILENAME,
    GIT_LOCK_TIMEOUT_DEFAULT,
    HC_BIN,
    HC_ID_SAFE_RE,
    INLINE_DIFF_MAX_BYTES,
    LABEL_VALUE_MAX_LEN,
    LANE_CLOSEOUT,
    MAX_PARALLEL_CHAINS,
    MAX_PARALLEL_TRIAGE,
    MERGE_BACKOFF_SECONDS,
    MERGE_LOCK_FILENAME,
    MERGE_MAX_ATTEMPTS,
    OPENCODE_BIN,
    OPENCODE_MODEL,
    OPENCODE_REVIEW_MODEL,
    PANE_SETTLED_STATUSES,
    PANE_SUCCESS_REASONS,
    PR_ABSENT_MARKERS,
    PROTECTED_BASE_BRANCHES,
    R1_FINDINGS_STRIP_MIN_RATIO,
    REMOTE_BRANCH_ABSENT_MARKERS,
    REVIEW_INITIAL_TAIL_LINES,
    REVIEW_REREAD_TAIL_LINES,
    STALL_SNAPSHOT_LINES,
    TELEMETRY_STAGES,
    WAIT_CHUNK_SECONDS,
)
from .errors import BlockedError, SafetyError, _TerminationRequested
from .github import (
    issue_view_cmd,
    parse_issue_view_json,
    parse_open_pr_list,
    pr_list_open_cmd,
    summarize_issue_snapshot,
)
from .models import (
    LANE_FIELDS,
    CommandResult,
    CommandRunner,
    ExistingPR,
    IssueSpec,
    LaneContext,
    LaneOutcome,
    PlannedStep,
    RawDiffEntry,
    ReviewVerdict,
    _atomic_write_json,
)
from .parsing import (
    assert_not_hands_off,
    assert_not_protected_branch,
    build_issue_spec,
    classify_wait_failure,
    detect_usage_limit_exhaustion,
    detect_verdict_ambiguity,
    diff_entry_risk_reason,
    extract_closeout_warning,
    extract_pane_status,
    extract_tail_excerpt,
    filter_dirty_porcelain,
    find_high_risk_paths,
    find_settlement_hold_escalation,
    format_herdr_pane_name,
    has_changelog_edit,
    is_pane_ended_payload,
    parse_hc_run_id,
    parse_paginated_json,
    parse_raw_diff,
    parse_review_verdict,
    parse_settlement_file,
    scan_live_activation_patch,
    _cleanup_untracked_settlement_artifacts,
    _is_api_unavailable_404,
    _is_fresh,
)
from .proc import default_runner, repo_git_lock, repo_merge_lock, worktree_add_command
from .render import (
    RESUME_BRIEF_NOTE,
    render_pr_body,
    render_r2_worker_brief,
    render_review_brief,
    render_triage_brief,
    render_worker_brief,
    strip_tui_chrome,
    validate_brief_draft,
)


class LaneRunner:
    def __init__(
        self,
        *,
        repo_path: pathlib.Path,
        gh_repo: str,
        base: str = "dev",
        chain_override: str | None = None,
        scratch_root: pathlib.Path = DEFAULT_SCRATCH_ROOT,
        worktrees_root: pathlib.Path = DEFAULT_WORKTREES_ROOT,
        brief_file: pathlib.Path | None = None,
        tier_override: str | None = None,
        timeout_worker: int = DEFAULT_TIMEOUT_WORKER,
        timeout_reviewer: int = 300,
        stack_on_hold: bool = False,
        dry_run: bool = False,
        parent_terminal: str | None = None,
        runner: CommandRunner = default_runner,
        resume: bool = False,
        stall_timeout: int = DEFAULT_STALL_TIMEOUT,
        wait_chunk: int = WAIT_CHUNK_SECONDS,
        git_lock_timeout: int = GIT_LOCK_TIMEOUT_DEFAULT,
        command_timeout: int = DEFAULT_COMMAND_TIMEOUT,
        merge_backoff: float = MERGE_BACKOFF_SECONDS,
        mission_labels: bool = True,
        max_parallel_triage: int = MAX_PARALLEL_TRIAGE,
    ) -> None:
        self.repo_path = repo_path.resolve()
        self.scratch_root = scratch_root.resolve()
        self.worktrees_root = worktrees_root.resolve()
        # Hands-off glob guard must run on the fully-resolved paths so symlinked checkouts,
        # worktrees_root and scratch_root are all covered.
        assert_not_hands_off(self.repo_path, self.scratch_root, self.worktrees_root, gh_repo)
        raw_repo_name = self.repo_path.name
        if raw_repo_name.startswith("."):
            # Dot-prefixed checkouts (e.g. ~/.agents -> .agents) must not leak
            # into Herdr pane/worktree names; normalize from the GitHub repo slug.
            self.repo_name = gh_repo.rsplit("/", 1)[-1].strip() or raw_repo_name.lstrip(".")
        else:
            self.repo_name = raw_repo_name
        self.gh_repo = gh_repo
        self.base = base
        self.chain_override = chain_override
        self.brief_file = brief_file.resolve() if brief_file else None
        self.tier_override = tier_override
        self.timeout_worker = timeout_worker
        self.timeout_reviewer = timeout_reviewer
        self.stack_on_hold = stack_on_hold
        self.dry_run = dry_run
        env_parent = (os.environ.get("HC_TERMINAL_ID") or "").strip()
        self.parent_terminal = (
            parent_terminal.strip()
            if parent_terminal and parent_terminal.strip()
            else (env_parent or None)
        )
        self.runner = runner
        self.resume = resume
        self.stall_timeout = max(0, stall_timeout)
        self.wait_chunk = max(1, wait_chunk)
        self.git_lock_timeout = max(0, git_lock_timeout)
        self.command_timeout = max(1, command_timeout)
        self.merge_backoff = max(0.0, merge_backoff)
        self.mission_labels = mission_labels
        self.max_parallel_triage = max(1, max_parallel_triage)
        self._last_mission_labels: dict[str, str] = {}
        self._label_sync_error: str | None = None
        self._scratch_unsafe = False
        self._stage = "admission"
        self._lane_dir: pathlib.Path | None = None
        self._current_issue: int | None = None
        self._resume_pr_probe: "ExistingPR | None" = None
        self._resume_ctx: dict[str, Any] | None = None
        # Per-invocation caches: issue snapshots, deduplicated fetch, and git queries.
        self._issue_view_cache: dict[int, dict[str, Any]] = {}
        self._fetched_bases: set[tuple[str, str]] = set()
        self._git_cache: dict[tuple[str, str, tuple[str, ...]], CommandResult] = {}
        self._timings: dict[str, int] = {}
        self._timing_stage: str | None = None
        self._timing_start: float = 0.0

    def _write_running_sentinel(self, lane_dir: pathlib.Path) -> None:
        """Atomically persist a RUNNING sentinel so a crash never leaves a stale SUCCESS."""
        payload = {
            "issue": self._current_issue,
            "repo_name": self.repo_name,
            "chain": self.chain_override,
            "status": "RUNNING",
            "stage": self._stage,
            "pid": os.getpid(),
            "updated_at": datetime.now(timezone.utc).isoformat(),
        }
        _atomic_write_json(lane_dir / "outcome.json", payload)

    def _begin_resume_tracking(self, issue_number: int) -> None:
        if not self.resume or self.dry_run:
            self._resume_ctx = None
            return
        scratch_dir = self.scratch_root / f"{self.repo_name}-{issue_number}"
        seed: dict[str, Any] = {}
        outcome_path = scratch_dir / "outcome.json"
        if outcome_path.exists():
            try:
                raw = json.loads(outcome_path.read_text(encoding="utf-8"))
                if isinstance(raw, list) and raw:
                    raw = raw[-1]
                if isinstance(raw, dict):
                    seed = raw
            except (OSError, ValueError):
                pass
        resumed_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
        self._resume_ctx = {
            "issue": issue_number,
            "chain": self.chain_override or seed.get("chain") or f"chain-{issue_number}",
            "tier": seed.get("tier") or "auto",
            "verify_mode": seed.get("verify_mode") or "dev",
            "pr_url": seed.get("pr_url"),
            "pr_number": seed.get("pr_number"),
            "branch": seed.get("branch"),
            "commit_sha": seed.get("commit_sha"),
            "worktree_state": seed.get("worktree_state") or "resuming",
            "scratch_dir": str(scratch_dir),
            "resumed_at": resumed_at,
        }
        self._set_stage("resume", active_pane=None)

    def _enter_timing(self, stage: str) -> None:
        if self.dry_run or stage not in TELEMETRY_STAGES:
            return
        if self._timing_stage is not None and self._timing_stage != stage:
            self._finish_timing()
        if self._timing_stage is None:
            self._timing_stage = stage
            self._timing_start = proc.CLOCK()

    def _finish_timing(self) -> None:
        if self._timing_stage is None:
            return
        elapsed_ms = max(0, int((proc.CLOCK() - self._timing_start) * 1000))
        self._timings[self._timing_stage] = self._timings.get(self._timing_stage, 0) + elapsed_ms
        self._timing_stage = None

    def _collect_timings(self) -> dict[str, int]:
        self._finish_timing()
        return dict(self._timings)

    def _set_stage(self, stage: str, *, active_pane: str | None = None) -> None:
        self._enter_timing(stage)
        self._stage = stage
        if self._lane_dir is not None and not self.dry_run:
            self._write_running_sentinel(self._lane_dir)
        if self._resume_ctx is None or not self.resume or self.dry_run:
            return
        ctx = self._resume_ctx
        self._persist_outcome(
            LaneOutcome(
                issue=int(ctx["issue"]),
                repo_name=self.repo_name,
                chain=str(ctx["chain"]),
                status="RUNNING",
                tier=str(ctx["tier"]),
                verify_mode=str(ctx["verify_mode"]),
                pr_url=ctx.get("pr_url"),
                pr_number=ctx.get("pr_number"),
                branch=ctx.get("branch"),
                commit_sha=ctx.get("commit_sha"),
                worktree_state=str(ctx["worktree_state"]),
                issue_state="open",
                reason="resumed",
                next_action="running",
                failed_stage=None,
                scratch_dir=str(ctx["scratch_dir"]),
                tail_excerpt=None,
                stage=stage,
                active_pane=active_pane,
                resumed_at=str(ctx["resumed_at"]),
            )
        )

    @staticmethod
    def _sanitize_label_value(value: Any) -> str:
        """Make a label value safe: no newlines, ``=``, control chars or ANSI escapes."""
        text = ANSI_ESCAPE_RE.sub("", str(value))
        text = text.replace("\r", " ").replace("\n", " ").replace("\t", " ")
        text = CONTROL_CHARS_RE.sub("", text)
        text = text.replace("=", "-")
        text = re.sub(r"\s+", " ", text).strip()
        if not text:
            return "-"
        if len(text) > LABEL_VALUE_MAX_LEN:
            text = text[: LABEL_VALUE_MAX_LEN - 1] + "…"
        return text

    def _update_mission_labels(self, **labels: str) -> None:
        """Best-effort ``hc label`` sync of the root Mission-Control terminal.

        Never raises: a missing binary / non-zero exit / unparseable output only records
        a diagnostic (``label_sync_error``) and lets the lane keep its original outcome.
        A ``None`` parent terminal or ``--no-mission-labels`` is a no-op (zero hc calls).
        """
        if not self.mission_labels or self.dry_run or not self.parent_terminal:
            return
        cleaned = {key: self._sanitize_label_value(val) for key, val in labels.items()}
        if cleaned == self._last_mission_labels:
            return
        argv = [HC_BIN, "label", self.parent_terminal, *[f"{k}={v}" for k, v in cleaned.items()]]
        try:
            res = self.runner(argv, timeout=self.command_timeout)
            rc = res.returncode
            detail = (res.stderr or res.stdout or "").strip()[:200]
        except Exception as exc:  # noqa: BLE001 - label sync must never abort a lane
            self._label_sync_error = f"hc label raised: {type(exc).__name__}: {exc}"[:240]
            return
        if rc != 0:
            self._label_sync_error = f"hc label rc={rc}: {detail}"[:240]
            return
        self._label_sync_error = None
        self._last_mission_labels = cleaned

    def _git_toplevel(self, path: pathlib.Path) -> str | None:
        """Return the enclosing repo toplevel for ``path`` (nearest existing ancestor)."""
        candidate = path
        while not candidate.exists() and candidate != candidate.parent:
            candidate = candidate.parent
        res = self.runner(
            ["git", "-C", str(candidate), "rev-parse", "--show-toplevel"],
            timeout=self.command_timeout,
        )
        if res.returncode != 0:
            return None
        top = (res.stdout or "").strip()
        return top or None

    def _ensure_scratch_ignored(self, scratch_dir: pathlib.Path) -> None:
        """Fail closed before ``mkdir`` when the scratch dir is inside git but not ignored."""
        toplevel = self._git_toplevel(scratch_dir)
        if toplevel is None:
            return  # outside any git repo (e.g. tmp test dirs): nothing to enforce
        res = self.runner(
            ["git", "-C", toplevel, "check-ignore", "-q", str(scratch_dir)],
            timeout=self.command_timeout,
        )
        if res.returncode != 0:
            raise SafetyError(
                f"scratch_not_ignored: {scratch_dir} is inside git repo {toplevel} but is "
                "not git-ignored; refusing to write lane artifacts into a committable path."
            )

    def _scan_live_activation(
        self,
        worktree: pathlib.Path,
        base_sha: str,
        head_sha: str,
        entries: list[RawDiffEntry],
    ) -> tuple[str, str] | None:
        """Scan ADDED diff lines for live/production default activation (bounded memory).

        Streams one file at a time with ``-U0 --text`` so a patch larger than
        ``INLINE_DIFF_MAX_BYTES`` is never materialised in full. Gitlink/symlink entries
        are not text files and are skipped (the ``--raw`` mode already tells us).
        """
        range_spec = f"{base_sha}...{head_sha}"
        for entry in entries:
            if "120000" in (entry.old_mode, entry.new_mode):
                continue
            if "160000" in (entry.old_mode, entry.new_mode):
                continue
            for path in entry.paths:
                file_patch = self._run_checked(
                    [
                        "git",
                        "-C",
                        str(worktree),
                        "diff",
                        "-U0",
                        "--no-ext-diff",
                        "--text",
                        range_spec,
                        "--",
                        path,
                    ],
                    error_code="git_diff_live_scan_failed",
                ).stdout
                hit = scan_live_activation_patch(file_patch)
                if hit is not None:
                    return hit
        return None

    def _wait_pane(self, pane_id: str, *, timeout: int, stall_timeout: int = 0) -> tuple[bool, str]:
        """Block until the pane ends or settles. Returns ``(ended_ok, detail)``.

        Wall-clock time comes exclusively from ``proc.CLOCK`` (``time.monotonic`` by
        default): the timeout is an absolute deadline, never an accumulation of chunk
        sizes. ``hc wait`` exits 0 even on timeout, so the JSON ``reason`` field decides:
        only the success allow-list (or ``reason="status"`` with a settled status such
        as ``idle``/``done`` or confirmed termination) completes cleanly, while
        ``working``/``running``/``error``/``killed``/unknown/empty/broken JSON fail
        closed. A pane whose sanitized output fingerprint has not changed for
        ``stall_timeout`` seconds is reported as stalled; static TUI footer repaints
        never count as progress.
        """
        if timeout < 0:
            raise BlockedError("wait_unbounded", f"negative timeout {timeout} is illegal")
        if timeout <= 0 and stall_timeout <= 0:
            raise BlockedError(
                "wait_unbounded",
                "timeout<=0 with stall_timeout<=0 would wait forever",
            )
        deadline = proc.CLOCK() + timeout if timeout > 0 else None
        last_fingerprint: str | None = None
        last_change = proc.CLOCK()
        read_failure_logged = False
        while True:
            if deadline is not None:
                remaining = deadline - proc.CLOCK()
                if remaining <= 0:
                    return False, f"hc wait timeout after {timeout}s"
                chunk = max(1, min(self.wait_chunk, int(remaining) or 1))
            else:
                chunk = self.wait_chunk
            res = self.runner(
                [HC_BIN, "wait", pane_id, "--timeout", str(chunk), "--json"],
                timeout=self.command_timeout,
            )
            if res.returncode != 0:
                detail = (res.stderr or res.stdout or "").strip()[:200]
                return False, f"hc wait rc={res.returncode}: {detail}"
            try:
                payload = json.loads(res.stdout) if res.stdout.strip() else {}
            except ValueError:
                return False, "hc wait reason=<invalid-json>"
            reason = str(payload.get("reason") or "").strip().lower() if isinstance(payload, dict) else ""
            if reason in PANE_SUCCESS_REASONS:
                return True, reason
            if reason == "status":
                return self._resolve_status_wait(pane_id, payload)
            if reason != "timeout":
                return False, f"hc wait reason={reason or '<empty>'}"
            if stall_timeout > 0:
                read_res = self.runner(
                    [HC_BIN, "read", pane_id, "--lines", str(STALL_SNAPSHOT_LINES)],
                    timeout=self.command_timeout,
                )
                if read_res.returncode != 0:
                    # A failed snapshot is "no new output"; it must never reset the clock.
                    if not read_failure_logged:
                        sys.stderr.write(
                            f"[lane-run] WARN: hc read failed for {pane_id} "
                            f"(rc={read_res.returncode}); treating as no new output\n"
                        )
                        read_failure_logged = True
                    fingerprint = last_fingerprint if last_fingerprint is not None else "<read-failed>"
                else:
                    fingerprint = strip_tui_chrome(read_res.stdout or "").strip()
                if last_fingerprint is not None and fingerprint == last_fingerprint:
                    stalled_for = int(proc.CLOCK() - last_change)
                    if stalled_for >= stall_timeout:
                        return False, f"stalled: no new output for {stalled_for}s"
                else:
                    last_change = proc.CLOCK()
                last_fingerprint = fingerprint

    def _resolve_status_wait(self, pane_id: str, payload: dict[str, Any]) -> tuple[bool, str]:
        """Verify ``hc wait`` ``reason='status'`` settled fail-closed.

        Herdr returns ``reason='status'`` when a TUI agent leaves ``working`` (e.g.
        Codex/OpenCode returning to its idle prompt with ``ended=False``) or clears its
        status. Only an explicit settled status (``idle``/``done``/etc.) or confirmed
        pane termination succeeds; ``working``/``running``/``blocked``/``error``/unknown
        always fail closed.
        """
        wait_status = extract_pane_status(payload)
        if wait_status:
            if wait_status in PANE_SETTLED_STATUSES:
                return True, f"status:{wait_status}"
            return False, f"hc wait reason=status status={wait_status}"

        res = self.runner([HC_BIN, "get", pane_id, "--json"], timeout=self.command_timeout)
        if res.returncode != 0:
            return False, "hc wait reason=status"
        try:
            get_payload = json.loads(res.stdout) if res.stdout.strip() else {}
        except ValueError:
            return False, "hc wait reason=status"
        if not isinstance(get_payload, dict):
            return False, "hc wait reason=status"

        get_status = extract_pane_status(get_payload)
        if get_status:
            if get_status in PANE_SETTLED_STATUSES:
                return True, f"status:{get_status}"
            return False, f"hc wait reason=status status={get_status}"

        if is_pane_ended_payload(get_payload):
            return True, "status:ended"
        return False, "hc wait reason=status"

    def _confirm_pane_ended(self, pane_id: str) -> bool:
        """Confirm via ``hc get --json`` that a pane really terminated.

        A non-zero ``hc wait`` exit only says the wait command failed (IPC/CLI/network);
        it must never be treated as proof of process death. Only an explicit ended flag,
        a terminal state, or a recorded exit code counts.
        """
        res = self.runner([HC_BIN, "get", pane_id, "--json"], timeout=self.command_timeout)
        if res.returncode != 0:
            return False
        try:
            payload = json.loads(res.stdout) if res.stdout.strip() else {}
        except ValueError:
            return False
        if not isinstance(payload, dict):
            return False
        return is_pane_ended_payload(payload)

    def _run_checked(
        self,
        cmd: list[str],
        *,
        error_code: str,
        cwd: pathlib.Path | None = None,
        input_text: str | None = None,
        timeout: int | None = None,
    ) -> CommandResult:
        res = self.runner(
            cmd,
            cwd=cwd,
            input_text=input_text,
            timeout=timeout if timeout is not None else self.command_timeout,
        )
        if res.returncode != 0:
            detail = (res.stderr or res.stdout).strip()[:400]
            raise BlockedError(error_code, f"Command failed ({res.returncode}): {' '.join(cmd)} :: {detail}")
        return res

    def _gh_issue_view(self, issue_number: int) -> dict[str, Any]:
        """One ``gh issue view`` per issue number per runner invocation (shared cache)."""
        cached = self._issue_view_cache.get(issue_number)
        if cached is not None:
            return cached
        res = self._run_checked(
            issue_view_cmd(self.gh_repo, issue_number),
            error_code="gh_issue_view_failed",
        )
        payload = parse_issue_view_json(res.stdout, issue_number)
        if not self.dry_run:
            self._issue_view_cache[issue_number] = payload
        return payload

    def fetch_issue(self, issue_number: int) -> IssueSpec:
        payload = self._gh_issue_view(issue_number)
        brief_override = self.brief_file.read_text(encoding="utf-8") if self.brief_file else None
        return build_issue_spec(
            payload,
            chain_override=self.chain_override,
            brief_override_text=brief_override,
            tier_override=self.tier_override,
        )

    def _ensure_fetched(self, base: str) -> None:
        """Fetch ``origin/<base>`` at most once per chain until remote state changes."""
        key = (str(self.repo_path), base)
        if key in self._fetched_bases:
            return
        self._run_checked(
            ["git", "-C", str(self.repo_path), "fetch", "origin", base],
            error_code="git_fetch_failed",
        )
        self._fetched_bases.add(key)

    def _invalidate_fetched(self, base: str) -> None:
        self._fetched_bases.discard((str(self.repo_path), base))

    def _cached_git(
        self,
        worktree: pathlib.Path,
        stage: str,
        args: list[str],
        *,
        error_code: str,
    ) -> CommandResult:
        """Run a read-only git query once per ``(worktree, stage, argv)``."""
        key = (str(worktree), stage, tuple(args))
        cached = self._git_cache.get(key)
        if cached is not None:
            return cached
        res = self._run_checked(
            ["git", "-C", str(worktree), *args],
            error_code=error_code,
        )
        self._git_cache[key] = res
        return res

    def check_blocked_by(self, issue_number: int, handled_issues: set[int] | None = None) -> None:
        """Fail fast on open native GitHub `blocked_by` dependencies (paginated, fail-closed).

        Only an explicit HTTP 404 response with a non-JSON body is treated as "API
        unavailable" (no dependency data). Any other non-zero exit (401/403/5xx/
        network/timeout, or a 404 that still returned a JSON payload) blocks the
        lane. A successful-but-malformed payload also blocks. Dependencies already
        handled earlier in the same Chain are exempt.
        """
        res = self.runner(
            [
                "gh",
                "api",
                "--paginate",
                f"repos/{self.gh_repo}/issues/{issue_number}/dependencies/blocked_by",
            ],
            timeout=self.command_timeout,
        )
        if res.returncode != 0:
            if _is_api_unavailable_404(res.stdout or "", res.stderr or ""):
                return  # explicit HTTP 404: no dependency data, allow the lane
            combined = f"{res.stdout}\n{res.stderr}".lower()
            detail = " ".join(combined.split())[:200]
            raise BlockedError(
                "blocked_by_api_error",
                f"gh api blocked_by for #{issue_number} failed ({res.returncode}): {detail}",
            )

        try:
            documents = parse_paginated_json(res.stdout or "")
        except ValueError as exc:
            raise BlockedError(
                "blocked_by_malformed",
                f"blocked_by payload for #{issue_number} is not valid JSON: {exc}",
            ) from exc
        payload: list[Any] = []
        for document in documents:
            if not isinstance(document, list):
                raise BlockedError(
                    "blocked_by_malformed",
                    f"blocked_by payload segment for #{issue_number} is not a list.",
                )
            payload.extend(document)

        handled = handled_issues or set()
        open_blockers: list[str] = []
        for item in payload:
            if not isinstance(item, dict) or not isinstance(item.get("number"), int):
                raise BlockedError(
                    "blocked_by_malformed",
                    f"blocked_by payload for #{issue_number} has an element without an integer number.",
                )
            state = str(item.get("state") or "").strip().upper()
            if state == "CLOSED":
                continue
            number = item["number"]
            if number in handled:
                continue
            open_blockers.append(f"#{number}")
        if open_blockers:
            raise BlockedError(
                "issue_blocked_by_open_dependency",
                f"Issue #{issue_number} is blocked by open dependencies: {', '.join(open_blockers)}",
            )

    def _hc_parent_args(self) -> list[str]:
        if self.parent_terminal:
            return ["--parent", self.parent_terminal, "--no-notify"]
        return ["--no-notify"]

    def _kill_pane(self, pane_id: str) -> bool:
        """Try kill + rm; return True only when both succeed."""
        ok = True
        for sub in ("kill", "rm"):
            try:
                res = self.runner([HC_BIN, sub, pane_id], timeout=self.command_timeout)
            except Exception:  # noqa: BLE001 - cleanup must never mask the original failure
                ok = False
                continue
            if res.returncode != 0:
                ok = False
        return ok

    def _cleanup_single_pane(self, pane_id: str, pane_ids: list[str]) -> None:
        if self._kill_pane(pane_id):
            with contextlib.suppress(ValueError):
                pane_ids.remove(pane_id)

    def _cleanup_panes(self, pane_ids: list[str]) -> None:
        """Kill every pending pane; only drop an ID after kill/rm succeeds.

        A failing pane never aborts processing of the remaining panes, and a pane that
        failed to die stays in the list so the leak is visible to callers.
        """
        for pane_id in list(pane_ids):
            if self._kill_pane(pane_id):
                with contextlib.suppress(ValueError):
                    pane_ids.remove(pane_id)


    def _cleanup_finished_lane_panes(self, issue_number: int) -> None:
        """Best-effort GC of finished Herdr panes belonging to this repo + issue."""
        hc_bin = (
            os.environ.get("HC_BIN", "").strip()
            or shutil.which("hc")
            or str(pathlib.Path.home() / ".local" / "bin" / "hc")
        )
        try:
            res = self.runner(
                [
                    hc_bin,
                    "ls",
                    "--all",
                    "--json",
                    "--label",
                    f"repo={self.repo_name}",
                    "--label",
                    f"issue={issue_number}",
                ],
                timeout=self.command_timeout,
            )
        except Exception as exc:
            sys.stderr.write(
                f"[lane-run] WARN: best-effort hc ls failed for {self.repo_name}#{issue_number}: {exc}\n"
            )
            return
        if res.returncode != 0 or not (res.stdout or "").strip():
            return
        try:
            data = json.loads(res.stdout)
        except ValueError:
            return
        terminals = data.get("terminals") if isinstance(data, dict) else None
        if not isinstance(terminals, list):
            return
        for term in terminals:
            if not isinstance(term, dict):
                continue
            state = str(term.get("state") or "").strip().lower()
            if not state and isinstance(term.get("status"), dict):
                state = str(term["status"].get("state") or "").strip().lower()
            if state != "finished":
                continue
            labels = term.get("labels")
            if isinstance(labels, dict):
                if "repo" in labels and str(labels["repo"]) != self.repo_name:
                    continue
                if "issue" in labels and str(labels["issue"]) != str(issue_number):
                    continue
            address = term.get("address")
            if isinstance(address, str) and address.strip():
                pane_id = address.strip()
                if pane_id.startswith("-") or not HC_ID_SAFE_RE.fullmatch(pane_id):
                    continue
                try:
                    self.runner([hc_bin, "rm", pane_id], timeout=self.command_timeout)
                except Exception as exc:
                    sys.stderr.write(
                        f"[lane-run] WARN: best-effort hc rm {pane_id} failed: {exc}\n"
                    )

    def _find_open_pr(self, branch: str, *, base: str | None = None) -> tuple[int, str] | None:
        """Return (pr_number, pr_url) if an open PR already exists for `branch` -> `base`."""
        res = self.runner(
            pr_list_open_cmd(self.gh_repo, branch, base),
            timeout=self.command_timeout,
        )
        if res.returncode != 0:
            return None
        return parse_open_pr_list(res.stdout or "")

    def _run_opencode_worker(
        self,
        *,
        spec: IssueSpec,
        worktree: pathlib.Path,
        brief_path: pathlib.Path,
        settlement_path: pathlib.Path,
        round_num: int,
        pane_ids: list[str],
        scratch_dir: pathlib.Path | None = None,
        launch_ts: float | None = None,
    ) -> dict[str, str]:
        pane_name = format_herdr_pane_name(
            self.repo_name,
            spec.number,
            "oc" if round_num == 1 else "oc-r2",
        )
        title = (
            f"{self.repo_name}-#{spec.number} {spec.intent_slug}"
            if round_num == 1
            else f"{self.repo_name}-#{spec.number} [r2] {spec.intent_slug}"
        )
        self._set_stage(f"writer_r{round_num}")
        env_prefix: list[str] = []
        if scratch_dir is not None:
            # Keep OpenCode temp files inside the allow-listed lane dir (not /tmp, not the worktree).
            tmp_dir = scratch_dir / "tmp"
            tmp_dir.mkdir(parents=True, exist_ok=True)
            env_prefix = ["env", f"TMPDIR={tmp_dir}"]
        opencode_model = os.environ.get("OPENCODE_MODEL", "").strip() or OPENCODE_MODEL
        model_args = ["--model", opencode_model] if opencode_model else []
        cmd = [
            HC_BIN,
            "run",
            "--bg",
            "--json",
            *self._hc_parent_args(),
            "--name",
            pane_name,
            "--cwd",
            str(worktree),
            "--label",
            f"repo={self.repo_name}",
            "--label",
            f"issue={spec.number}",
            "--label",
            f"chain={spec.chain}",
            "--label",
            "role=worker",
            "--label",
            f"worktree={worktree}",
            "--",
            *env_prefix,
            OPENCODE_BIN,
            "run",
            "--standalone",
            "--agent",
            "writer",
            *model_args,
            "--file",
            str(brief_path),
            "--title",
            title,
            f"Execute the attached {brief_path.name} and write settlement to {settlement_path}.",
        ]
        run_res = self._run_checked(cmd, error_code=f"opencode_r{round_num}_launch_failed")
        pane_id = parse_hc_run_id(run_res.stdout)
        pane_ids.append(pane_id)
        self._set_stage(self._stage, active_pane=pane_id)

        try:
            ended_ok, wait_detail = self._wait_pane(
                pane_id, timeout=self.timeout_worker, stall_timeout=self.stall_timeout
            )
            wait_failed = not ended_ok

            settlement_fresh = settlement_path.exists() and _is_fresh(settlement_path, launch_ts)
            if settlement_fresh and not wait_failed:
                text = settlement_path.read_text(encoding="utf-8")
            else:
                # Capture the pane tail BEFORE the finally-block kills the pane.
                read_res = self.runner(
                    [HC_BIN, "read", pane_id, "--lines", "80"], timeout=self.command_timeout
                )
                text = read_res.stdout or ""
                tail_path = (
                    scratch_dir / f"opencode_r{round_num}_tail.txt" if scratch_dir is not None else None
                )
                if tail_path is not None:
                    tail_path.write_text(text, encoding="utf-8")
                if wait_failed:
                    code = "stalled" if wait_detail.startswith("stalled") else "wait_failed"
                    raise BlockedError(
                        f"opencode_r{round_num}_{code}",
                        f"{wait_detail}; tail={tail_path}",
                    )

            return parse_settlement_file(text)
        finally:
            self._cleanup_single_pane(pane_id, pane_ids)
            self._set_stage(self._stage, active_pane=None)


    def _verify_worktree_commit(
        self,
        *,
        worktree: pathlib.Path,
        expected_prev_sha: str,
        settlement: dict[str, str],
        stage: str = "verify_commit",
    ) -> str:
        status_res = self._cached_git(
            worktree,
            stage,
            ["status", "--porcelain"],
            error_code="git_status_failed",
        )
        dirty_lines, _ = filter_dirty_porcelain(status_res.stdout)
        if dirty_lines:
            summary = "\n".join(dirty_lines)[:200]
            raise BlockedError(
                "dirty_worktree",
                f"Worktree has uncommitted changes after OpenCode exit: {summary}",
            )

        head_res = self._cached_git(
            worktree,
            stage,
            ["rev-parse", "HEAD"],
            error_code="git_rev_parse_failed",
        )
        head_sha = head_res.stdout.strip().lower()
        if not FULL_SHA_RE.match(head_sha):
            raise BlockedError("invalid_head_sha", f"Unexpected HEAD SHA: {head_sha!r}")
        if head_sha == expected_prev_sha.lower():
            raise BlockedError("no_new_commit", f"HEAD did not advance past {expected_prev_sha}")

        claimed = (settlement.get("COMMIT_SHA") or "").strip().lower()
        if claimed and claimed != head_sha:
            raise BlockedError(
                "commit_sha_mismatch",
                f"Settlement COMMIT_SHA ({claimed}) != git HEAD ({head_sha})",
            )
        return head_sha

    def _run_codex_review(
        self,
        *,
        spec: IssueSpec,
        worktree: pathlib.Path,
        review_brief_path: pathlib.Path,
        head_sha: str,
        round_num: int,
        pane_ids: list[str],
        scratch_dir: pathlib.Path | None = None,
    ) -> ReviewVerdict:
        self._set_stage(f"review_r{round_num}")

        pointer = (
            f"Read {review_brief_path} and review pinned SHA {head_sha}. "
            "Output STANDARDS_VERDICT, SPEC_VERDICT, UNRESOLVED_FINDINGS, REVIEWED_SHA."
        )
        # Echo suppression: the pane replays the submitted prompt and whatever the
        # reviewer cats (notably the rendered brief carrying the Issue body and diff).
        # Those echoes may contain quota phrases, so they must never authorise fallback.
        try:
            brief_echo = review_brief_path.read_text(encoding="utf-8")
        except OSError:
            brief_echo = ""
        echo_sources: tuple[str, ...] = (pointer,) + ((brief_echo,) if brief_echo else ())

        def _invoke(
            tail: list[str],
            pane_name: str,
            context: str,
            model: str,
            evidence: str | None,
            raw_filename: str,
            *,
            tier_label: str,
        ) -> tuple[ReviewVerdict | None, str, bool, bool]:
            cmd = [
                HC_BIN,
                "run",
                "--bg",
                "--json",
                *self._hc_parent_args(),
                "--name",
                pane_name,
                "--cwd",
                str(worktree),
                "--label",
                f"repo={self.repo_name}",
                "--label",
                f"issue={spec.number}",
                "--label",
                f"chain={spec.chain}",
                "--label",
                "role=reviewer",
                "--label",
                f"worktree={worktree}",
                *tail,
            ]
            raw_path = scratch_dir / raw_filename if scratch_dir is not None else None
            try:
                run_res = self.runner(cmd, timeout=self.command_timeout)
            except Exception as exc:  # noqa: BLE001 - Tier-3 launch failure is non-fatal
                if tier_label == "tier3":
                    return None, f"launch raised {type(exc).__name__}: {exc}", False, False
                raise
            if run_res.returncode != 0:
                detail = (run_res.stderr or run_res.stdout or "").strip()[:400]
                if tier_label == "tier3":
                    return None, detail, False, False
                raise BlockedError(
                    f"codex_r{round_num}_launch_failed",
                    f"Command failed ({run_res.returncode}): {' '.join(cmd)} :: {detail}",
                )
            try:
                pane_id = parse_hc_run_id(run_res.stdout)
            except BlockedError:
                if tier_label == "tier3":
                    return None, (run_res.stdout or ""), False, False
                raise
            pane_ids.append(pane_id)
            self._set_stage(self._stage, active_pane=pane_id)

            def _read(lines: int) -> str:
                res = self.runner(
                    [HC_BIN, "read", pane_id, "--lines", str(lines)],
                    timeout=self.command_timeout,
                )
                return res.stdout or ""

            try:
                try:
                    ended_ok, wait_detail = self._wait_pane(
                        pane_id,
                        timeout=self.timeout_reviewer,
                        stall_timeout=self.stall_timeout,
                    )
                except Exception as exc:  # noqa: BLE001 - Tier-3 wait failure is non-fatal
                    if tier_label == "tier3":
                        return None, f"wait raised {type(exc).__name__}: {exc}", False, False
                    raise
                output = _read(REVIEW_INITIAL_TAIL_LINES)
                verdict = parse_review_verdict(
                    output,
                    context=context,
                    reviewer_model=model,
                    primary_exhaustion_evidence=evidence,
                )
                # Codex TUI repaint can truncate the real verdict inside 250 lines; when the
                # pane has already ended, allow exactly one wider re-read before giving up.
                if verdict is None and ended_ok:
                    widened = _read(REVIEW_REREAD_TAIL_LINES)
                    if widened:
                        output = widened
                    verdict = parse_review_verdict(
                        output,
                        context=context,
                        reviewer_model=model,
                        primary_exhaustion_evidence=evidence,
                    )
                if raw_path is not None:
                    raw_path.write_text(output, encoding="utf-8")
                # A quota death requires the pane to have actually SETTLED plus explicit
                # post-prompt tail evidence. `ended_ok` (rc=0, reason != timeout) proves
                # settlement directly. A non-zero `hc wait` exit proves nothing about the
                # pane (IPC/CLI/network errors leave it live), so it must be confirmed via
                # `hc get`; timeout/stall of a live pane never authorises fallback.
                wait_failure = classify_wait_failure(wait_detail)
                settled = ended_ok
                if not settled and wait_failure == "wait_error":
                    settled = self._confirm_pane_ended(pane_id)
                quota_death = (
                    settled
                    and verdict is None
                    and not detect_verdict_ambiguity(output)
                    and bool(
                        detect_usage_limit_exhaustion(output, echo_sources=echo_sources)
                    )
                )
                if not ended_ok and not quota_death:
                    if tier_label == "tier3":
                        return None, output, ended_ok, quota_death
                    failure_code = (
                        f"codex_r{round_num}_fallback_wait_failed"
                        if tier_label == "tier2"
                        else f"codex_r{round_num}_wait_failed"
                    )
                    raise BlockedError(
                        failure_code,
                        f"{wait_detail}; settled={settled}; raw={raw_path}",
                    )
                return verdict, output, ended_ok, quota_death
            finally:
                self._cleanup_single_pane(pane_id, pane_ids)
                self._set_stage(self._stage, active_pane=None)

        primary_model = os.environ.get("CODEX_REVIEW_MODEL", "").strip() or CODEX_REVIEW_MODEL
        fallback_model = (
            os.environ.get("CODEX_FALLBACK_MODEL", "").strip()
            or os.environ.get("CODEX_FALLBACK_PROFILE", "").strip()
            or CODEX_FALLBACK_MODEL
        )
        review_opencode_model = (
            os.environ.get("OPENCODE_REVIEW_MODEL", "").strip() or OPENCODE_REVIEW_MODEL
        )
        primary_name = format_herdr_pane_name(self.repo_name, spec.number, f"codex-r{round_num}")
        verdict, primary_out, _primary_ended_ok, primary_quota_death = _invoke(
            ["reviewer-codex", pointer],
            primary_name,
            "primary",
            primary_model,
            None,
            f"codex_r{round_num}_raw.txt",
            tier_label="primary",
        )

        if verdict is None:
            if detect_verdict_ambiguity(primary_out):
                raise BlockedError(
                    "verdict_ambiguous",
                    f"R{round_num} reviewer output carried >=2 conflicting verdict blocks",
                )
            exhaustion = detect_usage_limit_exhaustion(
                primary_out, echo_sources=echo_sources
            )
            # Fallback is allowed ONLY when the primary pane actually settled on quota
            # exhaustion (direct `hc wait` end, or a non-zero wait confirmed ended via
            # `hc get`). A timeout, a stall, an unconfirmed pane or an ambiguous verdict
            # must never fabricate a plan_usage_limit status.
            if primary_quota_death:
                fb_name = format_herdr_pane_name(
                    self.repo_name, spec.number, f"codex-r{round_num}-fb"
                )
                verdict, fb_out, fb_ended_ok, _ = _invoke(
                    ["reviewer-codex-fallback", pointer],
                    fb_name,
                    "fallback",
                    fallback_model,
                    exhaustion,
                    f"codex_r{round_num}_fb_raw.txt",
                    tier_label="tier2",
                )
                if not fb_ended_ok:
                    raise BlockedError(
                        f"codex_r{round_num}_fallback_wait_failed",
                        f"Fallback reviewer pane did not settle cleanly: {fb_out[-240:]}",
                    )
                if verdict is None:
                    # Tier-3: read-only OpenCode reviewer (independent 3rd layer). Any
                    # launch/wait/parse failure here is non-fatal; only an unparseable
                    # final verdict blocks, with the deepest error code.
                    t3_name = format_herdr_pane_name(
                        self.repo_name, spec.number, f"oc-rev-r{round_num}"
                    )
                    t3_tail = [
                        "--",
                        OPENCODE_BIN,
                        "run",
                        "--standalone",
                        "--agent",
                        "reviewer",
                        *(["--model", review_opencode_model] if review_opencode_model else []),
                        pointer,
                    ]
                    verdict, t3_out, _t3_ended, _t3_quota = _invoke(
                        t3_tail,
                        t3_name,
                        "fallback",
                        review_opencode_model or "opencode/reviewer",
                        exhaustion,
                        f"codex_r{round_num}_tier3_raw.txt",
                        tier_label="tier3",
                    )
                    if verdict is None:
                        t3_raw = (
                            scratch_dir / f"codex_r{round_num}_tier3_raw.txt"
                            if scratch_dir is not None
                            else None
                        )
                        raise BlockedError(
                            f"codex_r{round_num}_tier3_unparseable",
                            f"Tier-3 OpenCode reviewer output could not be parsed: "
                            f"raw={t3_raw} {t3_out[-240:]}",
                        )
            else:
                raise BlockedError(
                    f"codex_r{round_num}_unparseable",
                    f"Primary reviewer output lacked valid verdict block: {primary_out[-240:]}",
                )

        if verdict.reviewed_sha != head_sha.lower():
            raise BlockedError(
                f"codex_r{round_num}_sha_mismatch",
                f"Reviewer checked {verdict.reviewed_sha}, expected {head_sha}",
            )
        return verdict


    def _probe_pr(self, branch: str) -> ExistingPR | None:
        """Probe an existing PR for `branch`; None means 'none exists' (safe to create)."""
        res = self.runner(
            [
                "gh",
                "pr",
                "view",
                branch,
                "-R",
                self.gh_repo,
                "--json",
                "number,url,state,baseRefName",
            ],
            timeout=self.command_timeout,
        )
        if res.returncode != 0:
            combined = f"{res.stderr}\n{res.stdout}".lower()
            # Fail-closed: only an explicit "no pull requests found" confirms absence.
            # A generic "not found" / auth / network error must NOT authorise a create.
            if any(marker in combined for marker in PR_ABSENT_MARKERS):
                return None
            raise BlockedError(
                "gh_pr_view_failed",
                f"Unable to probe PR for {branch}: {' '.join(combined.split())[:200]}",
            )
        try:
            data = json.loads(res.stdout or "{}")
        except ValueError as exc:
            raise BlockedError("gh_pr_view_invalid_json", f"Invalid PR probe JSON for {branch}") from exc
        if not isinstance(data, dict):
            raise BlockedError("gh_pr_view_invalid_json", f"Unexpected PR probe payload for {branch}")
        state = str(data.get("state") or "").upper()
        if state not in {"OPEN", "MERGED", "CLOSED"}:
            raise BlockedError("gh_pr_view_invalid_state", f"Unexpected PR state {state!r} for {branch}")
        number = data.get("number")
        url = data.get("url")
        base_ref = data.get("baseRefName")
        return ExistingPR(
            state=state,
            number=number if isinstance(number, int) else None,
            url=str(url) if url else None,
            base_ref=str(base_ref).strip() if isinstance(base_ref, str) and base_ref.strip() else None,
        )

    def _merge_pr(self, pr_number: int, final_sha: str) -> None:
        """Merge pinned to `final_sha`; transient errors retry up to MERGE_MAX_ATTEMPTS."""
        backoff = self.merge_backoff
        last_detail = ""
        for attempt in range(1, MERGE_MAX_ATTEMPTS + 1):
            with repo_merge_lock(
                self.repo_path, timeout=self.git_lock_timeout, runner=self.runner
            ):
                res = self.runner(
                    [
                        "gh",
                        "pr",
                        "merge",
                        str(pr_number),
                        "-R",
                        self.gh_repo,
                        "--merge",
                        "--match-head-commit",
                        final_sha,
                        # Remote branch cleanup is requested here as well; the explicit
                        # probe+delete below stays idempotent when gh already removed it.
                        "--delete-branch",
                    ],
                    timeout=self.command_timeout,
                )
            if res.returncode == 0:
                return
            combined = f"{res.stdout}\n{res.stderr}".strip()
            lowered = combined.lower()
            if "match-head-commit" in lowered or (
                "head commit" in lowered and ("not match" in lowered or "moved" in lowered)
            ):
                raise BlockedError(
                    "pr_head_moved",
                    f"PR #{pr_number} head moved since review: {' '.join(combined.split())[:200]}",
                )
            if "not mergeable" in lowered or "base branch was modified" in lowered:
                last_detail = " ".join(combined.split())[:200]
                if attempt < MERGE_MAX_ATTEMPTS:
                    if backoff > 0:
                        time.sleep(backoff)
                    backoff *= 2
                continue
            raise BlockedError(
                "gh_pr_merge_failed",
                f"Command failed ({res.returncode}): gh pr merge :: {' '.join(combined.split())[:300]}",
            )
        raise BlockedError(
            "gh_pr_merge_failed",
            f"PR #{pr_number} still not mergeable after {MERGE_MAX_ATTEMPTS} attempts: {last_detail}",
        )

    def _issue_is_closed(self, issue_number: int) -> bool:
        """Authoritative fail-closed probe: True only when GitHub reports CLOSED.

        ``gh issue close`` error text is never trusted (an unrelated failure can contain
        the phrase "already closed"). Only a successful state read confirming CLOSED may
        turn a non-zero close into idempotent success; probe failures stay fail-closed.
        """
        res = self.runner(
            [
                "gh",
                "issue",
                "view",
                str(issue_number),
                "-R",
                self.gh_repo,
                "--json",
                "state",
            ],
            timeout=self.command_timeout,
        )
        if res.returncode != 0:
            return False
        try:
            payload = json.loads(res.stdout or "{}")
        except ValueError:
            return False
        if not isinstance(payload, dict):
            return False
        return str(payload.get("state") or "").strip().upper() == "CLOSED"

    def _close_issue(
        self,
        issue_number: int,
        pr_number: int,
        final_sha: str | None,
        base: str,
    ) -> None:
        self._set_stage("issue_close")
        short_sha = (final_sha or "unknown")[:12]
        res = self.runner(
            [
                "gh",
                "issue",
                "close",
                str(issue_number),
                "-R",
                self.gh_repo,
                "--comment",
                f"已合入 `{base}`（PR #{pr_number}，SHA `{short_sha}`），自動結案。",
            ],
            timeout=self.command_timeout,
        )
        if res.returncode != 0:
            combined = f"{res.stderr}\n{res.stdout}".lower()
            # Idempotent already-closed is confirmed from GitHub state, never from error
            # substrings: unrelated failures can contain "already closed".
            if self._issue_is_closed(issue_number):
                return
            raise BlockedError(
                "issue_close_failed",
                f"gh issue close failed ({res.returncode}): {' '.join(combined.split())[:200]}",
            )

    def _comment_issue(
        self,
        issue_number: int,
        pr_number: int,
        final_sha: str | None,
        base: str,
    ) -> None:
        self._set_stage("issue_comment")
        short_sha = (final_sha or "unknown")[:12]
        self._run_checked(
            [
                "gh",
                "issue",
                "comment",
                str(issue_number),
                "-R",
                self.gh_repo,
                "--body",
                (
                    f"已完成 `{base}` 合入：PR #{pr_number}，合入 SHA `{short_sha}`。"
                    "本 Issue 維持開啟，等待 Stage 5 執行期驗證後結案。"
                ),
            ],
            error_code="issue_comment_failed",
        )

    def _delete_remote_branch(self, branch: str) -> None:
        """Delete ``origin/<branch>`` OUTSIDE ``repo_git_lock`` (network mutation).

        ``lane-closeout.sh --delete-remote`` would perform this push while holding the
        local ``.git`` lock. Remote deletion is a network operation, so it runs here under
        ``repo_merge_lock`` only; ``lane-closeout.sh`` then handles purely local ``.git``
        mutations. Fail-closed: a non-zero push aborts unless the remote ref is already
        absent (idempotent re-run / probe-delete race).
        """
        probe = self.runner(
            ["git", "-C", str(self.repo_path), "ls-remote", "--heads", "origin", branch],
            timeout=self.command_timeout,
        )
        if probe.returncode != 0:
            detail = " ".join((probe.stderr or probe.stdout or "").split())[:200]
            raise BlockedError(
                "remote_branch_probe_failed",
                f"git ls-remote --heads origin {branch} failed ({probe.returncode}): {detail}",
            )
        if not (probe.stdout or "").strip():
            return  # already absent: idempotent success
        res = self.runner(
            ["git", "-C", str(self.repo_path), "push", "origin", "--delete", branch],
            timeout=self.command_timeout,
        )
        if res.returncode == 0:
            return
        combined = f"{res.stderr}\n{res.stdout}".lower()
        if any(marker in combined for marker in REMOTE_BRANCH_ABSENT_MARKERS):
            return  # remote ref vanished between probe and delete
        raise BlockedError(
            "remote_branch_delete_failed",
            f"git push origin --delete {branch} failed ({res.returncode}): "
            f"{' '.join(combined.split())[:200]}",
        )

    def _finalize_merged(
        self,
        *,
        spec: IssueSpec,
        pr_number: int,
        pr_url: str | None,
        final_sha: str | None,
        branch: str,
        worktree: pathlib.Path,
        pane_ids: list[str],
        tier: str,
        base: str,
        verdict: ReviewVerdict | None = None,
        final_round: int = 0,
        next_issue: int | None = None,
    ) -> LaneOutcome:
        if spec.verify_mode == "dev":
            self._close_issue(spec.number, pr_number, final_sha, base)
            issue_state = "closed"
        else:
            self._comment_issue(spec.number, pr_number, final_sha, base)
            issue_state = "open:runtime-verify"

        self._cleanup_panes(pane_ids)
        self._cleanup_finished_lane_panes(spec.number)
        self._set_stage("closeout")
        # Remote branch deletion is a NETWORK mutation and must NOT hold repo_git_lock;
        # only repo_merge_lock serialises remote ordering. repo_git_lock then covers just
        # the local .git closeout (worktree remove + branch -D + --ff-sync) performed by
        # lane-closeout.sh. Lock order is always merge (outer) -> git (inner).
        with repo_merge_lock(
            self.repo_path, timeout=self.git_lock_timeout, runner=self.runner
        ):
            self._delete_remote_branch(branch)
            with repo_git_lock(
                self.repo_path, timeout=self.git_lock_timeout, runner=self.runner
            ):
                if worktree.exists():
                    # Untracked WRITER_SETTLEMENT*.md must never block closeout; drop them.
                    wt_status = self.runner(
                        ["git", "-C", str(worktree), "status", "--porcelain"],
                        timeout=self.command_timeout,
                    )
                    if wt_status.returncode == 0:
                        _, settlement_artifacts = filter_dirty_porcelain(wt_status.stdout)
                        _cleanup_untracked_settlement_artifacts(worktree, settlement_artifacts)
                closeout_res = self._run_checked(
                    [
                        LANE_CLOSEOUT,
                        "--primary",
                        str(self.repo_path),
                        "--worktree",
                        str(worktree),
                        "--branch",
                        branch,
                        "--base",
                        base,
                        "--ff-sync",
                    ],
                    error_code="lane_closeout_failed",
                )
                closeout_warning = extract_closeout_warning(
                    f"{closeout_res.stdout}\n{closeout_res.stderr}"
                )
                if worktree.exists():
                    self._run_checked(
                        ["git", "-C", str(self.repo_path), "worktree", "remove", str(worktree)],
                        error_code="git_worktree_remove_failed",
                    )
                self.runner(["git", "-C", str(self.repo_path), "worktree", "prune"])
            # Remote ref cleanup is a network call: run it outside repo_git_lock.
            self.runner(["git", "-C", str(self.repo_path), "fetch", "--prune", "origin"])
        # Merge/closeout changed the remote: allow one necessary refetch for the next Issue.
        self._invalidate_fetched(base)

        self._update_mission_labels(stage="done", pr=str(pr_number), summary="merged")

        return LaneOutcome(
            issue=spec.number,
            repo_name=self.repo_name,
            chain=spec.chain,
            status="MERGED",
            tier=tier,
            verify_mode=spec.verify_mode,
            pr_url=pr_url or (f"PR #{pr_number}" if pr_number else None),
            pr_number=pr_number,
            branch=branch,
            commit_sha=final_sha,
            review_context=verdict.context if verdict else "none",
            reviewer_model=verdict.reviewer_model if verdict else "none",
            review_rounds=final_round,
            unresolved_findings=verdict.unresolved if verdict else 0,
            worktree_state="cleaned",
            issue_state=issue_state,
            reason="ok",
            next_action=f"auto-advance to #{next_issue}" if next_issue else "chain complete",
            base=base,
            closeout_warning=closeout_warning,
        )

    def _clear_stale_artifacts(self, lane_dir: pathlib.Path) -> None:
        for name in ("WRITER_SETTLEMENT.md", "WRITER_SETTLEMENT_R2.md", "AGENT_BRIEF_DRAFT.md"):
            with contextlib.suppress(OSError):
                (lane_dir / name).unlink(missing_ok=True)

    def _preflight_environment(self, *, require_precommit: bool = True) -> None:
        """Fail fast before worktree/pane launch when temp dir or pre-commit is unavailable."""
        tmpdir = pathlib.Path(tempfile.gettempdir())
        try:
            tmpdir.mkdir(parents=True, exist_ok=True)
            with tempfile.NamedTemporaryFile(
                dir=tmpdir, prefix="lane-preflight-", delete=True
            ):
                pass
        except OSError as exc:
            raise BlockedError(
                "preflight_tmpdir_unwritable",
                f"Temporary directory {tmpdir} is not writable: {exc}",
            ) from exc

        if not require_precommit:
            return
        precommit_cfg = self.repo_path / ".pre-commit-config.yaml"
        if precommit_cfg.is_file():
            venv_bin = self.repo_path / ".venv" / "bin" / "pre-commit"
            has_venv = venv_bin.is_file() and os.access(venv_bin, os.X_OK)
            if not (shutil.which("pre-commit") or has_venv):
                raise BlockedError(
                    "preflight_precommit_missing",
                    f"Repository {self.repo_path} defines .pre-commit-config.yaml, "
                    f"but 'pre-commit' was not found on PATH or at {venv_bin}.",
                )

    def run_issue(
        self,
        issue_number: int,
        *,
        next_issue: int | None = None,
        base_override: str | None = None,
        force_hold_reason: str | None = None,
        handled_issues: set[int] | None = None,
    ) -> LaneOutcome:
        """Orchestrate one Issue through the shared plan and map faults to LaneOutcome."""
        self._current_issue = issue_number
        scratch_dir = self.scratch_root / f"{self.repo_name}-{issue_number}"
        self._lane_dir = scratch_dir
        self._scratch_unsafe = False
        self._git_cache.clear()
        self._timings = {}
        self._timing_stage = None

        blocked = self._prepare_scratch(issue_number, base_override)
        if blocked is not None:
            return blocked
        # Seed resume tracking BEFORE the admission sentinel overwrites it.
        self._begin_resume_tracking(issue_number)
        if not self.dry_run:
            self._set_stage("admission")
        try:
            if not self.dry_run:
                self._preflight_environment()
            spec = self.fetch_issue(issue_number)
            self.check_blocked_by(spec.number, handled_issues)
        except BlockedError as exc:
            return self._admission_blocked(issue_number, scratch_dir, base_override, exc)

        ctx = self._make_context(spec, base_override, force_hold_reason)
        try:
            plan = self.build_plan(ctx, next_issue=next_issue)
            if self.dry_run:
                return self._finish_outcome(
                    LaneOutcome(
                        issue=spec.number,
                        repo_name=self.repo_name,
                        chain=spec.chain,
                        status="DRY_RUN",
                        tier=ctx.tier,
                        verify_mode=spec.verify_mode,
                        branch=ctx.branch,
                        worktree_state=f"planned:{ctx.worktree}",
                        issue_state="unchanged",
                        reason="dry_run_ok",
                        next_action=f"issue #{next_issue}" if next_issue else "done",
                        dry_run_steps=[step.description for step in plan],
                        base=ctx.effective_base,
                    ),
                    ctx,
                    persist=False,
                )
            outcome = self._execute_plan(ctx, plan, next_issue=next_issue)
            if outcome is None:
                raise BlockedError("lane_plan_incomplete", "plan finished without a lane outcome")
            return self._finish_outcome(outcome, ctx, persist=True)
        except BlockedError as exc:
            return self._blocked_from_exception(ctx, exc)
        except _TerminationRequested as exc:
            return self._blocked_from_exception(ctx, exc, stage="signal")
        except (subprocess.TimeoutExpired, SafetyError, ValueError) as exc:
            return self._blocked_from_exception(ctx, exc, stage="infra", infra_error=True)
        finally:
            self._resume_ctx = None
            self._cleanup_panes(ctx.pane_ids)

    def _prepare_scratch(
        self, issue_number: int, base_override: str | None
    ) -> LaneOutcome | None:
        scratch_dir = self.scratch_root / f"{self.repo_name}-{issue_number}"
        if self.dry_run:
            return None
        try:
            self._ensure_scratch_ignored(scratch_dir)
        except SafetyError as exc:
            self._resume_ctx = None
            self._scratch_unsafe = True
            outcome = LaneOutcome(
                issue=issue_number,
                repo_name=self.repo_name,
                chain=self.chain_override or f"chain-{issue_number}",
                status="BLOCKED",
                tier="hold",
                verify_mode="dev",
                worktree_state="not_created",
                issue_state="unfetched",
                reason=str(exc),
                next_action="AGY/Owner triage required; chain halted",
                failed_stage="admission",
                scratch_dir=str(scratch_dir),
                base=base_override or self.base,
                timings_ms=self._collect_timings(),
            )
            self._update_mission_labels(
                stage="need_human", tier="hold", summary=f"admission:{exc}"
            )
            # Do NOT persist: writing outcome.json would create the unignored directory.
            return outcome
        scratch_dir.mkdir(parents=True, exist_ok=True)
        return None

    def _admission_blocked(
        self,
        issue_number: int,
        scratch_dir: pathlib.Path,
        base_override: str | None,
        exc: BlockedError,
    ) -> LaneOutcome:
        self._resume_ctx = None
        outcome = LaneOutcome(
            issue=issue_number,
            repo_name=self.repo_name,
            chain=self.chain_override or f"chain-{issue_number}",
            status="BLOCKED",
            tier="hold",
            verify_mode="dev",
            worktree_state="not_created",
            issue_state="unfetched",
            reason=f"{exc.code}: {exc.detail}",
            next_action="AGY/Owner triage required; chain halted",
            failed_stage="admission",
            scratch_dir=str(scratch_dir),
            base=base_override or self.base,
            timings_ms=self._collect_timings(),
        )
        self._update_mission_labels(
            stage="need_human", tier="hold", summary=f"admission:{exc.code}"
        )
        self._persist_outcome(outcome)
        return outcome

    def _make_context(
        self, spec: IssueSpec, base_override: str | None, force_hold_reason: str | None
    ) -> LaneContext:
        effective_base = base_override or self.base
        branch_prefix = "fix" if spec.is_bug else "feat"
        branch = f"{branch_prefix}/issue-{spec.number}-{spec.intent_slug}"
        worktree = self.worktrees_root / f"{self.repo_name}-{spec.number}-{spec.intent_slug}"
        scratch_dir = self.scratch_root / f"{self.repo_name}-{spec.number}"
        self._lane_dir = scratch_dir
        assert_not_hands_off(worktree, branch)
        assert_not_protected_branch(branch)
        ctx = LaneContext(
            spec=spec,
            repo_name=self.repo_name,
            repo_path=self.repo_path,
            worktree=worktree,
            branch=branch,
            effective_base=effective_base,
            scratch_dir=scratch_dir,
            tier="hold" if force_hold_reason else spec.tier,
            tier_reason=force_hold_reason or spec.tier_reason,
            resume=self.resume,
            fetch_cache=self._fetched_bases,
            git_cache=self._git_cache,
            issue_snapshot_cache=self._issue_view_cache,
        )
        if self._resume_ctx is not None:
            self._resume_ctx.update(
                {
                    "chain": spec.chain,
                    "tier": ctx.tier,
                    "verify_mode": spec.verify_mode,
                    "branch": branch,
                    "worktree_state": f"preserved:{worktree}",
                }
            )
        return ctx

    def _finish_outcome(
        self, outcome: LaneOutcome, ctx: LaneContext, *, persist: bool
    ) -> LaneOutcome:
        outcome.timings_ms = self._collect_timings()
        outcome.reason = self._with_notes(outcome.reason, ctx.notes)
        if persist:
            self._persist_outcome(outcome)
        return outcome

    def _blocked_from_exception(
        self,
        ctx: LaneContext,
        exc: BaseException,
        *,
        stage: str | None = None,
        infra_error: bool = False,
    ) -> LaneOutcome:
        self._cleanup_panes(ctx.pane_ids)
        self._resume_ctx = None
        if isinstance(exc, BlockedError):
            reason = f"{exc.code}: {exc.detail}"
            failed_stage = stage
        else:
            reason = (
                f"signal_terminated: {exc}"
                if isinstance(exc, _TerminationRequested)
                else f"infra_error: {type(exc).__name__}: {exc}"
            )
            failed_stage = stage
        outcome = self._blocked_outcome(
            spec=ctx.spec,
            tier=ctx.tier,
            branch=ctx.branch,
            worktree=ctx.worktree,
            worktree_created=ctx.worktree_created,
            scratch_dir=ctx.scratch_dir,
            reason=reason,
            stage=failed_stage,
            infra_error=infra_error,
            base=ctx.effective_base,
        )
        return self._finish_outcome(outcome, ctx, persist=False)

    @staticmethod
    def _with_notes(reason: str, notes: list[str]) -> str:
        if not notes:
            return reason
        suffix = ";".join(notes)
        return f"{reason};{suffix}" if reason else suffix

    def build_plan(
        self, ctx: LaneContext, *, next_issue: int | None = None
    ) -> list[PlannedStep]:
        """Single source of truth for the lane plan (dry-run renders it, execution walks it)."""
        spec = ctx.spec
        hc_parent_str = " ".join(self._hc_parent_args())
        oc_pane_name = format_herdr_pane_name(self.repo_name, spec.number, "oc")
        codex_pane_name = format_herdr_pane_name(self.repo_name, spec.number, "codex-r1")
        attach_add = " ".join(
            worktree_add_command(
                self.repo_path, ctx.worktree, ctx.branch, ctx.effective_base, branch_exists=True
            )
        )
        create_add = " ".join(
            worktree_add_command(
                self.repo_path, ctx.worktree, ctx.branch, ctx.effective_base, branch_exists=False
            )
        )
        add_form = (
            f"if show-ref hits refs/heads/{ctx.branch}: {attach_add}  # attach existing branch; "
            f"else: {create_add}  # create new branch"
        )
        plan = [
            PlannedStep(
                "admission",
                f"admission checks: state=OPEN, Verify={spec.verify_mode}, Test Seam present, "
                f"gh api --paginate repos/{self.gh_repo}/issues/{spec.number}/dependencies/blocked_by empty; "
                f"git -C <scratch ancestor> check-ignore -q {ctx.scratch_dir}  # fail closed before mkdir when inside git",
            ),
            PlannedStep(
                "worktree",
                f"git -C {self.repo_path} fetch origin {ctx.effective_base}; "
                f"git -C {self.repo_path} show-ref --verify --quiet refs/heads/{ctx.branch}  # decide attach vs -b; "
                f"[flock {GIT_LOCK_FILENAME}] {add_form}",
            ),
            PlannedStep(
                "writer_r1",
                f"write {ctx.scratch_dir / 'AGENT_BRIEF.md'} (Tier={ctx.tier}, Verify={spec.verify_mode}, Skills={spec.skills}); "
                f"{HC_BIN} run --bg --json {hc_parent_str} --name {oc_pane_name} --cwd {ctx.worktree} ... "
                f"-- {OPENCODE_BIN} run --standalone --file {ctx.scratch_dir / 'AGENT_BRIEF.md'} "
                f"--title \"{self.repo_name}-#{spec.number} {spec.intent_slug}\" ...",
            ),
            PlannedStep(
                "verify_commit",
                "verify clean worktree and pinned COMMIT_SHA (40-char SHA-1 or 64-char SHA-256)",
            ),
            PlannedStep(
                "guards",
                "guards: zero-CHANGELOG.md, high-risk path/symlink/gitlink/typechange downgrade, "
                "live/production default activation downgrade, settlement escalation",
            ),
            PlannedStep(
                "review_r1",
                f"{HC_BIN} run --bg --json {hc_parent_str} --name {codex_pane_name} --cwd {ctx.worktree} ... "
                "reviewer-codex -> reviewer-codex-fallback (quota death) -> reviewer-opencode (read-only) ... "
                "(hard cap R1+R2)",
            ),
            PlannedStep(
                "writer_r2",
                f"if R1 unresolved: fresh OpenCode R2 writer with {ctx.scratch_dir / 'AGENT_BRIEF_R2.md'} "
                f"(sanitized {ctx.scratch_dir / 'R1_FINDINGS.md'}) then verify/guards",
            ),
            PlannedStep(
                "review_r2",
                "if R1 unresolved: verification-only Codex R2 review of the R1..R2 delta (hard cap)",
            ),
            PlannedStep(
                "publish",
                f"gh pr view {ctx.branch} -R {self.gh_repo} --json number,url,state  # OPEN=reuse, MERGED=closeout, CLOSED=block; "
                f"git -C {ctx.worktree} push -u origin {ctx.branch}; "
                f"gh pr create -R {self.gh_repo} --base {ctx.effective_base} --head {ctx.branch} "
                f"{'--draft ' if ctx.tier == 'hold' else ''}--body-file - (skipped when gh pr view returns OPEN); "
                f"python3 {CODEX_REVIEW_STATUS} --standards APPROVE --spec APPROVE --unresolved 0 "
                f"--reviewed-sha <SHA> --head-sha <SHA> --publish --repo {self.gh_repo} --pr <PR> --json",
            ),
            PlannedStep(
                "merge",
                (
                    f"[tier=auto] [flock {MERGE_LOCK_FILENAME}] gh pr merge <PR> --merge --match-head-commit <SHA> "
                    f"--delete-branch (<= {MERGE_MAX_ATTEMPTS} backoff retries) -> "
                    f"{'gh issue close' if spec.verify_mode == 'dev' else 'keep open (runtime-verify)'} "
                    f"(base {ctx.effective_base}) -> [flock {MERGE_LOCK_FILENAME}] git -C {self.repo_path} "
                    f"ls-remote --heads origin {ctx.branch} (+ push origin --delete {ctx.branch} when still present; "
                    f"remote delete OUTSIDE [flock {GIT_LOCK_FILENAME}]) -> "
                    f"[flock {MERGE_LOCK_FILENAME}][flock {GIT_LOCK_FILENAME}] {LANE_CLOSEOUT} "
                    f"--primary {self.repo_path} --worktree {ctx.worktree} --branch {ctx.branch} "
                    f"--base {ctx.effective_base} --ff-sync (local .git serialised) -> "
                    f"git -C {self.repo_path} worktree prune -> git -C {self.repo_path} fetch --prune origin"
                    if ctx.tier == "auto"
                    else (
                        f"[tier=hold+stack] STOP at MERGE_READY (Draft PR) and stack #{next_issue} onto {ctx.branch}"
                        if self.stack_on_hold and next_issue is not None
                        else "[tier=hold] STOP at MERGE_READY (Draft PR awaiting Owner approval)"
                    )
                ),
            ),
            PlannedStep(
                "closeout",
                "issue close/comment, pane cleanup, lane-closeout.sh --ff-sync "
                "(capture WARN_FF_SYNC_SKIPPED into outcome.json closeout_warning), "
                "worktree remove + prune",
            ),
        ]
        if self.mission_labels:
            plan.append(
                PlannedStep(
                    "merge",
                    f"{HC_BIN} label {self.parent_terminal or '<parent>'} "
                    f"stage=working tier={ctx.tier} issue={spec.number} "
                    f"pr=- verdict=- summary=-  # then merge_ready/need_human/done at transitions",
                )
            )
        return plan

    def _execute_plan(
        self, ctx: LaneContext, plan: list[PlannedStep], *, next_issue: int | None = None
    ) -> LaneOutcome | None:
        handlers = {
            "worktree": self._stage_worktree,
            "writer_r1": self._stage_writer_r1,
            "verify_commit": self._stage_verify_commit,
            "guards": self._stage_guards_r1,
            "review_r1": self._stage_review_r1,
            "writer_r2": self._stage_writer_r2,
            "review_r2": self._stage_review_r2,
            "publish": self._stage_publish,
            "merge": self._stage_merge,
            "closeout": self._stage_closeout,
        }
        for step in plan:
            handler = handlers.get(step.name)
            if handler is None:
                continue
            if step.name in {"writer_r2", "review_r2"} and not ctx.needs_r2:
                continue
            result = handler(ctx, next_issue=next_issue)
            if isinstance(result, LaneOutcome):
                return result
        return None

    def _stage_worktree(
        self, ctx: LaneContext, *, next_issue: int | None = None
    ) -> LaneOutcome | None:
        self._set_stage("worktree")
        self._update_mission_labels(
            stage="working", tier=ctx.tier, issue=str(ctx.spec.number)
        )
        self._ensure_fetched(ctx.effective_base)
        if self.resume:
            self._set_stage("resume")
            self._resume_pr_probe = self._probe_pr(ctx.branch)
            if self._resume_pr_probe is not None and self._resume_pr_probe.state == "CLOSED":
                raise BlockedError(
                    "pr_closed", f"PR for {ctx.branch} is CLOSED; refusing to recreate it."
                )
            if self._resume_pr_probe is not None and self._resume_pr_probe.state == "MERGED":
                return self._finalize_merged(
                    spec=ctx.spec,
                    pr_number=self._resume_pr_probe.number,
                    pr_url=self._resume_pr_probe.url,
                    final_sha=None,
                    branch=ctx.branch,
                    worktree=ctx.worktree,
                    pane_ids=ctx.pane_ids,
                    tier=ctx.tier,
                    base=ctx.effective_base,
                    next_issue=next_issue,
                )
        with repo_git_lock(
            self.repo_path, timeout=self.git_lock_timeout, runner=self.runner
        ):
            if self.resume and ctx.worktree.exists():
                self._set_stage("resume")
                head_branch = self._run_checked(
                    ["git", "-C", str(ctx.worktree), "rev-parse", "--abbrev-ref", "HEAD"],
                    error_code="git_resume_branch_failed",
                ).stdout.strip()
                if head_branch != ctx.branch:
                    raise BlockedError(
                        "resume_branch_mismatch",
                        f"Preserved worktree {ctx.worktree} is on {head_branch!r}, "
                        f"expected {ctx.branch!r}",
                    )
                ctx.base_sha = self._run_checked(
                    [
                        "git",
                        "-C",
                        str(ctx.worktree),
                        "merge-base",
                        "HEAD",
                        f"origin/{ctx.effective_base}",
                    ],
                    error_code="git_resume_merge_base_failed",
                ).stdout.strip().lower()
                ctx.resumed = True
            else:
                ctx.base_sha = self._run_checked(
                    ["git", "-C", str(self.repo_path), "rev-parse", f"origin/{ctx.effective_base}"],
                    error_code="git_base_sha_failed",
                ).stdout.strip().lower()
                self.worktrees_root.mkdir(parents=True, exist_ok=True)
                branch_exists = (
                    self.runner(
                        [
                            "git",
                            "-C",
                            str(self.repo_path),
                            "show-ref",
                            "--verify",
                            "--quiet",
                            f"refs/heads/{ctx.branch}",
                        ],
                        timeout=self.command_timeout,
                    ).returncode
                    == 0
                )
                add_cmd = worktree_add_command(
                    self.repo_path,
                    ctx.worktree,
                    ctx.branch,
                    ctx.effective_base,
                    branch_exists=branch_exists,
                )
                self._run_checked(add_cmd, error_code="git_worktree_add_failed")
            ctx.worktree_created = True
        return None

    def _stage_writer_r1(
        self, ctx: LaneContext, *, next_issue: int | None = None
    ) -> LaneOutcome | None:
        self._set_stage("writer_r1")
        if ctx.resumed and ctx.base_sha is not None:
            ctx.resumed_settlement = self._resumable_settlement(
                ctx.worktree, ctx.base_sha, ctx.scratch_dir
            )
        if ctx.resumed_settlement is not None:
            ctx.settlement = ctx.resumed_settlement
            return None
        ctx.settlement = self._run_writer_round(ctx, 1)
        return None

    def _stage_verify_commit(
        self, ctx: LaneContext, *, next_issue: int | None = None
    ) -> LaneOutcome | None:
        self._set_stage("verify_commit")
        cache_stage = "resume" if ctx.resumed and ctx.resumed_settlement is not None else "verify_commit_r1"
        ctx.r1_sha = self._verify_worktree_commit(
            worktree=ctx.worktree,
            expected_prev_sha=ctx.base_sha or "",
            settlement=ctx.settlement or {},
            stage=cache_stage,
        )
        if self._resume_ctx is not None:
            self._resume_ctx["commit_sha"] = ctx.r1_sha
        return None

    def _stage_guards_r1(
        self, ctx: LaneContext, *, next_issue: int | None = None
    ) -> LaneOutcome | None:
        self._set_stage("guards")
        patch = self._round_patch(ctx, 1)
        self._inspect_diff_guards(ctx, 1, patch)
        self._inspect_settlement_escalation(ctx)
        return None

    def _stage_review_r1(
        self, ctx: LaneContext, *, next_issue: int | None = None
    ) -> LaneOutcome | None:
        ctx.verdict = self._run_review_round(ctx, 1)
        ctx.final_sha = ctx.r1_sha
        ctx.final_round = 1
        ctx.needs_r2 = not self._verdict_approved(ctx.verdict)
        return None

    def _stage_writer_r2(
        self, ctx: LaneContext, *, next_issue: int | None = None
    ) -> LaneOutcome | None:
        assert ctx.verdict is not None
        self._write_r1_findings(ctx)
        ctx.settlement = self._run_writer_round(ctx, 2)
        self._set_stage("verify_commit")
        ctx.r2_sha = self._verify_worktree_commit(
            worktree=ctx.worktree,
            expected_prev_sha=ctx.r1_sha or "",
            settlement=ctx.settlement or {},
            stage="verify_commit_r2",
        )
        self._set_stage("guards")
        self._inspect_diff_guards(ctx, 2, self._round_patch(ctx, 2))
        self._inspect_settlement_escalation(ctx)
        return None

    def _stage_review_r2(
        self, ctx: LaneContext, *, next_issue: int | None = None
    ) -> LaneOutcome | None:
        ctx.verdict = self._run_review_round(ctx, 2)
        ctx.final_sha = ctx.r2_sha
        ctx.final_round = 2
        if not self._verdict_approved(ctx.verdict):
            verdict = ctx.verdict
            raise BlockedError(
                "r2_hard_cap_unresolved",
                f"R2 review still unresolved (STANDARDS={verdict.standards}, "
                f"SPEC={verdict.spec}, UNRESOLVED={verdict.unresolved})",
            )
        return None

    @staticmethod
    def _verdict_approved(verdict: ReviewVerdict | None) -> bool:
        return bool(
            verdict
            and verdict.standards == "APPROVE"
            and verdict.spec == "APPROVE"
            and verdict.unresolved == 0
        )

    def _run_writer_round(self, ctx: LaneContext, round_num: int) -> dict[str, str]:
        scratch = ctx.scratch_dir
        if round_num == 1:
            brief_path = scratch / "AGENT_BRIEF.md"
            settlement_path = scratch / "WRITER_SETTLEMENT.md"
            brief_text = render_worker_brief(
                ctx.spec,
                repo_name=self.repo_name,
                branch=ctx.branch,
                base=ctx.effective_base,
                worktree=ctx.worktree,
                settlement_path=settlement_path,
            )
            if ctx.resumed:
                brief_text += RESUME_BRIEF_NOTE
        else:
            brief_path = scratch / "AGENT_BRIEF_R2.md"
            settlement_path = scratch / "WRITER_SETTLEMENT_R2.md"
            brief_text = render_r2_worker_brief(
                ctx.spec,
                repo_name=self.repo_name,
                branch=ctx.branch,
                r1_sha=ctx.r1_sha or "",
                r1_findings_path=scratch / "R1_FINDINGS.md",
                settlement_path=settlement_path,
            )
        self._clear_stale_artifacts(scratch)
        launch_ts = time.time()
        brief_path.write_text(brief_text, encoding="utf-8")
        return self._run_opencode_worker(
            spec=ctx.spec,
            worktree=ctx.worktree,
            brief_path=brief_path,
            settlement_path=settlement_path,
            round_num=round_num,
            pane_ids=ctx.pane_ids,
            scratch_dir=scratch,
            launch_ts=launch_ts,
        )

    def _run_review_round(self, ctx: LaneContext, round_num: int) -> ReviewVerdict:
        self._set_stage(f"review_r{round_num}")
        base_sha = ctx.base_sha if round_num == 1 else ctx.r1_sha
        head_sha = ctx.r1_sha if round_num == 1 else ctx.r2_sha
        patch = ctx.patches.get(round_num) or self._round_patch(ctx, round_num)
        patch_path: pathlib.Path | None = None
        if len(patch.encode("utf-8")) >= INLINE_DIFF_MAX_BYTES:
            patch_path = ctx.scratch_dir / f"review-diff-r{round_num}.patch"
            patch_path.write_text(patch, encoding="utf-8")
        review_brief = ctx.scratch_dir / f"REVIEW_BRIEF_R{round_num}.md"
        review_brief.write_text(
            render_review_brief(
                ctx.spec,
                round_num=round_num,
                base_sha=base_sha or "",
                head_sha=head_sha or "",
                checks_summary=(ctx.settlement or {}).get("CHECKS", ""),
                diff_text=patch,
                diff_patch_path=patch_path,
                diff_stat=ctx.diff_stats.get(round_num),
                r1_findings_text=ctx.r1_findings_text if round_num == 2 else None,
            ),
            encoding="utf-8",
        )
        return self._run_codex_review(
            spec=ctx.spec,
            worktree=ctx.worktree,
            review_brief_path=review_brief,
            head_sha=head_sha or "",
            round_num=round_num,
            pane_ids=ctx.pane_ids,
            scratch_dir=ctx.scratch_dir,
        )

    def _round_patch(self, ctx: LaneContext, round_num: int) -> str:
        cached = ctx.patches.get(round_num)
        if cached is not None:
            return cached
        if round_num == 1:
            range_spec = f"{ctx.base_sha}...{ctx.r1_sha}"
        else:
            range_spec = f"{ctx.r1_sha}..{ctx.r2_sha}"
        res = self._run_checked(
            ["git", "-C", str(ctx.worktree), "diff", range_spec],
            error_code=f"git_diff_r{round_num}_failed",
        )
        ctx.patches[round_num] = res.stdout
        if len(res.stdout.encode("utf-8")) >= INLINE_DIFF_MAX_BYTES:
            stat_res = self._run_checked(
                ["git", "-C", str(ctx.worktree), "diff", "--stat", range_spec],
                error_code=f"git_diff_stat_r{round_num}_failed",
            )
            ctx.diff_stats[round_num] = stat_res.stdout
        else:
            ctx.diff_stats[round_num] = None
        return res.stdout

    def _inspect_diff_guards(self, ctx: LaneContext, round_num: int, patch: str) -> None:
        if round_num == 1:
            range_spec = f"{ctx.base_sha}...{ctx.r1_sha}"
        else:
            range_spec = f"{ctx.r1_sha}..{ctx.r2_sha}"
        raw_res = self._run_checked(
            [
                "git",
                "-C",
                str(ctx.worktree),
                "diff",
                "--raw",
                "-z",
                "-M",
                "--no-ext-diff",
                range_spec,
            ],
            error_code=f"git_diff_raw_r{round_num}_failed",
        )
        entries = parse_raw_diff(raw_res.stdout)
        all_paths: list[str] = []
        for entry in entries:
            all_paths.extend(entry.paths)
        if has_changelog_edit(all_paths):
            raise BlockedError(
                "changelog_modified_on_dev",
                "Routine dev lane modified/renamed CHANGELOG.md (forbidden by policy).",
            )
        reason: str | None = None
        for entry in entries:
            reason = diff_entry_risk_reason(entry)
            if reason is not None:
                break
        if reason is not None and ctx.tier == "auto":
            ctx.tier = "hold"
            ctx.tier_reason = reason
        live_hit = scan_live_activation_patch(patch)
        if live_hit is not None:
            live_path, _matched = live_hit
            if ctx.tier == "auto":
                ctx.tier = "hold"
                ctx.tier_reason = f"live_default_activation:{live_path}"
            elif reason is None:
                ctx.tier_reason = f"live_default_activation:{live_path}"

    def _inspect_settlement_escalation(self, ctx: LaneContext) -> None:
        esc = find_settlement_hold_escalation(ctx.settlement or {})
        if esc and ctx.tier == "auto":
            ctx.tier = "hold"
            ctx.tier_reason = f"settlement_escalation:{esc}"

    def _write_r1_findings(self, ctx: LaneContext) -> None:
        assert ctx.verdict is not None
        raw = ctx.verdict.raw_output
        (ctx.scratch_dir / "R1_FINDINGS.raw.md").write_text(raw, encoding="utf-8")
        clean = strip_tui_chrome(raw)
        if not clean.strip() or len(clean) < R1_FINDINGS_STRIP_MIN_RATIO * len(raw.strip()):
            clean = raw.strip()
            ctx.notes.append("r1_findings_strip_fallback")
            sys.stderr.write(
                "[lane-run] WARN: r1_findings_strip_fallback: sanitized R1 findings were empty "
                "or over-truncated; falling back to raw output\n"
            )
        (ctx.scratch_dir / "R1_FINDINGS.md").write_text(clean, encoding="utf-8")
        ctx.r1_findings_text = clean

    def _stage_publish(
        self, ctx: LaneContext, *, next_issue: int | None = None
    ) -> LaneOutcome | None:
        self._set_stage("publish")
        spec = ctx.spec
        verdict = ctx.verdict
        if verdict is None:
            raise BlockedError("publish_without_verdict", "publish requires a parsed review verdict")
        final_sha = ctx.final_sha or ""
        final_round = ctx.final_round
        if self._resume_ctx is not None:
            self._resume_ctx.update({"commit_sha": final_sha, "tier": ctx.tier})
        probe = self._resume_pr_probe if self._resume_pr_probe is not None else self._probe_pr(ctx.branch)
        if probe is not None and probe.state == "CLOSED":
            raise BlockedError(
                "pr_closed", f"PR for {ctx.branch} is CLOSED; refusing to create a new one."
            )
        if probe is not None and probe.state == "MERGED":
            # Already merged by a previous interrupted run: skip publish + duplicate review.
            return self._finalize_merged(
                spec=spec,
                pr_number=probe.number,
                pr_url=probe.url,
                final_sha=final_sha,
                branch=ctx.branch,
                worktree=ctx.worktree,
                pane_ids=ctx.pane_ids,
                tier=ctx.tier,
                base=ctx.effective_base,
                verdict=verdict,
                final_round=final_round,
                next_issue=next_issue,
            )

        self._run_checked(
            ["git", "-C", str(ctx.worktree), "push", "-u", "origin", ctx.branch],
            error_code="git_push_failed",
        )
        probed_pr: tuple[int, str] | None = None
        if (
            probe is not None
            and probe.state == "OPEN"
            and (probe.base_ref is None or probe.base_ref == ctx.effective_base)
        ):
            if probe.number is None:
                raise BlockedError(
                    "gh_pr_url_unparseable", f"OPEN PR probe for {ctx.branch} had no number"
                )
            probed_pr = (probe.number, probe.url or f"PR #{probe.number}")
        existing_pr = (
            probed_pr
            if probed_pr is not None
            else self._find_open_pr(ctx.branch, base=ctx.effective_base)
        )
        pr_body = render_pr_body(
            spec,
            settlement=ctx.settlement or {},
            verdict=verdict,
            round_num=final_round,
            tier=ctx.tier,
            tier_reason=ctx.tier_reason,
        )
        if existing_pr is None:
            pr_cmd = [
                "gh",
                "pr",
                "create",
                "-R",
                self.gh_repo,
                "--base",
                ctx.effective_base,
                "--head",
                ctx.branch,
                "--title",
                f"{spec.title} (#{spec.number})",
                "--body-file",
                "-",
            ]
            if ctx.tier == "hold":
                pr_cmd.append("--draft")
            pr_res = self.runner(
                pr_cmd,
                input_text=pr_body,
                timeout=self.command_timeout,
            )
            if pr_res.returncode == 0:
                pr_url = pr_res.stdout.strip().splitlines()[-1].strip()
                pr_match = re.search(r"/pull/(\d+)\b", pr_url)
                if not pr_match:
                    raise BlockedError(
                        "gh_pr_url_unparseable", f"Unexpected PR URL output: {pr_url!r}"
                    )
                pr_number = int(pr_match.group(1))
            else:
                detail = (pr_res.stderr or pr_res.stdout or "").strip()
                if "already exists" in detail.lower():
                    existing_pr = self._find_open_pr(ctx.branch, base=ctx.effective_base)
                if existing_pr is None:
                    raise BlockedError(
                        "gh_pr_create_failed",
                        f"Command failed ({pr_res.returncode}): {' '.join(pr_cmd)} :: {detail[:400]}",
                    )
        if existing_pr is not None:
            pr_number, pr_url = existing_pr
            self._run_checked(
                [
                    "gh",
                    "pr",
                    "edit",
                    str(pr_number),
                    "-R",
                    self.gh_repo,
                    "--title",
                    f"{spec.title} (#{spec.number})",
                    "--body-file",
                    "-",
                ],
                error_code="gh_pr_edit_failed",
                input_text=pr_body,
            )
        ctx.pr_number = pr_number
        ctx.pr_url = pr_url
        if self._resume_ctx is not None:
            self._resume_ctx.update({"pr_number": pr_number, "pr_url": pr_url})

        status_cmd = [
            "python3",
            CODEX_REVIEW_STATUS,
            "--standards",
            verdict.standards,
            "--spec",
            verdict.spec,
            "--unresolved",
            str(verdict.unresolved),
            "--reviewed-sha",
            verdict.reviewed_sha,
            "--head-sha",
            final_sha,
            "--context",
            verdict.context,
            "--reviewer-model",
            verdict.reviewer_model,
            "--publish",
            "--repo",
            self.gh_repo,
            "--pr",
            str(pr_number),
            "--json",
        ]
        if verdict.context == "fallback" and verdict.primary_exhaustion_evidence:
            status_cmd.extend(
                [
                    "--failure-class",
                    "plan_usage_limit",
                    "--primary-exhaustion-evidence",
                    verdict.primary_exhaustion_evidence,
                    "--host-acknowledged",
                ]
            )
        self._run_checked(status_cmd, error_code="review_status_publish_failed")
        return None

    def _stage_merge(
        self, ctx: LaneContext, *, next_issue: int | None = None
    ) -> LaneOutcome | None:
        verdict = ctx.verdict
        if verdict is None:
            raise BlockedError("merge_without_verdict", "merge/land requires a review verdict")
        if ctx.tier == "hold":
            self._cleanup_panes(ctx.pane_ids)
            hold_next = (
                f"stack-advance to #{next_issue} on {ctx.branch}"
                if self.stack_on_hold and next_issue is not None
                else "Owner approval required for tier=hold PR"
            )
            self._update_mission_labels(
                stage="merge_ready",
                tier="hold",
                pr=str(ctx.pr_number),
                verdict=f"{verdict.standards}/{verdict.spec}/{verdict.unresolved}",
                summary=ctx.tier_reason,
            )
            self._resume_ctx = None
            outcome = LaneOutcome(
                issue=ctx.spec.number,
                repo_name=self.repo_name,
                chain=ctx.spec.chain,
                status="MERGE_READY",
                tier=ctx.tier,
                verify_mode=ctx.spec.verify_mode,
                pr_url=ctx.pr_url,
                pr_number=ctx.pr_number,
                branch=ctx.branch,
                commit_sha=ctx.final_sha,
                review_context=verdict.context,
                reviewer_model=verdict.reviewer_model,
                review_rounds=ctx.final_round,
                unresolved_findings=verdict.unresolved,
                worktree_state=f"preserved:{ctx.worktree}",
                issue_state="open",
                reason=ctx.tier_reason,
                next_action=hold_next,
                base=ctx.effective_base,
            )
            self._persist_outcome(outcome)
            return outcome
        self._set_stage("merge")
        self._merge_pr(ctx.pr_number or 0, ctx.final_sha or "")
        return None

    def _stage_closeout(
        self, ctx: LaneContext, *, next_issue: int | None = None
    ) -> LaneOutcome | None:
        return self._finalize_merged(
            spec=ctx.spec,
            pr_number=ctx.pr_number or 0,
            pr_url=ctx.pr_url,
            final_sha=ctx.final_sha,
            branch=ctx.branch,
            worktree=ctx.worktree,
            pane_ids=ctx.pane_ids,
            tier=ctx.tier,
            base=ctx.effective_base,
            verdict=ctx.verdict,
            final_round=ctx.final_round,
            next_issue=next_issue,
        )

    def _blocked_outcome(
        self,
        *,
        spec: IssueSpec,
        tier: str,
        branch: str,
        worktree: pathlib.Path,
        worktree_created: bool,
        scratch_dir: pathlib.Path,
        reason: str,
        stage: str | None = None,
        infra_error: bool = False,
        base: str | None = None,
    ) -> LaneOutcome:
        failed_stage = stage or self._stage
        error_code = reason.split(":", 1)[0] if reason else "unknown"
        self._update_mission_labels(
            stage="need_human",
            tier=tier,
            summary=f"{failed_stage}:{error_code}",
        )
        return LaneOutcome(
            issue=spec.number,
            repo_name=self.repo_name,
            chain=spec.chain,
            status="BLOCKED",
            tier=tier,
            verify_mode=spec.verify_mode,
            branch=branch,
            worktree_state=f"preserved:{worktree}" if worktree_created else "not_created",
            issue_state="open",
            reason=reason,
            next_action=(
                "fix root cause, then re-run with --resume"
                if worktree_created
                else "AGY/Owner triage required; chain halted"
            ),
            failed_stage=failed_stage,
            scratch_dir=str(scratch_dir),
            tail_excerpt=extract_tail_excerpt(reason),
            infra_error=infra_error,
            base=base or self.base,
        )


    def _resumable_settlement(
        self, worktree: pathlib.Path, base_sha: str, scratch_dir: pathlib.Path
    ) -> dict[str, str] | None:
        """On --resume, reuse a clean committed HEAD instead of re-running the writer.

        Returns the matching settlement (or {} when HEAD is committed but no settlement
        names it); None when the writer must run again (dirty tree or no new commit).
        """
        status_stdout = self._cached_git(
            worktree, "resume", ["status", "--porcelain"], error_code="git_status_failed"
        ).stdout
        dirty_lines, _ = filter_dirty_porcelain(status_stdout)
        head = self._cached_git(
            worktree, "resume", ["rev-parse", "HEAD"], error_code="git_rev_parse_failed"
        ).stdout.strip().lower()
        if dirty_lines or head == base_sha.lower():
            return None
        for name in ("WRITER_SETTLEMENT_R2.md", "WRITER_SETTLEMENT.md"):
            path = scratch_dir / name
            if path.exists():
                parsed = parse_settlement_file(path.read_text(encoding="utf-8"))
                if (parsed.get("COMMIT_SHA") or "").strip().lower() == head:
                    return parsed
        return {}

    def _persist_outcome(self, outcome: LaneOutcome) -> None:
        """Always overwrite <scratch>/<repo>-<issue>/outcome.json so state never goes stale."""
        if self.dry_run or self._scratch_unsafe:
            return
        if self._label_sync_error and not outcome.label_sync_error:
            outcome.label_sync_error = self._label_sync_error
        lane_dir = self.scratch_root / f"{self.repo_name}-{outcome.issue}"
        payload = dataclasses.asdict(outcome)
        if self._label_sync_error:
            payload["label_sync_error"] = self._label_sync_error
        _atomic_write_json(lane_dir / "outcome.json", payload)

    def status_digest(self, limit: int = DEFAULT_STATUS_LIMIT) -> list[dict[str, Any]]:
        """Compact digest of this repo's lanes from outcome.json files (no hc polling).

        Uses ``os.scandir`` (DirEntry stat cache) and ``heapq.nlargest`` so a repo with many
        lanes never performs a full sort of every outcome.
        """
        if not self.scratch_root.exists():
            return []
        lanes: list[tuple[float, dict[str, Any]]] = []
        prefix = f"{self.repo_name}-"
        with os.scandir(self.scratch_root) as entries:
            for entry in entries:
                if not entry.name.startswith(prefix) or not entry.is_dir():
                    continue
                suffix = entry.name[len(prefix):]
                if not suffix.isdigit():
                    continue
                lane_dir = pathlib.Path(entry.path)
                outcome_path = lane_dir / "outcome.json"
                legacy_path = self.scratch_root / f"{entry.name}-outcome.json"
                if not outcome_path.exists() and legacy_path.exists():
                    outcome_path = legacy_path  # pre-P1: <repo>-<issue>-outcome.json (list)
                if outcome_path.exists():
                    try:
                        data = json.loads(outcome_path.read_text(encoding="utf-8"))
                        if isinstance(data, list):
                            data = data[-1] if data else None
                        if not isinstance(data, dict):
                            raise TypeError("outcome payload is not an object")
                        entry_data = LaneOutcome(
                            **{k: v for k, v in data.items() if k in LANE_FIELDS}
                        ).compact()
                    except (ValueError, TypeError):
                        entry_data = {
                            "repo": self.repo_name,
                            "issue": int(suffix),
                            "status": "UNREADABLE",
                        }
                    mtime = outcome_path.stat().st_mtime
                else:
                    draft = lane_dir / "AGENT_BRIEF_DRAFT.md"
                    status = (
                        "RUNNING_OR_ABANDONED"
                        if (lane_dir / "AGENT_BRIEF.md").exists()
                        else ("TRIAGED" if draft.exists() else "UNKNOWN")
                    )
                    entry_data = {
                        "repo": self.repo_name,
                        "issue": int(suffix),
                        "status": status,
                    }
                    mtime = entry.stat().st_mtime
                lanes.append((mtime, entry_data))
        return [item[1] for item in heapq.nlargest(limit, lanes, key=lambda item: item[0])]

    def _fetch_triage_issue_snapshot(self, issue_number: int) -> str:
        """Best-effort snapshot embedded in TRIAGE_BRIEF.md (degrades to empty, never raises).

        Shares the per-invocation ``gh issue view`` cache with ``fetch_issue`` so the same
        issue is queried at most once.
        """
        try:
            data = self._gh_issue_view(issue_number)
        except Exception:  # noqa: BLE001 - snapshot is optional; triage still runs
            return ""
        return summarize_issue_snapshot(data, issue_number)

    def _launch_triage(
        self, number: int, pane_ids: list[str]
    ) -> dict[str, Any]:
        """Prepare one triage lane and launch its pane (never raises for per-issue faults)."""
        lane_dir = self.scratch_root / f"{self.repo_name}-{number}"
        brief = lane_dir / "TRIAGE_BRIEF.md"
        draft = lane_dir / "AGENT_BRIEF_DRAFT.md"
        lane_dir.mkdir(parents=True, exist_ok=True)
        tmp_dir = lane_dir / "tmp"
        tmp_dir.mkdir(exist_ok=True)
        self._clear_stale_artifacts(lane_dir)
        launch_ts = time.time()
        snapshot = self._fetch_triage_issue_snapshot(number)
        brief.write_text(
            render_triage_brief(
                repo_name=self.repo_name,
                gh_repo=self.gh_repo,
                issue_number=number,
                repo_path=self.repo_path,
                draft_path=draft,
                issue_snapshot=snapshot,
            ),
            encoding="utf-8",
        )
        opencode_model = os.environ.get("OPENCODE_MODEL", "").strip() or OPENCODE_MODEL
        model_args = ["--model", opencode_model] if opencode_model else []
        cmd = [
            HC_BIN,
            "run",
            "--bg",
            "--json",
            *self._hc_parent_args(),
            "--name",
            format_herdr_pane_name(self.repo_name, number, "triage"),
            "--cwd",
            str(self.repo_path),
            "--label",
            f"repo={self.repo_name}",
            "--label",
            f"issue={number}",
            "--label",
            "role=triage",
            "--",
            "env",
            f"TMPDIR={tmp_dir}",
            OPENCODE_BIN,
            "run",
            "--standalone",
            "--agent",
            "triage",
            *model_args,
            "--file",
            str(brief),
            "--title",
            f"{self.repo_name}-#{number} triage",
            f"Execute the attached {brief.name} and write the draft Agent Brief to {draft}.",
        ]
        try:
            res = self.runner(cmd, timeout=self.command_timeout)
        except Exception as exc:  # noqa: BLE001 - one bad launch must not abort the batch
            return {
                "kind": "result",
                "number": number,
                "result": {
                    "issue": number,
                    "status": "FAILED",
                    "reason": f"triage_launch_failed ({type(exc).__name__}: {exc})",
                },
            }
        if res.returncode != 0:
            return {
                "kind": "result",
                "number": number,
                "result": {
                    "issue": number,
                    "status": "FAILED",
                    "reason": "triage_launch_failed",
                },
            }
        try:
            pane_id = parse_hc_run_id(res.stdout)
        except BlockedError as exc:
            return {
                "kind": "result",
                "number": number,
                "result": {
                    "issue": number,
                    "status": "FAILED",
                    "reason": f"triage_pane_id_unparsed ({exc.code})",
                },
            }
        pane_ids.append(pane_id)
        return {
            "kind": "launched",
            "number": number,
            "pane_id": pane_id,
            "draft": draft,
            "lane_dir": lane_dir,
            "launch_ts": launch_ts,
        }

    def _reap_triage(
        self, meta: dict[str, Any], pane_ids: list[str]
    ) -> dict[str, Any]:
        """Wait for one launched triage pane, validate its draft and always clean the pane."""
        number = int(meta["number"])
        pane_id = str(meta["pane_id"])
        draft: pathlib.Path = meta["draft"]
        lane_dir: pathlib.Path = meta["lane_dir"]
        launch_ts: float = meta["launch_ts"]
        try:
            ended_ok, detail = self._wait_pane(
                pane_id,
                timeout=self.timeout_worker,
                stall_timeout=self.stall_timeout,
            )
            if draft.exists() and _is_fresh(draft, launch_ts) and draft.read_text(encoding="utf-8").strip():
                return {
                    "issue": number,
                    "status": "DRAFTED",
                    "draft": str(draft),
                    **validate_brief_draft(draft.read_text(encoding="utf-8")),
                }
            tail_path = lane_dir / "triage_tail.txt"
            tail_path.write_text(
                self.runner(
                    [HC_BIN, "read", pane_id, "--lines", "80"],
                    timeout=self.command_timeout,
                ).stdout
                or "",
                encoding="utf-8",
            )
            reason = f"no_draft ({detail}); tail={tail_path}"
            return {
                "issue": number,
                "status": "FAILED",
                "reason": reason,
                "tail": extract_tail_excerpt(reason),
            }
        except Exception as exc:  # noqa: BLE001 - isolation: one issue never aborts the batch
            return {
                "issue": number,
                "status": "FAILED",
                "reason": f"triage_internal_error ({type(exc).__name__}: {exc})",
            }
        finally:
            self._cleanup_single_pane(pane_id, pane_ids)

    def run_triage(self, issues: list[int]) -> list[dict[str, Any]]:
        """Stage 1: sliding-window read-only OpenCode triage panes (cap = MAX_PARALLEL_TRIAGE).

        Launches up to ``max_parallel_triage`` panes before waiting, reaps panes as they
        complete (never in launch order), validates each draft deterministically, cleans the
        pane, and backfills the next issue. A single issue failure is isolated; results are
        returned in the caller's original issue order.
        """
        if not issues:
            return []
        if self.dry_run:
            return [
                {
                    "issue": number,
                    "status": "DRY_RUN",
                    "brief": str(self.scratch_root / f"{self.repo_name}-{number}" / "TRIAGE_BRIEF.md"),
                    "draft": str(
                        self.scratch_root / f"{self.repo_name}-{number}" / "AGENT_BRIEF_DRAFT.md"
                    ),
                }
                for number in issues
            ]

        try:
            self._preflight_environment(require_precommit=False)
        except BlockedError as exc:
            return [
                {
                    "issue": number,
                    "status": "FAILED",
                    "reason": f"{exc.code}: {exc.detail}",
                }
                for number in issues
            ]

        results: dict[int, dict[str, Any]] = {}
        pending = deque(issues)
        pane_ids: list[str] = []
        live: dict[Any, dict[str, Any]] = {}
        pool = ThreadPoolExecutor(max_workers=self.max_parallel_triage)
        try:
            # Fill the window synchronously first so N panes are launched before any wait.
            initial: list[dict[str, Any]] = []
            while pending and len(initial) < self.max_parallel_triage:
                meta = self._launch_triage(pending.popleft(), pane_ids)
                if meta["kind"] == "result":
                    results[int(meta["number"])] = meta["result"]
                    continue
                initial.append(meta)
            for meta in initial:
                live[pool.submit(self._reap_triage, meta, pane_ids)] = meta
            while live:
                done, _ = wait(list(live), return_when=FIRST_COMPLETED)
                for future in done:
                    meta = live.pop(future)
                    try:
                        results[int(meta["number"])] = future.result()
                    except Exception as exc:  # noqa: BLE001 - never surface per-issue faults
                        results[int(meta["number"])] = {
                            "issue": int(meta["number"]),
                            "status": "FAILED",
                            "reason": f"triage_internal_error ({type(exc).__name__}: {exc})",
                        }
                while pending and len(live) < self.max_parallel_triage:
                    meta = self._launch_triage(pending.popleft(), pane_ids)
                    if meta["kind"] == "result":
                        results[int(meta["number"])] = meta["result"]
                        continue
                    live[pool.submit(self._reap_triage, meta, pane_ids)] = meta
        finally:
            pool.shutdown(wait=False, cancel_futures=True)
            self._cleanup_panes(pane_ids)
        return [results[number] for number in issues if number in results]

    def _skipped_outcome(self, issue_num: int, halted_by: int) -> LaneOutcome:
        """Account for an Issue the halted chain never started (no worktree/pane/git/gh)."""
        return LaneOutcome(
            issue=issue_num,
            repo_name=self.repo_name,
            chain=self.chain_override or f"chain-{issue_num}",
            status="SKIPPED",
            tier="hold",
            verify_mode="dev",
            worktree_state="not_created",
            issue_state="unfetched",
            reason=f"chain_halted_by:{halted_by}",
            next_action="not started (chain halted)",
            base=self.base,
        )

    def run_chain(self, issues: list[int]) -> list[LaneOutcome]:
        outcomes: list[LaneOutcome] = []
        stacked_base: str | None = None
        halted_by: int | None = None
        for idx, issue_num in enumerate(issues):
            if halted_by is not None:
                skipped = self._skipped_outcome(issue_num, halted_by)
                outcomes.append(skipped)
                self._persist_outcome(skipped)
                continue
            next_issue = issues[idx + 1] if idx + 1 < len(issues) else None
            outcome = self.run_issue(
                issue_num,
                next_issue=next_issue,
                base_override=stacked_base,
                force_hold_reason=f"stacked_on:{stacked_base}" if stacked_base else None,
                handled_issues=set(issues[:idx]),
            )
            outcomes.append(outcome)
            self._persist_outcome(outcome)
            if outcome.status == "BLOCKED":
                halted_by = issue_num
                continue
            if outcome.status == "MERGE_READY":
                if self.stack_on_hold and outcome.branch and next_issue is not None:
                    stacked_base = outcome.branch
                    continue
                halted_by = issue_num
        return outcomes


def _exit_code(outcomes: list[LaneOutcome]) -> int:
    if any(o.infra_error for o in outcomes):
        return EXIT_INFRA
    if any(o.status == "BLOCKED" for o in outcomes):
        return EXIT_BLOCKED
    if any(o.status == "MERGE_READY" for o in outcomes):
        return EXIT_MERGE_READY
    return EXIT_OK


def _synthetic_error_outcome(
    *, nums: list[int], runner: LaneRunner | None, chain_name: str | None, exc: BaseException
) -> LaneOutcome:
    return LaneOutcome(
        issue=nums[0] if nums else 0,
        repo_name=runner.repo_name if runner is not None else "unknown",
        chain=chain_name or (runner.chain_override if runner else None) or "chain",
        status="BLOCKED",
        tier="hold",
        verify_mode="dev",
        reason=f"batch_chain_error: {type(exc).__name__}: {exc}",
        next_action="AGY/Owner triage required; batch chain halted",
        failed_stage="batch",
        infra_error=True,
    )


def _chain_repo_key(runner: Any, idx: int) -> str:
    """Identity used to serialise chains that mutate the same repository.

    A lane chain advances ``origin/dev`` and performs worktree/merge/closeout mutations in
    one repository, so two chains targeting that same repo must never overlap. Chains on
    different repositories may run in parallel. Prefer the resolved ``repo_path``; fall
    back to ``repo_name``/index for lightweight test doubles that expose neither path.
    """
    repo_path = getattr(runner, "repo_path", None)
    if repo_path:
        return f"path:{pathlib.Path(repo_path).resolve()}"
    repo_name = getattr(runner, "repo_name", None)
    if repo_name:
        return f"name:{repo_name}"
    return f"chain:{idx}"


def _execute_chains(
    make_runner: Callable[[str | None], LaneRunner],
    chains: list[tuple[str | None, list[int]]],
) -> list[LaneOutcome]:
    """Run chains concurrently across repos, serialising chains that share a repository.

    Each repository's chains run in their declared order: earlier chains can fast-forward
    or mutate the base before the next worktree is created, so the successor always sees
    the updated ``origin/dev``. Distinct repositories still run in parallel (capped at
    ``MAX_PARALLEL_CHAINS``). One failing chain never discards the others.
    """
    if not chains:
        return []
    results: dict[int, list[LaneOutcome]] = {}
    groups: dict[str, list[tuple[int, list[int], LaneRunner, str | None]]] = {}
    for idx, (name, nums) in enumerate(chains):
        try:
            runner = make_runner(name)
        except Exception as exc:  # noqa: BLE001 - surface as a per-chain outcome
            results[idx] = [
                _synthetic_error_outcome(nums=nums, runner=None, chain_name=name, exc=exc)
            ]
            continue
        groups.setdefault(_chain_repo_key(runner, idx), []).append((idx, nums, runner, name))

    def _run_repo_group(
        items: list[tuple[int, list[int], LaneRunner, str | None]],
    ) -> list[tuple[int, list[LaneOutcome]]]:
        """Execute one repository's chains sequentially, isolating per-chain faults."""
        group_results: list[tuple[int, list[LaneOutcome]]] = []
        for idx, nums, runner, name in items:
            try:
                group_results.append((idx, runner.run_chain(nums)))
            except Exception as exc:  # noqa: BLE001
                group_results.append(
                    (
                        idx,
                        [
                            _synthetic_error_outcome(
                                nums=nums, runner=runner, chain_name=name, exc=exc
                            )
                        ],
                    )
                )
        return group_results

    workers = max(1, min(MAX_PARALLEL_CHAINS, len(groups)))
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = [pool.submit(_run_repo_group, items) for items in groups.values()]
        for future in as_completed(futures):
            for idx, outcomes in future.result():
                results[idx] = outcomes
    return [outcome for idx in sorted(results) for outcome in results[idx]]

