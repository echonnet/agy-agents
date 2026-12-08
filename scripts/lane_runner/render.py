"""Deterministic prompt/brief renderers and prompt-budget helpers.

All renderers are pure string builders: identical inputs yield byte-identical output
(no timestamps, PIDs or random values). File reads are limited to the explicit
R1-findings reference passed by the caller.
"""

from __future__ import annotations

import pathlib
import re
from typing import Any

from .constants import (
    BRIEF_DRAFT_MAX_BYTES,
    BRIEF_DRAFT_MAX_LINES,
    CHANGELOG_NEGATION_RE,
    INLINE_DIFF_MAX_BYTES,
    ISSUE_BODY_REVIEW_MAX_CHARS,
    WORKER_BRIEF_MAX_CHARS,
)
from .models import IssueSpec, ReviewVerdict
from .parsing import (
    AGENT_BRIEF_HEADING_RE,
    _extract_brief_field,
    is_placeholder_test_seam,
    parse_brief_fields,
    strip_markdown_fences,
)

# ANSI CSI / OSC / single-character escapes. CSI is the common TUI repaint form; OSC
# carries window titles / hyperlinks. Both must vanish before content fingerprinting.
_ANSI_SEQ_RE = re.compile(
    r"\x1b(?:\[[0-?]*[ -/]*[@-~]|\][^\x07\x1b]*(?:\x07|\x1b\\)|[@-_])"
)
_DECORATIVE_RE = re.compile(
    r"^[\s\-=_*~·•─━│┃┌┐└┘├┤┬┴┼╭╮╰╯═║╔╗╚╝╠╣╦╩╬▁▔▏▕]+$"
)
_SPINNER_RE = re.compile(r"^[\u2800-\u28ff|/\\]\s+\S")
_SPINNER_WORD_RE = re.compile(
    r"^(?:thinking|working|running|loading|waiting|generating|reviewing)[\s.…]*$",
    re.IGNORECASE,
)
_FOOTER_MARKERS = (
    "esc to interrupt",
    "for shortcuts",
    "f2 to view",
    "? for shortcuts",
    "ctrl+c to",
    "tokens",
)
_FOOTER_LINE_RES = (
    re.compile(r"^\s*[⚠!]\s*\d+\s+warnings?\b", re.IGNORECASE),
    re.compile(r"^\s*\d{1,3}%\s*$"),
    re.compile(r"^\s*[·•]\s*$"),
    re.compile(r"^\s*\d+(?:\.\d+)?k?\s+tokens?\b", re.IGNORECASE),
)


def _line_fence_marker(stripped: str) -> str | None:
    match = re.match(r"^(```+|~~~+)", stripped)
    if not match:
        return None
    return match.group(1)


def _visible_cr_segment(line: str) -> str:
    """Return the visible tail after terminal CR overwrites (carriage returns)."""
    if "\r" not in line:
        return line
    for segment in reversed(line.split("\r")):
        if segment.strip():
            return segment
    return ""


def _is_chrome_line(stripped: str) -> bool:
    """Spinner / decorative-border lines that carry no review content anywhere."""
    return bool(
        _SPINNER_RE.match(stripped)
        or _SPINNER_WORD_RE.match(stripped)
        or _DECORATIVE_RE.match(stripped)
    )


def _is_footer_line(line: str) -> bool:
    """Static TUI footer line (status bar, model/token counters, shortcut hints)."""
    stripped = line.strip()
    if not stripped:
        return True
    lowered = stripped.lower()
    if any(marker in lowered for marker in _FOOTER_MARKERS):
        return True
    if _is_chrome_line(stripped):
        return True
    return any(pattern.match(stripped) for pattern in _FOOTER_LINE_RES)


def strip_tui_chrome(text: str) -> str:
    """Remove ANSI/OSC escapes, CR overwrites, borders and trailing TUI footers.

    Fenced code blocks are preserved verbatim. Fence-external blank lines collapse to a
    single blank line. The function is idempotent and never removes review keys such as
    ``STANDARDS:`` / ``SPEC:`` / ``UNRESOLVED:`` / ``REVIEWED_SHA:``.
    """
    if not text:
        return ""
    lines: list[str] = []
    protected: list[bool] = []
    in_fence = False
    fence_marker = ""
    for raw in text.replace("\r\n", "\n").split("\n"):
        cleaned = _ANSI_SEQ_RE.sub("", _visible_cr_segment(raw))
        stripped = cleaned.strip()
        marker = _line_fence_marker(stripped)
        if marker is not None:
            if not in_fence:
                in_fence = True
                fence_marker = marker[0] * 3
            elif stripped.startswith(fence_marker):
                in_fence = False
                fence_marker = ""
            lines.append(cleaned)
            protected.append(True)
            continue
        if in_fence:
            lines.append(cleaned)
            protected.append(True)
            continue
        if not stripped:
            lines.append("")
            protected.append(False)
            continue
        if _is_chrome_line(stripped):
            continue
        lines.append(cleaned.rstrip())
        protected.append(False)

    collapsed: list[str] = []
    collapsed_protected: list[bool] = []
    for line, is_protected in zip(lines, protected):
        if line == "" and collapsed and collapsed[-1] == "":
            continue
        collapsed.append(line)
        collapsed_protected.append(is_protected)
    # Only contiguous *trailing* footer lines are dropped; never a content line.
    while collapsed:
        last = collapsed[-1]
        if collapsed_protected[-1]:
            break
        if not last.strip() or _is_footer_line(last):
            collapsed.pop()
            collapsed_protected.pop()
            continue
        break
    while collapsed and not collapsed[0].strip():
        collapsed.pop(0)
    return "\n".join(collapsed)


def truncate_fence_balanced(
    text: str,
    max_chars: int,
    marker: str = "... [truncated: kept {kept}/{total} chars]",
) -> str:
    """Truncate ``text`` to ``max_chars`` characters, keeping fenced blocks balanced."""
    if max_chars < 0:
        max_chars = 0
    total = len(text)
    if total <= max_chars:
        return text
    prefix = text[:max_chars]
    in_fence = False
    fence_char = ""
    for line in prefix.split("\n"):
        line_marker = _line_fence_marker(line.lstrip())
        if line_marker is None:
            continue
        if not in_fence:
            in_fence = True
            fence_char = line_marker[0] * 3
        elif line.lstrip().startswith(fence_char):
            in_fence = False
            fence_char = ""
    suffix = ""
    if in_fence:
        suffix = "\n" + fence_char
    try:
        marker_text = marker.format(kept=max_chars, total=total)
    except (KeyError, IndexError, ValueError):
        marker_text = marker
    return f"{prefix}{suffix}\n{marker_text}"


def diff_stat_metrics(diff_stat: str) -> tuple[int, int, int]:
    """Return ``(files_changed, insertions, deletions)`` parsed from ``git diff --stat``."""
    text = diff_stat or ""
    files = insertions = deletions = 0
    last = next((line for line in reversed(text.splitlines()) if line.strip()), "")
    files_match = re.search(r"(\d+)\s+files?\s+changed", last)
    ins_match = re.search(r"(\d+)\s+insertions?\(\+\)", last)
    del_match = re.search(r"(\d+)\s+deletions?\(-\)", last)
    if files_match:
        files = int(files_match.group(1))
    if ins_match:
        insertions = int(ins_match.group(1))
    if del_match:
        deletions = int(del_match.group(1))
    return files, insertions, deletions


def render_worker_brief(
    spec: IssueSpec,
    *,
    repo_name: str,
    branch: str,
    base: str,
    worktree: pathlib.Path,
    settlement_path: pathlib.Path,
) -> str:
    lines = [
        f"# Delivery Brief — {repo_name}#{spec.number}: {spec.title}",
        "",
        f"- **Repo**: `{repo_name}`",
        f"- **Issue**: `#{spec.number}`",
        f"- **Priority**: `{spec.priority}`",
        f"- **Chain**: `{spec.chain}`",
        f"- **Worktree**: `{worktree}`",
        f"- **Branch**: `{branch}` (based on `origin/{base}`)",
        f"- **Prescribed Matt Skills**: `{spec.skills}`",
        "- **Strict Rules**:",
        "  - Work ONLY inside this worktree. Do NOT run `git push`, `gh pr`, `gh issue`, or `git worktree`.",
        "  - Do NOT edit `CHANGELOG.md` (policy forbids routine `dev` PRs from touching `CHANGELOG.md`).",
        "  - Commit all changes cleanly on the feature branch before exiting (working tree MUST be clean).",
        f"  - Write your settlement to `{settlement_path}`:",
        "    - `COMMIT_SHA: <full git HEAD sha (40-char SHA-1 or 64-char SHA-256)>`",
        f"    - `BRANCH: {branch}`",
        "    - `SKILLS_APPLIED: <list>`",
        "    - `SEAMS_TESTED: <list>`",
        "    - `CHECKS: <commands and exit codes>`",
        "    - `GAPS: <none or concise note>`",
        "    - `HOLD_REASON: <none or explicit reason if spec drift / unverified test seam requires Owner hold>`",
        "",
        "---",
        "",
    ]
    issue_body = truncate_fence_balanced(spec.issue_body.strip(), WORKER_BRIEF_MAX_CHARS)
    agent_brief = truncate_fence_balanced(spec.agent_brief, WORKER_BRIEF_MAX_CHARS)
    if spec.issue_body and spec.issue_body.strip() != spec.agent_brief.strip():
        lines.extend(["## GitHub Issue Body (SSOT)", "", issue_body, "", "---", ""])
    lines.extend([agent_brief, ""])
    return "\n".join(lines)


def render_r2_worker_brief(
    spec: IssueSpec,
    *,
    repo_name: str,
    branch: str,
    r1_sha: str,
    r1_findings_path: pathlib.Path,
    settlement_path: pathlib.Path,
) -> str:
    return "\n".join(
        [
            f"# R2 Fix Brief — {repo_name}#{spec.number}: {spec.title}",
            "",
            "You are a **fresh R2 OpenCode worker** fixing ONLY the actionable R1 Codex findings.",
            f"- **Branch**: `{branch}` (current HEAD: `{r1_sha}`)",
            f"- **Sanitized R1 Findings File**: `{r1_findings_path}`",
            "- **Strict Rules**:",
            "  - Read the sanitized R1 findings file (read-only), then address EVERY actionable finding without unrelated refactors.",
            "  - Do NOT edit `CHANGELOG.md`. Do NOT run `git push` or `gh`.",
            "  - Run focused verification checks and commit cleanly on top of the R1 commit.",
            f"  - Write your settlement to `{settlement_path}` (`COMMIT_SHA`, `BRANCH`, `SKILLS_APPLIED`, `SEAMS_TESTED`, `CHECKS`, `GAPS`; optional `HOLD_REASON: <none or explicit reason if spec drift / unverified test seam requires Owner hold>`).",
            "",
        ]
    )


def render_review_brief(
    spec: IssueSpec,
    *,
    round_num: int,
    base_sha: str,
    head_sha: str,
    checks_summary: str,
    diff_text: str,
    diff_patch_path: pathlib.Path | None,
    diff_stat: str | None = None,
    r1_findings_text: str | None = None,
) -> str:
    header = (
        f"# Pinned-SHA Independent Review (R{round_num}) — Issue #{spec.number}: {spec.title}"
    )
    lines = [
        header,
        "",
        f"- **HEAD_SHA**: `{head_sha}`",
        f"- **BASE_SHA**: `{base_sha}`",
        f"- **Checks Reported**: {checks_summary or '(not provided)'}",
        "- **Review Rules (Read-Only)**:",
        "  - Do NOT re-read `AGENTS.md` or run web searches. If the full diff is already inlined below, review it directly without redundant `git diff`/`git log` shell turns.",
        "  - Evaluate BOTH `STANDARDS` (code quality, safety, error handling, tests) and `SPEC` (issue acceptance criteria).",
    ]
    if round_num == 2:
        lines.append(
            "  - **R2 Verification-Only (Strict Convergence)**: Verify ONLY (a) whether the specific R1 findings are materially resolved and (b) whether the R1..R2 delta introduces a concrete correctness, safety, security, or spec-compliance regression. Do NOT raise new nitpicks on untouched R1 hunks or reject over minor stylistic/test-helper preferences that do not mask real product failures."
        )
    lines.extend(
        [
            "  - End your response with these EXACT 4 lines:",
            "    ```",
            "    STANDARDS_VERDICT: APPROVE | REJECT | INCONCLUSIVE",
            "    SPEC_VERDICT: APPROVE | REJECT | INCONCLUSIVE",
            "    UNRESOLVED_FINDINGS: <integer>",
            f"    REVIEWED_SHA: {head_sha}",
            "    ```",
            "",
        ]
    )
    if spec.issue_body and spec.issue_body.strip() != spec.agent_brief.strip():
        body_excerpt = spec.issue_body.strip()
        if len(body_excerpt) > ISSUE_BODY_REVIEW_MAX_CHARS:
            body_excerpt = body_excerpt[:ISSUE_BODY_REVIEW_MAX_CHARS] + "\n... (truncated)"
        lines.extend(["## GitHub Issue Body (SSOT)", "", body_excerpt, ""])
    lines.extend(["## Issue Agent Brief (Verbatim)", "", spec.agent_brief, ""])
    if r1_findings_text:
        lines.extend(["## Prior R1 Findings", "", r1_findings_text, ""])

    if diff_patch_path is not None:
        files, insertions, deletions = diff_stat_metrics(diff_stat or "")
        lines.extend(
            [
                "## Diff",
                "",
                f"Diff exceeds {INLINE_DIFF_MAX_BYTES} bytes; read the full patch from "
                f"`{diff_patch_path}` using read-only file tools.",
                "",
                "### Diff Stat",
                "",
                "```",
                (diff_stat or "(diff --stat unavailable)").strip(),
                "```",
                "",
                f"- **Files changed**: {files} | **Insertions**: {insertions} | **Deletions**: {deletions}",
                "",
            ]
        )
    else:
        lines.extend(["## Diff", "", "```diff", diff_text, "```", ""])

    return "\n".join(lines)


def validate_brief_draft(text: str) -> dict[str, Any]:
    """Deterministic 0-token validation of a drafted `## Agent Brief` Gate Card.

    Uses the exact same ``parse_brief_fields`` as ``build_issue_spec`` so a triage-passing
    draft can never be rejected at admission time on Tier/Verify/Test Seam grounds.
    """
    byte_len = len(text.encode("utf-8"))
    lines = text.splitlines()
    line_count = len(lines)
    issues_found: list[str] = []

    stripped = strip_markdown_fences(text)
    if not AGENT_BRIEF_HEADING_RE.search(stripped):
        issues_found.append("missing_heading")

    fields = parse_brief_fields(text)

    if fields.priority is None:
        issues_found.append("missing_priority")

    if not fields.chain or fields.chain.strip().upper().startswith("TBD"):
        issues_found.append("missing_chain")

    if fields.test_seam is None or not fields.test_seam.strip():
        issues_found.append("missing_test_seam")
    elif is_placeholder_test_seam(fields.test_seam):
        issues_found.append("placeholder_test_seam")

    if fields.tier is None:
        issues_found.append("missing_tier" if fields.tier_token is None else "invalid_tier")

    if fields.verify is None:
        issues_found.append("missing_verify" if fields.verify_raw is None else "invalid_verify")

    if not fields.skills or fields.skills.strip().upper().startswith("TBD"):
        issues_found.append("missing_skills")

    if byte_len > BRIEF_DRAFT_MAX_BYTES:
        issues_found.append(f"oversized_bytes:{byte_len}>{BRIEF_DRAFT_MAX_BYTES}")
    if line_count > BRIEF_DRAFT_MAX_LINES:
        issues_found.append(f"oversized_lines:{line_count}>{BRIEF_DRAFT_MAX_LINES}")

    for line in lines:
        if "changelog.md" in line.lower() and not CHANGELOG_NEGATION_RE.search(line):
            issues_found.append("changelog_edit_requested")
            break

    needs_info = (_extract_brief_field(stripped, "NEEDS_INFO") or "").strip()
    if needs_info and needs_info.lower() not in {"none", "n/a", "無"}:
        issues_found.append("needs_info_present")

    return {
        "valid": len(issues_found) == 0,
        "bytes": byte_len,
        "lines": line_count,
        "priority": fields.priority,
        "tier": fields.tier,
        "verify": fields.verify,
        "issues_found": issues_found,
    }


def render_triage_brief(
    *,
    repo_name: str,
    gh_repo: str,
    issue_number: int,
    repo_path: pathlib.Path,
    draft_path: pathlib.Path,
    issue_snapshot: str = "",
) -> str:
    lines = [
        f"# TRIAGE_BRIEF — {repo_name}#{issue_number}",
        "",
        "Read-only triage. Never edit repository files, commit, or write to GitHub.",
        "",
        f"1. Read the embedded GitHub Issue snapshot below (if absent, run bare `gh issue view {issue_number} -R {gh_repo} --json title,body,labels,comments` with NO pipes/redirects/chains). Check open PR duplicates with bare `gh pr list -R {gh_repo} --state open --json number,title,headRefName` if needed.",
        f"2. Inspect ONLY the code in `{repo_path}` needed to locate the seam using built-in `read`, `glob`, and `grep` tools (NEVER use shell pipes `|`, redirects `>`/`2>&1`, or `&&`/`;` chains).",
        f"3. Write ONE file `{draft_path}` as a **Thin Gate Card** strictly **<= {BRIEF_DRAFT_MAX_LINES} lines and <= {BRIEF_DRAFT_MAX_BYTES} bytes** (target <= 10 lines / <= 500 bytes when the Issue body is already clear). The GitHub Issue body is the SSOT (`lane-run.py` forwards it directly to writer & reviewer) — **NEVER rewrite or repeat** Current/Desired/Acceptance Criteria from the Issue body:",
        "   - Heading: `## Agent Brief`",
        "   - `**Priority:** P0|P1|P2|P3`",
        "   - `**Chain:** <subsystem> (Depends on: #X | none)`",
        "   - `**Test Seam:** <public test entry + focused check command>`",
        "   - `**Tier:** auto|hold` (hold only for AGENTS.md §3 exception boundaries)",
        "   - `**Verify:** dev|runtime`",
        "   - `**Skills:** <implement, tdd, diagnosing-bugs, verification-workflow | none>`",
        "   - Optional (only incremental facts missing from Issue body): `**Pointers:**` (<= 5 concise `path:symbol` bullets) and `**Note:**` (1 line, e.g. Zero-`CHANGELOG.md` on `dev`; never ask to edit `CHANGELOG.md`).",
        "4. Unclear or unreproducible: still write the draft with `Tier: hold` and a single `**NEEDS_INFO:**` line.",
        f"5. Final message: `TRIAGE_DONE {draft_path}`.",
        "",
    ]
    if issue_snapshot.strip():
        lines.extend(["---", "", "## Embedded GitHub Issue Snapshot", "", issue_snapshot.strip(), ""])
    return "\n".join(lines)


RESUME_BRIEF_NOTE = (
    "\n\n## Resume\n"
    "This worktree already holds partial work from a previous BLOCKED run (uncommitted changes and/or commits). "
    "Inspect `git status` / `git log`, finish the task, commit, and write the settlement.\n"
)


def render_pr_body(
    spec: IssueSpec,
    *,
    settlement: dict[str, str],
    verdict: ReviewVerdict,
    round_num: int,
    tier: str,
    tier_reason: str,
) -> str:
    issue_link = f"Fixes #{spec.number}" if spec.verify_mode == "dev" else f"Refs #{spec.number}"
    merge_danger = (
        "低（`tier=auto`，已通過 Codex 獨立審查且未觸及高風險路徑）"
        if tier == "auto"
        else f"中／高（`tier=hold`，原因：`{tier_reason}`；需 Owner 審查後拍板合入）"
    )
    if spec.verify_mode == "runtime":
        merge_danger += "；此 Issue 標記為 `runtime-verify`，合入 `dev` 後保持開啟，待 Stage 5 部署並通過執行期驗證後再結案。"

    return "\n".join(
        [
            "## Summary",
            "",
            f"- {spec.title} ({issue_link})",
            f"- **Priority**: `{spec.priority}` | **Chain**: `{spec.chain}` | **Tier**: `{tier}`",
            f"- **Skills Applied**: {settlement.get('SKILLS_APPLIED', spec.skills)}",
            "",
            "## Evidence",
            "",
            f"- **Seams Tested**: {settlement.get('SEAMS_TESTED', 'see commit')}",
            f"- **Checks**: {settlement.get('CHECKS', 'see settlement')}",
            f"- **Independent Review**: Agent=`{verdict.context}` | Model=`{verdict.reviewer_model}` | Round=`R{round_num}` | Reviewed SHA=`{verdict.reviewed_sha}` | `STANDARDS={verdict.standards}` | `SPEC={verdict.spec}` | `UNRESOLVED_FINDINGS={verdict.unresolved}`",
            f"- **Gaps**: {settlement.get('GAPS', 'none')}",
            "",
            "## Merge Danger",
            "",
            f"- {merge_danger}",
            "",
        ]
    )

