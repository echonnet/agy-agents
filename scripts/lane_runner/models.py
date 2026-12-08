"""Dataclasses and value objects exchanged across lane_runner modules."""

from __future__ import annotations

import dataclasses
import json
import os
import pathlib
from collections.abc import Callable
from typing import Any

@dataclasses.dataclass
class BriefFields:
    """Single authoritative parse of an ``## Agent Brief`` body/comment."""

    priority: str | None
    chain: str | None
    tier: str | None
    tier_token: str | None
    tier_valid: bool
    verify: str | None
    verify_valid: bool
    verify_raw: str | None
    test_seam: str | None
    skills: str | None
    conflicts: tuple[str, ...] = ()


@dataclasses.dataclass
class RawDiffEntry:
    """One ``git diff --raw -z -M`` entry: modes, status, and path(s)."""

    old_mode: str
    new_mode: str
    status: str
    paths: tuple[str, ...]


@dataclasses.dataclass
class CommandResult:
    returncode: int
    stdout: str
    stderr: str


CommandRunner = Callable[..., CommandResult]


@dataclasses.dataclass
class IssueSpec:
    number: int
    title: str
    labels: list[str]
    agent_brief: str
    priority: str
    chain: str
    tier: str  # "auto" | "hold"
    tier_reason: str
    verify_mode: str  # "dev" | "runtime"
    skills: str
    intent_slug: str
    is_bug: bool
    issue_body: str = ""


@dataclasses.dataclass
class ReviewVerdict:
    standards: str
    spec: str
    unresolved: int
    reviewed_sha: str
    context: str  # "primary" | "fallback"
    reviewer_model: str
    raw_output: str
    primary_exhaustion_evidence: str | None = None


@dataclasses.dataclass
class ExistingPR:
    state: str  # "OPEN" | "MERGED" | "CLOSED"
    number: int | None = None
    url: str | None = None
    base_ref: str | None = None


def _atomic_write_json(path: pathlib.Path, payload: Any) -> None:
    """Write JSON via `<name>.tmp` + os.replace so readers never see a half-written file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_name(path.name + ".tmp")
    tmp_path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    os.replace(tmp_path, path)


@dataclasses.dataclass
class LaneOutcome:
    issue: int
    repo_name: str
    chain: str
    status: str  # "MERGED" | "MERGE_READY" | "BLOCKED" | "DRY_RUN"
    tier: str
    verify_mode: str
    pr_url: str | None = None
    pr_number: int | None = None
    branch: str | None = None
    commit_sha: str | None = None
    review_context: str = "none"
    reviewer_model: str = "none"
    review_rounds: int = 0
    unresolved_findings: int = 0
    worktree_state: str = "none"
    issue_state: str = "open"
    reason: str = "ok"
    next_action: str = "done"
    dry_run_steps: list[str] = dataclasses.field(default_factory=list)
    failed_stage: str | None = None
    scratch_dir: str | None = None
    tail_excerpt: str | None = None
    stage: str | None = None
    active_pane: str | None = None
    resumed_at: str | None = None
    infra_error: bool = False
    base: str | None = None
    label_sync_error: str | None = None
    closeout_warning: str | None = None
    timings_ms: dict[str, int] = dataclasses.field(default_factory=dict)

    def format_card(self) -> str:
        short_sha = (self.commit_sha or "none")[:12]
        pr_display = self.pr_url or "none"
        lines = [
            f"[LANE {self.status}] {self.repo_name}#{self.issue} | Chain: {self.chain} | Tier: {self.tier} | Verify: {self.verify_mode}",
            f"PR: {pr_display} | SHA: {short_sha} | Review: {self.review_context}/{self.reviewer_model} (R{self.review_rounds}, unresolved={self.unresolved_findings})",
            f"Worktree: {self.worktree_state} | Issue: {self.issue_state}",
            f"Reason: {self.reason}",
            f"Next: {self.next_action}",
        ]
        if self.failed_stage:
            lines.append(f"Failed stage: {self.failed_stage} | Scratch: {self.scratch_dir}")
        if self.tail_excerpt:
            lines.append(f"Tail: {self.tail_excerpt}")
        return "\n".join(lines)

    def compact(self) -> dict[str, Any]:
        """Minimal per-lane digest for `--compact` (AGY reads only this)."""
        data: dict[str, Any] = {
            "repo": self.repo_name,
            "issue": self.issue,
            "chain": self.chain,
            "status": self.status,
            "tier": self.tier,
            "pr": self.pr_number,
            "sha": (self.commit_sha or "")[:12] or None,
            "rounds": self.review_rounds,
            "reason": self.reason[:240],
            "next": self.next_action,
        }
        if self.failed_stage:
            data["failed_stage"] = self.failed_stage
            data["scratch_dir"] = self.scratch_dir
        if self.tail_excerpt:
            data["tail"] = self.tail_excerpt
        if self.stage:
            data["stage"] = self.stage
        if self.active_pane:
            data["active_pane"] = self.active_pane
        if self.resumed_at:
            data["resumed_at"] = self.resumed_at
        if self.closeout_warning:
            data["closeout_warning"] = self.closeout_warning
        return data


# Module-level field set so `status_digest` never recomputes dataclass fields.
LANE_FIELDS = frozenset(field.name for field in dataclasses.fields(LaneOutcome))


@dataclasses.dataclass
class LaneContext:
    """Mutable execution state for a single Issue inside one lane run."""

    spec: IssueSpec
    repo_name: str
    repo_path: pathlib.Path
    worktree: pathlib.Path
    branch: str
    effective_base: str
    scratch_dir: pathlib.Path
    tier: str
    tier_reason: str
    pane_ids: list[str] = dataclasses.field(default_factory=list)
    stage: str = "admission"
    timings: dict[str, int] = dataclasses.field(default_factory=dict)
    base_sha: str | None = None
    resume: bool = False
    resumed: bool = False
    resumed_settlement: dict[str, str] | None = None
    settlement: dict[str, str] | None = None
    worktree_created: bool = False
    r1_sha: str | None = None
    r2_sha: str | None = None
    final_sha: str | None = None
    final_round: int = 0
    verdict: ReviewVerdict | None = None
    needs_r2: bool = False
    r1_findings_text: str | None = None
    patches: dict[int, str] = dataclasses.field(default_factory=dict)
    diff_stats: dict[int, str | None] = dataclasses.field(default_factory=dict)
    pr_number: int | None = None
    pr_url: str | None = None
    issue_state: str = "open"
    notes: list[str] = dataclasses.field(default_factory=list)
    # Per-run caches (aliased to the LaneRunner maps): fetch keys, git query results
    # keyed by (worktree, stage, argv), and shared `gh issue view` payloads.
    fetch_cache: set[tuple[str, str]] = dataclasses.field(default_factory=set)
    git_cache: dict[tuple[str, str, tuple[str, ...]], Any] = dataclasses.field(
        default_factory=dict
    )
    issue_snapshot_cache: dict[int, dict[str, Any]] = dataclasses.field(default_factory=dict)

    @property
    def head_sha(self) -> str | None:
        return self.r2_sha or self.r1_sha or self.base_sha


@dataclasses.dataclass
class PlannedStep:
    """One ordered phase of the lane plan (shared by --dry-run and execution)."""

    name: str
    description: str

