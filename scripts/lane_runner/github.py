"""GitHub CLI argument builders and payload helpers shared by runner and triage."""

from __future__ import annotations

import json
from typing import Any

from .constants import ISSUE_BODY_REVIEW_MAX_CHARS
from .errors import BlockedError

ISSUE_VIEW_FIELDS = "number,title,body,labels,comments,state"


def issue_view_cmd(gh_repo: str, issue_number: int) -> list[str]:
    """Canonical ``gh issue view`` argv (one shared shape for every consumer)."""
    return [
        "gh",
        "issue",
        "view",
        str(issue_number),
        "-R",
        gh_repo,
        "--json",
        ISSUE_VIEW_FIELDS,
    ]


def pr_list_open_cmd(gh_repo: str, head: str, base: str | None = None) -> list[str]:
    """Canonical ``gh pr list`` argv for finding an existing open PR for head -> base."""
    cmd = [
        "gh",
        "pr",
        "list",
        "-R",
        gh_repo,
        "--head",
        head,
    ]
    if base:
        cmd.extend(["--base", base])
    cmd.extend(["--state", "open", "--json", "number,url"])
    return cmd


def parse_open_pr_list(stdout: str) -> tuple[int, str] | None:
    """Parse ``gh pr list --json number,url`` output into ``(number, url)`` or ``None``."""
    if not (stdout or "").strip():
        return None
    try:
        items = json.loads(stdout)
    except ValueError:
        return None
    if isinstance(items, list) and items:
        first = items[0]
        if isinstance(first, dict) and first.get("number") and first.get("url"):
            return int(first["number"]), str(first["url"]).strip()
    return None


def parse_issue_view_json(stdout: str, issue_number: int) -> dict[str, Any]:
    try:
        payload = json.loads(stdout)
    except ValueError as exc:
        raise BlockedError(
            "gh_issue_invalid_json", f"Invalid JSON for issue #{issue_number}"
        ) from exc
    if not isinstance(payload, dict):
        raise BlockedError(
            "gh_issue_invalid_json", f"Unexpected payload for issue #{issue_number}"
        )
    return payload


def summarize_issue_snapshot(data: dict[str, Any], issue_number: int) -> str:
    """Render the read-only snapshot embedded in TRIAGE_BRIEF.md."""
    labels = [
        str(lbl.get("name") if isinstance(lbl, dict) else lbl)
        for lbl in (data.get("labels") or [])
        if (lbl.get("name") if isinstance(lbl, dict) else lbl)
    ]
    body = str(data.get("body") or "").strip()
    if len(body) > ISSUE_BODY_REVIEW_MAX_CHARS:
        body = body[:ISSUE_BODY_REVIEW_MAX_CHARS] + "\n... (truncated)"
    parts = [
        f"- **Title**: {data.get('title') or f'Issue #{issue_number}'}",
        f"- **State**: {data.get('state') or 'UNKNOWN'}",
        f"- **Labels**: {', '.join(labels) or '(none)'}",
        "",
        body or "(empty body)",
    ]
    comments = data.get("comments") or []
    if isinstance(comments, list) and comments:
        parts.extend(["", f"### Recent Comments ({len(comments)} total)"])
        for comment in comments[-3:]:
            cbody = str((comment or {}).get("body") or "").strip()
            if cbody:
                parts.append(f"- {cbody[:600]}")
    return "\n".join(parts)


