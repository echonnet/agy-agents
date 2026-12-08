"""Immutable configuration, regexes and limits shared by every lane_runner module.

No I/O happens at import time: this module only assembles paths, compiled patterns,
timeouts and the exit-code constants used by the CLI and runner.
"""

from __future__ import annotations

import os
import pathlib
import re
import shutil


def _env_path(env_var: str, fallback: pathlib.Path) -> pathlib.Path:
    raw = os.environ.get(env_var, "").strip()
    return pathlib.Path(raw).expanduser() if raw else fallback


def _resolve_bin(name: str, env_var: str) -> str:
    override = os.environ.get(env_var, "").strip()
    if override:
        return str(pathlib.Path(override).expanduser())
    found = shutil.which(name)
    if found:
        return found
    return str(pathlib.Path.home() / ".local" / "bin" / name)


# Parameterized binary, SSOT script, and workspace paths.
AGENTS_HOME = _env_path("AGENTS_HOME", pathlib.Path.home() / ".agents")
AGY_HARNESS_ROOT = _env_path("AGY_HARNESS_ROOT", pathlib.Path(__file__).resolve().parents[2])
HC_BIN = _resolve_bin("hc", "HC_BIN")
OPENCODE_BIN = _resolve_bin("opencode", "OPENCODE_BIN")
CODEX_REVIEW_MODEL = os.environ.get("CODEX_REVIEW_MODEL", "").strip() or "gpt-5"
CODEX_FALLBACK_MODEL = (
    os.environ.get("CODEX_FALLBACK_MODEL", "").strip()
    or os.environ.get("CODEX_FALLBACK_PROFILE", "").strip()
    or "gpt-5-mini"
)
OPENCODE_MODEL = os.environ.get("OPENCODE_MODEL", "").strip()
OPENCODE_REVIEW_MODEL = os.environ.get("OPENCODE_REVIEW_MODEL", "").strip()
CODEX_REVIEW_STATUS = os.environ.get("CODEX_REVIEW_STATUS", "").strip() or str(
    AGENTS_HOME / "scripts" / "codex_review_status.py"
)
LANE_CLOSEOUT = os.environ.get("LANE_CLOSEOUT", "").strip() or str(
    AGENTS_HOME / "scripts" / "lane-closeout.sh"
)
DEFAULT_WORKTREES_ROOT = _env_path("AGY_WORKTREES_ROOT", pathlib.Path.home() / "worktrees")
DEFAULT_SCRATCH_ROOT = _env_path("AGY_SCRATCH_ROOT", AGY_HARNESS_ROOT / "logs" / "lanes")
HANDS_OFF_GLOBS_ENV = "AGY_HANDS_OFF_GLOBS"

FULL_SHA_RE = re.compile(r"^(?:[0-9a-fA-F]{40}|[0-9a-fA-F]{64})$")
ANSI_ESCAPE_RE = re.compile(r"\x1b\[[0-9;?]*[ -/]*[@-~]")
# lane-closeout.sh emits this structured stderr line when a requested --ff-sync could
# not run (dirty primary, wrong branch, no origin). The lane runner must surface it in
# outcome.json instead of silently reporting a successful closeout.
CLOSEOUT_FF_SYNC_SKIP_PREFIX = "WARN_FF_SYNC_SKIPPED"
PROTECTED_BRANCHES = frozenset({"main", "master", "dev"})
SETTLEMENT_ARTIFACT_GLOB = "WRITER_SETTLEMENT*.md"
INLINE_DIFF_MAX_BYTES = 20 * 1024
DEFAULT_TIMEOUT_WORKER = 900  # seconds before worker pane wait times out (guarded by stall watchdog)
DEFAULT_STALL_TIMEOUT = 300  # seconds of unchanged pane output before a worker is declared stalled
BRIEF_DRAFT_MAX_BYTES = 1500
BRIEF_DRAFT_MAX_LINES = 25
ISSUE_BODY_REVIEW_MAX_CHARS = 12000
WAIT_CHUNK_SECONDS = 60
MAX_PARALLEL_CHAINS = 3
MAX_PARALLEL_TRIAGE = 4
STALL_SNAPSHOT_LINES = 60
WORKER_BRIEF_MAX_CHARS = 60000
DEFAULT_STATUS_LIMIT = 20
# Only these `hc wait --json` reasons prove a clean pane exit. Any other reason
# (error/killed/unknown/empty) is a hard failure and must never look like success.
# Note: `reason="status"` requires verifying the pane's actual status against
# `PANE_SETTLED_STATUSES` (or confirming exit via `hc get --json`).
PANE_SUCCESS_REASONS = frozenset({"ended", "exited", "exit", "completed", "finished", "done"})
# Herdr `hc wait --json` `status` / `hc get --json` `status.state` values that prove a
# pane settled cleanly at an idle/done/terminated state. Active (`working`/`running`),
# `blocked`, `error` and unknown statuses must stay fail-closed.
PANE_SETTLED_STATUSES = frozenset(
    {"idle", "waiting", "done", "ended", "exited", "completed", "finished", "stopped"}
)
# A sanitized R1 findings blob shorter than this fraction of the raw output means the
# scrubber ate real content; the lane must fall back to the original text.
R1_FINDINGS_STRIP_MIN_RATIO = 0.10
# Canonical per-lane telemetry keys (no other stage may appear in timings_ms).
TELEMETRY_STAGES = frozenset(
    {
        "admission",
        "worktree",
        "resume",
        "writer_r1",
        "review_r1",
        "writer_r2",
        "review_r2",
        "verify_commit",
        "guards",
        "publish",
        "merge",
        "closeout",
    }
)

# --- Wave 1 hardening constants (single source, tests may monkeypatch/override) ---
GIT_LOCK_FILENAME = "lane-run.lock"
MERGE_LOCK_FILENAME = "lane-merge.lock"
GIT_LOCK_TIMEOUT_DEFAULT = 120  # --git-lock-timeout default (seconds)
GIT_LOCK_POLL_SECONDS = 0.05
DEFAULT_COMMAND_TIMEOUT = 600  # explicit timeout for every external command
REVIEW_INITIAL_TAIL_LINES = 250
REVIEW_REREAD_TAIL_LINES = 600
VERDICT_MAX_LINE_GAP = 6  # max intervening lines between the four verdict keys
USAGE_LIMIT_TAIL_LINES = 20  # only the tail is scanned for quota exhaustion
USAGE_LIMIT_ECHO_MIN_CHARS = 8  # ignore shorter echo fragments (too ambiguous)
MERGE_MAX_ATTEMPTS = 3
MERGE_BACKOFF_SECONDS = 2.0  # base exponential backoff; patched to 0 in tests
PROTECTED_BASE_BRANCHES = frozenset({"main", "master"})
# Only these explicit gh messages confirm "no PR exists" (safe to create). A generic
# "not found" must stay fail-closed so permission errors never authorise a new PR.
PR_ABSENT_MARKERS: tuple[str, ...] = (
    "no pull requests found",
    "no pull request found",
)
# `hc get <pane> --json` states that prove a pane actually terminated. A non-zero
# `hc wait` exit is NOT such proof: IPC/CLI/network errors leave the pane alive, so
# only `hc get` may authorise a quota-death fallback in that case.
PANE_ENDED_STATES = frozenset({"ended", "exited", "finished"})
# Only these git push --delete messages confirm the remote ref is already absent;
# any other non-zero push stays fail-closed.
REMOTE_BRANCH_ABSENT_MARKERS: tuple[str, ...] = (
    "remote ref does not exist",
)

EXIT_OK = 0
EXIT_BLOCKED = 1
EXIT_MERGE_READY = 2
EXIT_USAGE = 3
EXIT_INFRA = 4

HC_ID_SAFE_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]*$")
GH_REPO_SAFE_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]*/[A-Za-z0-9][A-Za-z0-9_.-]*$")
CONTROL_CHARS_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")

REVIEW_VERDICT_KEYS: tuple[str, ...] = (
    "STANDARDS_VERDICT",
    "SPEC_VERDICT",
    "UNRESOLVED_FINDINGS",
    "REVIEWED_SHA",
)
VALID_VERDICT_TOKENS = frozenset({"APPROVE", "REJECT", "INCONCLUSIVE"})

# Any touched path matching these patterns forces Fail-Closed downgrade: auto -> hold.
# Aligned with AGENTS.md §3 governance boundaries: CI/hooks, DB schema/migrations,
# security/auth, runtime config SSOT, model routing and skill registry files.
HIGH_RISK_PATH_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"^\.github/workflows/", re.IGNORECASE),
    re.compile(r"(^|/)\.githooks/", re.IGNORECASE),
    re.compile(r"(^|/)(migrations?|alembic)/", re.IGNORECASE),
    re.compile(r"(^|/)schema\.sql$", re.IGNORECASE),
    re.compile(r"(^|/)(security|auth|secrets?|permissions?)(/|\.)", re.IGNORECASE),
    re.compile(r"(^|/)opencode\.json$", re.IGNORECASE),
    re.compile(r"(^|/)codex_review_status\.py$", re.IGNORECASE),
    re.compile(r"(^|/)scripts/local-ci\.sh$", re.IGNORECASE),
    re.compile(r"(^|/)scripts/install-git-hooks\.sh$", re.IGNORECASE),
    re.compile(r"\.sql$", re.IGNORECASE),
    re.compile(r"(^|/)alembic\.ini$", re.IGNORECASE),
    re.compile(r"(^|/)prisma/schema\.prisma$", re.IGNORECASE),
    re.compile(r"(^|/)\.gitmodules$", re.IGNORECASE),
    re.compile(r"(^|/)(settings|hooks|config)\.json$", re.IGNORECASE),
)

# Live/production default-activation guard: any ADDED (non-comment) diff line matching
# these forces auto -> hold. Detection only; this file never mutates runtime state.
LIVE_ACTIVATION_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"LIVE_MODE\s*=\s*[\"']?(?:true|1|yes|on)\b", re.IGNORECASE),
    re.compile(r"PRODUCTION_MODE\s*=\s*[\"']?(?:true|1|yes|on)\b", re.IGNORECASE),
    re.compile(r"ENABLE_LIVE(?:_MODE)?\s*=\s*[\"']?(?:true|1|yes|on)\b", re.IGNORECASE),
    re.compile(r"LIVE\s*=\s*[\"']?(?:true|1|yes|on)\b", re.IGNORECASE),
)
_COMMENT_LINE_PREFIXES = ("#", "//", ";", "/*", "*", "<!--", "--")
_TYPECHANGE_STATUS = "T"

# Brief authority: only these GitHub authorAssociation values may define a Brief.
TRUSTED_AUTHOR_ASSOCIATIONS = frozenset({"OWNER", "MEMBER", "COLLABORATOR"})
BRIEF_AUTHORITY_FIELDS: tuple[str, ...] = ("tier", "verify", "test_seam", "chain")
PLACEHOLDER_TEST_SEAMS = frozenset(
    {"tbd", "tba", "n/a", "na", "none", "see issue", "-", "待補"}
)
AGENT_BRIEF_HEADING_RE = re.compile(r"^##\s+Agent\s+Brief\b", re.IGNORECASE | re.MULTILINE)
LABEL_VALUE_MAX_LEN = 64


USAGE_LIMIT_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"usage\s+limit", re.IGNORECASE),
    re.compile(r"plan_usage_limit", re.IGNORECASE),
    re.compile(r"quota\s+exceeded", re.IGNORECASE),
    re.compile(r"hit\s+your\s+.*limit", re.IGNORECASE),
    re.compile(r"rate[_\s-]*limit[_\s-]*exceeded", re.IGNORECASE),
)


TAIL_EXCERPT_CHARS = 300
TAIL_PATH_RE = re.compile(r"\b(?:tail|raw)=(\S+)")


HERDR_NAME_MAX_LEN = 32


# `gh api` reports an unknown route as an explicit HTTP status, e.g.
# "gh: Not Found (HTTP 404)". Only that exact 404 signal may be read as
# "endpoint unavailable"; a stray "404"/"Not Found" inside another error must
# never bypass the fail-closed dependency gate.
API_404_STATUS_RE = re.compile(
    r"\bhttp(?:/[\d.]+)?\s+404\b|\b404\s*:\s*not\s+found\b",
    re.IGNORECASE,
)
HTTP_STATUS_RE = re.compile(r"\bhttp(?:/[\d.]+)?\s+(\d{3})\b", re.IGNORECASE)


_ECHO_PREFIX_RE = re.compile(r"^(?:[›❯│└├]\s*)")
# File-read gutters (``  42: text``) are content echoes, never a CLI status line.
_FILE_GUTTER_RE = re.compile(r"^\d+\s*[:|]\s+")
# Unified-diff structure. A run that starts with ``diff --git`` is skipped until a line
# that is not diff syntax, so ``+quota exceeded`` / context lines cannot trip detection.
_DIFF_HEADER_RE = re.compile(r"^diff --git ")
_DIFF_BODY_RE = re.compile(r"^(?:index |--- |\+\+\+ |@@|\\|[-+ ])")


CHANGELOG_NEGATION_RE = re.compile(
    r"(?:\b(?:no|not|never|zero|forbidden|forbid|exclude|skip|without|avoid|don't|do\s+not)\b|不|免|禁|勿|非|無需|不要)",
    re.IGNORECASE,
)

