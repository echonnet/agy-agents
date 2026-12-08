"""Pure parsers and guards (no I/O, no subprocesses).

Everything here can be imported and unit-tested without touching a real repository,
GitHub or Herdr. Inputs are strings/dicts; outputs are dataclasses or plain values.
"""

from __future__ import annotations

import fnmatch
import json
import os
import pathlib
import re
from typing import Any

from .constants import (
    AGENT_BRIEF_HEADING_RE,
    ANSI_ESCAPE_RE,
    API_404_STATUS_RE,
    BRIEF_AUTHORITY_FIELDS,
    CLOSEOUT_FF_SYNC_SKIP_PREFIX,
    CONTROL_CHARS_RE,
    FULL_SHA_RE,
    GH_REPO_SAFE_RE,
    HANDS_OFF_GLOBS_ENV,
    HC_ID_SAFE_RE,
    HERDR_NAME_MAX_LEN,
    HIGH_RISK_PATH_PATTERNS,
    HTTP_STATUS_RE,
    LABEL_VALUE_MAX_LEN,
    LIVE_ACTIVATION_PATTERNS,
    PANE_ENDED_STATES,
    PLACEHOLDER_TEST_SEAMS,
    PROTECTED_BRANCHES,
    REVIEW_VERDICT_KEYS,
    SETTLEMENT_ARTIFACT_GLOB,
    TAIL_EXCERPT_CHARS,
    TAIL_PATH_RE,
    TRUSTED_AUTHOR_ASSOCIATIONS,
    USAGE_LIMIT_ECHO_MIN_CHARS,
    USAGE_LIMIT_PATTERNS,
    USAGE_LIMIT_TAIL_LINES,
    VALID_VERDICT_TOKENS,
    VERDICT_MAX_LINE_GAP,
    _COMMENT_LINE_PREFIXES,
    _DIFF_BODY_RE,
    _DIFF_HEADER_RE,
    _ECHO_PREFIX_RE,
    _FILE_GUTTER_RE,
    _TYPECHANGE_STATUS,
)
from .errors import BlockedError, SafetyError
from .models import BriefFields, IssueSpec, RawDiffEntry, ReviewVerdict

def extract_closeout_warning(text: str | None) -> str | None:
    """Return the structured ``WARN_FF_SYNC_SKIPPED`` line(s) emitted by lane-closeout.sh.

    ``lane-closeout.sh`` prints this on stderr when a requested ``--ff-sync`` could not
    run (dirty primary, detached/wrong branch, missing origin). Without surfacing it the
    lane would persist a MERGED outcome while the local base stayed stale.
    """
    if not text:
        return None
    lines = [
        line.strip()
        for line in text.splitlines()
        if CLOSEOUT_FF_SYNC_SKIP_PREFIX in line
    ]
    return " | ".join(lines) if lines else None


def _is_fresh(path: pathlib.Path, launch_ts: float | None) -> bool:
    """True when `path` was written this run (mtime >= launch_ts), else a stale artifact."""
    if launch_ts is None:
        return True
    try:
        return path.stat().st_mtime >= launch_ts
    except OSError:
        return False


def extract_tail_excerpt(reason: str, max_chars: int = TAIL_EXCERPT_CHARS) -> str | None:
    """Return the last non-blank chars of the tail/raw file referenced in a BLOCKED reason."""
    match = TAIL_PATH_RE.search(reason or "")
    if not match:
        return None
    path = pathlib.Path(match.group(1).rstrip(";,"))
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    text = ANSI_ESCAPE_RE.sub("", text)
    lines = [line.rstrip() for line in text.splitlines() if line.strip()]
    excerpt = " | ".join(lines[-6:])
    return excerpt[-max_chars:] or None


def assert_not_hands_off(
    *values: str | pathlib.Path | None,
    globs: str | None = None,
) -> None:
    """Refuse operations touching any path/repo/branch matching ``AGY_HANDS_OFF_GLOBS``."""
    raw = os.environ.get(HANDS_OFF_GLOBS_ENV, "") if globs is None else globs
    patterns = [p.strip() for p in raw.split(",") if p.strip()]
    if not patterns:
        return
    for val in values:
        if val is None:
            continue
        text = str(val).replace("\\", "/")
        lowered = text.lower()
        basename = pathlib.PurePosixPath(lowered).name
        for pat in patterns:
            pat_norm = pat.replace("\\", "/").lower()
            matched = (
                fnmatch.fnmatchcase(lowered, pat_norm)
                or fnmatch.fnmatchcase(basename, pat_norm)
                or (
                    "/" in pat_norm
                    and not pat_norm.startswith(("/", "*"))
                    and fnmatch.fnmatchcase(lowered, f"*/{pat_norm}")
                )
            )
            if matched:
                raise SafetyError(
                    f"Refusing to operate on hands-off target matching {HANDS_OFF_GLOBS_ENV} ({pat!r}): {val}"
                )


def assert_not_protected_branch(branch: str) -> None:
    if branch.strip() in PROTECTED_BRANCHES:
        raise SafetyError(f"Refusing to use protected branch '{branch}' as a lane feature branch.")


def _untracked_porcelain_path(line: str) -> str | None:
    """Return the unquoted repo-relative path for an untracked (`?? `) porcelain line."""
    if not line.startswith("?? "):
        return None
    raw_path = line[3:].strip()
    if len(raw_path) >= 2 and raw_path.startswith('"') and raw_path.endswith('"'):
        raw_path = raw_path[1:-1]
    return raw_path or None


def _is_settlement_artifact_path(rel_path: str) -> bool:
    name = pathlib.PurePosixPath(rel_path).name
    return fnmatch.fnmatch(name, SETTLEMENT_ARTIFACT_GLOB)


def filter_dirty_porcelain(status_stdout: str) -> tuple[list[str], list[str]]:
    """Split `git status --porcelain` lines into (dirty_lines, ignored_settlement_paths)."""
    dirty: list[str] = []
    ignored_paths: list[str] = []
    for line in status_stdout.splitlines():
        if not line.strip():
            continue
        untracked = _untracked_porcelain_path(line)
        if untracked is not None and _is_settlement_artifact_path(untracked):
            ignored_paths.append(untracked)
            continue
        dirty.append(line)
    return dirty, ignored_paths


def _cleanup_untracked_settlement_artifacts(worktree: pathlib.Path, rel_paths: list[str]) -> None:
    """Best-effort removal of untracked WRITER_SETTLEMENT*.md files inside a worktree."""
    if not rel_paths:
        return
    resolved_wt = worktree.resolve(strict=False)
    for rel_path in rel_paths:
        candidate = (resolved_wt / rel_path).resolve(strict=False)
        if candidate != resolved_wt and candidate.is_relative_to(resolved_wt) and candidate.is_file():
            try:
                candidate.unlink()
            except OSError:
                pass


def slugify_intent(title: str, max_len: int = 24) -> str:
    cleaned = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")
    if not cleaned:
        return "lane"
    if len(cleaned) <= max_len:
        return cleaned
    return cleaned[:max_len].rstrip("-") or "lane"


def format_herdr_pane_name(repo_name: str, issue_number: int, suffix: str) -> str:
    """Build a Herdr-valid lowercase pane name (1-32 chars of [a-z0-9._-]).

    The final length is guaranteed <= HERDR_NAME_MAX_LEN for any input, including an
    oversized ``issue_number`` or ``suffix`` (the suffix is truncated before the prefix
    is squeezed so the trailing identifier is never silently dropped).
    """
    repo_prefix = re.sub(r"[^a-z0-9._-]+", "-", repo_name.lower()).strip("-._") or "repo"
    issue_part = re.sub(r"[^0-9]+", "", str(issue_number)) or "0"
    suffix_clean = re.sub(r"[^a-z0-9._-]+", "-", suffix.lower()).strip("-._") or "x"

    tail = f"-{issue_part}-{suffix_clean}"
    if len(tail) > HERDR_NAME_MAX_LEN - 1:
        fixed = f"-{issue_part}-"
        allowed_suffix = HERDR_NAME_MAX_LEN - 1 - len(fixed)
        if allowed_suffix < 1:
            # Issue number alone is already too long: keep a stable, bounded suffix.
            tail = (fixed if len(fixed) < HERDR_NAME_MAX_LEN else fixed[: HERDR_NAME_MAX_LEN - 1]) + "x"
        else:
            tail = fixed + (suffix_clean[:allowed_suffix].rstrip("-._") or "x")

    prefix_budget = max(0, HERDR_NAME_MAX_LEN - len(tail))
    prefix = repo_prefix[:prefix_budget].rstrip("-._") or "r"
    name = f"{prefix}{tail}"
    if len(name) > HERDR_NAME_MAX_LEN:
        # Last-resort guard (e.g. a pathological issue number) so the contract always holds.
        name = name[:HERDR_NAME_MAX_LEN].rstrip("-._") or "lane"
    return name


def sanitize_title(title: str, *, number: int) -> str:
    """Strip ANSI/control chars and newlines from a title before it reaches gh/briefs."""
    cleaned = ANSI_ESCAPE_RE.sub("", title or "")
    cleaned = cleaned.replace("\r", " ").replace("\n", " ")
    cleaned = CONTROL_CHARS_RE.sub("", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned or f"issue-{number}"


def validate_gh_repo(value: str) -> bool:
    """Return True when ``value`` is a strict ``owner/repo`` GitHub slug."""
    return bool(GH_REPO_SAFE_RE.fullmatch((value or "").strip()))



def derive_gh_repo(remote_url: str) -> str:
    url = remote_url.strip()
    ssh_match = re.match(r"^git@github\.com:([^/]+/[^/]+?)(?:\.git)?$", url)
    if ssh_match:
        return ssh_match.group(1)
    https_match = re.match(r"^https?://github\.com/([^/]+/[^/]+?)(?:\.git)?/?$", url)
    if https_match:
        return https_match.group(1)
    raise ValueError(f"Unable to derive GitHub owner/repo from origin remote: {remote_url}")


def parse_issues_arg(raw: str) -> list[int]:
    parts = [p.strip() for p in raw.split(",") if p.strip()]
    if not parts:
        raise ValueError("--issues must contain at least one positive integer")
    result: list[int] = []
    for part in parts:
        part = part.lstrip("#")
        if not part.isdigit() or int(part) <= 0:
            raise ValueError(f"Invalid issue number: {part!r}")
        num = int(part)
        if num not in result:
            result.append(num)
    return result


def parse_paginated_json(text: str) -> list[Any]:
    """Decode one or more concatenated JSON documents (``gh api --paginate`` output)."""
    decoder = json.JSONDecoder()
    idx = 0
    documents: list[Any] = []
    stripped = (text or "").strip()
    if not stripped:
        return documents
    while idx < len(stripped):
        while idx < len(stripped) and stripped[idx] in " \t\r\n":
            idx += 1
        if idx >= len(stripped):
            break
        document, end = decoder.raw_decode(stripped, idx)
        documents.append(document)
        idx = end
    return documents


def _is_api_unavailable_404(stdout: str, stderr: str) -> bool:
    """Return True only for an explicit HTTP 404 carrying a non-JSON stdout.

    A JSON stdout means the API answered with a payload, so the dependency gate
    stays fail-closed even when the exit code is non-zero. Any other HTTP status
    mentioned alongside the 404 keeps the gate closed as well.
    """
    out = (stdout or "").strip()
    if out:
        try:
            json.loads(out)
        except ValueError:
            pass
        else:
            return False
    combined = f"{stderr or ''}\n{out}"
    statuses = {int(match.group(1)) for match in HTTP_STATUS_RE.finditer(combined)}
    if statuses and statuses != {404}:
        return False
    return bool(API_404_STATUS_RE.search(combined))


def _extract_brief_field(brief_text: str, field_name: str) -> str | None:
    pattern = re.compile(
        rf"^\s*(?:[-*]\s*)?(?:\*\*)?{re.escape(field_name)}(?:\*\*)?\s*:\s*(?:\*\*)?\s*(.+?)\s*$",
        re.IGNORECASE | re.MULTILINE,
    )
    match = pattern.search(brief_text)
    if not match:
        return None
    return match.group(1).strip().strip("*").strip()


def _extract_brief_section(brief_text: str, field_name: str) -> str | None:
    """Return a Brief field's inline value plus its bullet/indented continuation lines.

    Returns ``None`` when the field is absent, and an empty string when the field is
    present but its inline value and follow-up list are both blank.
    """
    header = re.compile(
        rf"^\s*(?:[-*]\s*)?(?:\*\*)?{re.escape(field_name)}(?:\*\*)?\s*:\s*(.*)$",
        re.IGNORECASE,
    )
    next_field = re.compile(r"^\s*(?:[-*]\s*)?\*\*[A-Za-z][^*]*\*\*\s*:\s*")
    lines = brief_text.splitlines()
    for idx, line in enumerate(lines):
        match = header.match(line)
        if not match:
            continue
        parts = [match.group(1).strip().strip("*").strip()]
        for follow in lines[idx + 1 :]:
            if not follow.strip() or next_field.match(follow):
                break
            if re.match(r"^\s*(?:[-*+]|\d+[.)])\s+\S", follow) or follow[:1] in {" ", "\t"}:
                parts.append(re.sub(r"^\s*(?:[-*+]|\d+[.)])\s+", "", follow).strip())
            else:
                break
        return " ".join(part for part in parts if part)
    return None


def strip_markdown_fences(text: str) -> str:
    """Remove ``` / ~~~ fenced blocks (including language tags) from ``text``.

    Fenced template snippets must never be mistaken for authoritative Brief content, so
    every Brief parse runs against the fence-stripped text.
    """
    kept: list[str] = []
    in_fence = False
    fence_marker = ""
    for line in (text or "").splitlines():
        stripped = line.lstrip()
        match = re.match(r"^(```|~~~)", stripped)
        if match:
            marker = match.group(1)
            if not in_fence:
                in_fence = True
                fence_marker = marker
            elif stripped.startswith(fence_marker):
                in_fence = False
                fence_marker = ""
            continue
        if in_fence:
            continue
        kept.append(line)
    return "\n".join(kept)


def _normalize_tier_token(raw: str | None) -> str | None:
    """Return the whole normalized Tier value, or None when the field is absent.

    Strict: only a value that reduces to exactly ``auto`` or ``hold`` is valid, so
    ``autohold`` / ``auto (hold)`` / ``TBD`` never collapse to ``auto`` via a prefix.
    """
    if raw is None:
        return None
    norm = raw.strip().strip("`*_.,;:()[]{}<>\"'").strip().lower()
    if not norm:
        return None
    return norm


def _normalize_verify_token(raw: str | None) -> str | None:
    if raw is None:
        return None
    token = re.split(r"[\s,;|]+", raw.lower(), maxsplit=1)[0].strip("`*.,;:()[]")
    return token or None


def is_placeholder_test_seam(value: str | None) -> bool:
    if value is None:
        return False
    norm = value.strip().strip("`*_.,;:()[]{}").strip().lower()
    norm = re.sub(r"\s+", " ", norm)
    return norm in PLACEHOLDER_TEST_SEAMS


def parse_brief_fields(text: str) -> BriefFields:
    """Single authoritative parse shared by ``build_issue_spec`` and ``validate_brief_draft``.

    Fenced blocks are stripped first, so a template ``## Agent Brief``/``**Tier:** auto``
    inside a code fence can never become authoritative.
    """
    stripped = strip_markdown_fences(text)
    priority_raw = _extract_brief_field(stripped, "Priority")
    priority_tok = priority_raw.split()[0].upper() if priority_raw and priority_raw.split() else ""
    priority = priority_tok if priority_tok in {"P0", "P1", "P2", "P3"} else None

    chain = _extract_brief_field(stripped, "Chain")

    raw_tier = _extract_brief_field(stripped, "Tier")
    tier_token = _normalize_tier_token(raw_tier)
    tier_valid = tier_token in {"auto", "hold"}
    tier = tier_token if tier_valid else None

    verify_raw = _extract_brief_field(stripped, "Verify")
    verify_token = _normalize_verify_token(verify_raw)
    verify_valid = verify_token in {"dev", "runtime"}
    verify = verify_token if verify_valid else None

    test_seam = _extract_brief_section(stripped, "Test Seam")
    skills = _extract_brief_field(stripped, "Skills")

    return BriefFields(
        priority=priority,
        chain=chain,
        tier=tier,
        tier_token=tier_token,
        tier_valid=tier_valid,
        verify=verify,
        verify_valid=verify_valid,
        verify_raw=verify_raw,
        test_seam=test_seam,
        skills=skills,
    )


def _brief_field_signature(text: str) -> dict[str, str | None]:
    """Comparable Tier/Verify/Test Seam/Chain values for conflict detection."""
    fields = parse_brief_fields(text)
    return {
        "tier": fields.tier_token,
        "verify": fields.verify or fields.verify_raw,
        "test_seam": (fields.test_seam or "").strip(),
        "chain": (fields.chain or "").strip(),
    }


def _author_is_trusted(association: Any) -> bool:
    return str(association or "").strip().upper() in TRUSTED_AUTHOR_ASSOCIATIONS


def extract_agent_brief_from_issue(issue_json: dict[str, Any]) -> str | None:
    """Select the authoritative Brief, enforcing author trust and conflict rules.

    Trusted sources are ``OWNER``/``MEMBER``/``COLLABORATOR``. The newest trusted brief
    comment wins, else the body's Brief. Untrusted briefs are never adopted; if they
    disagree with the adopted brief on Tier/Verify/Test Seam/Chain the lane blocks.
    Conflicting trusted briefs block; identical trusted briefs use the newest.

    Trust is decided solely by an explicit ``authorAssociation`` reported by
    ``gh issue view``; an absent or unknown association is never treated as trusted.
    """
    number = issue_json.get("number")
    body_raw = str(issue_json.get("body") or "")
    body_brief = strip_markdown_fences(body_raw)
    body_has = bool(AGENT_BRIEF_HEADING_RE.search(body_brief))
    body_assoc = issue_json.get("authorAssociation")
    if body_assoc is None:
        body_assoc = issue_json.get("author_association")
    # Fail closed: only an explicit trusted association may authorise the body Brief.
    body_trusted = _author_is_trusted(body_assoc)

    trusted_comments: list[str] = []
    untrusted_texts: list[str] = []
    for comment in issue_json.get("comments") or []:
        raw = str(comment.get("body") or "")
        stripped = strip_markdown_fences(raw)
        if not AGENT_BRIEF_HEADING_RE.search(stripped):
            continue
        association = comment.get("authorAssociation")
        if association is None:
            association = comment.get("author_association")
        if _author_is_trusted(association):
            trusted_comments.append(stripped)
        else:
            untrusted_texts.append(stripped)

    trusted_all = list(trusted_comments)
    if body_has and body_trusted:
        trusted_all.append(body_brief)
    elif body_has and not body_trusted:
        untrusted_texts.append(body_brief)

    if len(trusted_all) > 1:
        baseline = _brief_field_signature(trusted_all[0])
        for other in trusted_all[1:]:
            candidate = _brief_field_signature(other)
            for key in BRIEF_AUTHORITY_FIELDS:
                if baseline[key] != candidate[key]:
                    raise BlockedError(
                        "brief_conflict",
                        f"Issue #{number} has conflicting trusted Agent Briefs on '{key}'.",
                    )

    if trusted_comments:
        chosen = trusted_comments[-1]
    elif body_has and body_trusted:
        chosen = body_brief
    else:
        return None

    chosen_sig = _brief_field_signature(chosen)
    for untrusted in untrusted_texts:
        untrusted_sig = _brief_field_signature(untrusted)
        for key in BRIEF_AUTHORITY_FIELDS:
            value = untrusted_sig[key]
            if value in (None, ""):
                continue
            if value != chosen_sig[key]:
                raise BlockedError(
                    "brief_author_untrusted",
                    f"Issue #{number} has an untrusted Agent Brief that conflicts on '{key}'.",
                )
    return chosen


def build_issue_spec(
    issue_json: dict[str, Any],
    *,
    chain_override: str | None = None,
    brief_override_text: str | None = None,
    tier_override: str | None = None,
) -> IssueSpec:
    number = int(issue_json["number"])
    title = sanitize_title(str(issue_json.get("title") or f"Issue #{number}").strip(), number=number)
    state = str(issue_json.get("state") or "").strip().upper()
    if state != "OPEN":
        raise BlockedError(
            "issue_not_open",
            f"Issue #{number} state is {state or 'UNKNOWN'}; lanes only accept OPEN issues.",
        )
    raw_labels = issue_json.get("labels") or []
    labels = [
        str(lbl.get("name") if isinstance(lbl, dict) else lbl).strip()
        for lbl in raw_labels
        if (lbl.get("name") if isinstance(lbl, dict) else lbl)
    ]
    labels_lower = {lbl.lower() for lbl in labels}

    if brief_override_text is not None and brief_override_text.strip():
        # A supplied --brief-file is a trusted override but still runs the strict parse.
        brief = strip_markdown_fences(brief_override_text).strip()
    else:
        extracted = extract_agent_brief_from_issue(issue_json)
        brief = (extracted or "").strip()
    if not brief:
        raise BlockedError(
            "missing_agent_brief",
            f"Issue #{number} has no `## Agent Brief` comment/body and no --brief-file was supplied.",
        )

    fields = parse_brief_fields(brief)

    priority = fields.priority or "P2"

    raw_chain = chain_override or fields.chain or f"chain-{number}"
    chain_clean = re.split(r"\s*\(", raw_chain, maxsplit=1)[0].strip()
    chain = re.sub(r"[^a-zA-Z0-9._-]+", "-", chain_clean).strip("-") or f"chain-{number}"

    # Fail-Closed tier resolution: explicit exact `Tier: auto`/`hold`, else `hold`.
    if tier_override:
        tier = tier_override if tier_override in {"auto", "hold"} else "hold"
        tier_reason = f"tier_override_{tier}"
    elif fields.tier is not None:
        tier = fields.tier
        tier_reason = f"brief_explicit_{tier}"
    elif fields.tier_token is None:
        tier = "hold"
        tier_reason = "default_fail_closed_hold"
    else:
        tier = "hold"
        tier_reason = "invalid_tier_token"

    # Verify is mandatory: a missing/invalid Verify never silently defaults to `dev`.
    verify_mode: str
    if fields.verify is not None:
        verify_mode = fields.verify
        if verify_mode == "dev" and "runtime-verify" in labels_lower:
            raise BlockedError(
                "verify_mode_conflict",
                f"Issue #{number} declares `Verify: dev` but also carries the "
                "`runtime-verify` label.",
            )
    elif fields.verify_raw is not None:
        raise BlockedError(
            "invalid_verify_mode",
            f"Issue #{number} has explicit `Verify: {fields.verify_raw}`; first token "
            "must be `dev` or `runtime`.",
        )
    elif "runtime-verify" in labels_lower:
        # Label is a derivation source ONLY when the Brief lacks an explicit Verify.
        verify_mode = "runtime"
    else:
        raise BlockedError(
            "missing_verify",
            f"Issue #{number} Agent Brief has no `Verify` field (dev|runtime required).",
        )

    if fields.test_seam is None or not fields.test_seam.strip():
        raise BlockedError(
            "missing_test_seam",
            f"Issue #{number} Agent Brief has no non-empty `Test Seam` field/block (pre-agreed seam required).",
        )
    if is_placeholder_test_seam(fields.test_seam):
        raise BlockedError(
            "placeholder_test_seam",
            f"Issue #{number} Agent Brief `Test Seam` is a placeholder ({fields.test_seam!r}).",
        )

    skills = fields.skills or "implement, tdd, verification-workflow"
    is_bug = "bug" in labels_lower or title.lower().startswith("fix")
    intent_slug = slugify_intent(title)

    issue_body = str(issue_json.get("body") or "").strip()
    return IssueSpec(
        number=number,
        title=title,
        labels=labels,
        agent_brief=brief,
        priority=priority,
        chain=chain,
        tier=tier,
        tier_reason=tier_reason,
        verify_mode=verify_mode,
        skills=skills,
        intent_slug=intent_slug,
        is_bug=is_bug,
        issue_body=issue_body,
    )


def find_high_risk_paths(changed_files: list[str]) -> list[str]:
    flagged: list[str] = []
    for path in changed_files:
        # Paths may legitimately contain leading/trailing spaces; never strip them.
        norm = path.replace("\\", "/")
        if not norm:
            continue
        if any(pat.search(norm) for pat in HIGH_RISK_PATH_PATTERNS):
            flagged.append(norm)
    return flagged


def has_changelog_edit(changed_files: list[str]) -> bool:
    for path in changed_files:
        if pathlib.Path(path.strip()).name.lower() == "changelog.md":
            return True
    return False


def parse_raw_diff(output: str) -> list[RawDiffEntry]:
    """Parse ``git diff --raw -z -M`` output (NUL-delimited) into structured entries.

    Format: ``:<old_mode> <new_mode> <old_sha> <new_sha> <status>\\0<path>\\0`` with a
    second path field for rename/copy (``R``/``C``). Paths are preserved verbatim (no
    strip) because git paths may contain significant leading/trailing whitespace.
    """
    entries: list[RawDiffEntry] = []
    tokens = (output or "").split("\0")
    idx = 0
    while idx < len(tokens):
        token = tokens[idx]
        if not token:
            idx += 1
            continue
        if not token.startswith(":"):
            idx += 1
            continue
        meta = token[1:].split(" ")
        idx += 1
        if len(meta) < 5:
            continue
        old_mode, new_mode, _old_sha, _new_sha = meta[0], meta[1], meta[2], meta[3]
        status = meta[4]
        paths: list[str] = []
        if idx < len(tokens):
            paths.append(tokens[idx])
            idx += 1
        if status[:1] in {"R", "C"} and idx < len(tokens):
            paths.append(tokens[idx])
            idx += 1
        entries.append(
            RawDiffEntry(
                old_mode=old_mode,
                new_mode=new_mode,
                status=status,
                paths=tuple(paths),
            )
        )
    return entries


def diff_entry_risk_reason(entry: RawDiffEntry) -> str | None:
    """Return the first Fail-Closed reason a single raw diff entry triggers, if any."""
    if "120000" in (entry.old_mode, entry.new_mode):
        return "high_risk_type:symlink"
    if "160000" in (entry.old_mode, entry.new_mode):
        return "high_risk_type:gitlink"
    if _TYPECHANGE_STATUS in entry.status:
        return "high_risk_type:typechange"
    risky = find_high_risk_paths(list(entry.paths))
    if risky:
        return f"high_risk_path:{risky[0]}"
    return None


def scan_live_activation_patch(patch_text: str) -> tuple[str, str] | None:
    """Return ``(path, matched_line)`` when an ADDED line enables live/production defaults.

    Only ``+`` lines that are not the ``+++`` header and not pure comments count, so a
    removed config line or a commented example never trips the guard.
    """
    current_path = "<diff>"
    for raw_line in (patch_text or "").splitlines():
        if raw_line.startswith("+++ "):
            target = raw_line[4:].strip()
            if target.startswith("b/"):
                target = target[2:]
            current_path = target or current_path
            continue
        if raw_line.startswith("--- ") or not raw_line.startswith("+"):
            continue
        content = raw_line[1:].lstrip()
        if not content:
            continue
        if any(content.startswith(prefix) for prefix in _COMMENT_LINE_PREFIXES):
            continue
        if any(pattern.search(content) for pattern in LIVE_ACTIVATION_PATTERNS):
            return current_path, raw_line
    return None


def parse_settlement_file(text: str) -> dict[str, str]:
    parsed: dict[str, str] = {}
    keys = ("COMMIT_SHA", "BRANCH", "SKILLS_APPLIED", "SEAMS_TESTED", "CHECKS", "GAPS", "HOLD_REASON")
    for key in keys:
        match = re.search(
            rf"^\s*(?:[-*]\s*)?(?:\*\*)?{key}(?:\*\*)?\s*:\s*(.+?)\s*$",
            text,
            re.IGNORECASE | re.MULTILINE,
        )
        if match:
            parsed[key] = match.group(1).strip().strip("`")
    return parsed


def find_settlement_hold_escalation(settlement: dict[str, str]) -> str | None:
    hold_reason = (settlement.get("HOLD_REASON") or "").strip()
    if hold_reason and hold_reason.lower() not in {"none", "n/a", "no", "false"}:
        return hold_reason[:120]
    gaps = (settlement.get("GAPS") or "").strip()
    if gaps and re.search(r"\b(SPEC_DRIFT|UNVERIFIED_SEAM|HOLD_REQUIRED)\b", gaps, re.IGNORECASE):
        return gaps[:120]
    return None


def _echo_norm(line: str) -> str:
    """Whitespace-normalized line used for prompt / brief echo comparison."""
    return re.sub(r"\s+", " ", ANSI_ESCAPE_RE.sub("", line)).strip()


def _echo_corpus(sources: tuple[str, ...]) -> tuple[set[str], str]:
    """Return (exact normalized echo lines, normalized echo blob) for suppression."""
    lines: set[str] = set()
    parts: list[str] = []
    for source in sources:
        for raw in ANSI_ESCAPE_RE.sub("", source or "").splitlines():
            norm = _echo_norm(raw)
            if not norm:
                continue
            lines.add(norm)
            parts.append(norm)
    return lines, " ".join(parts)


def _is_echoed(line_norm: str, echo_lines: set[str], echo_blob: str) -> bool:
    """True when ``line_norm`` reproduces prompt / issue-body / diff echo content."""
    if len(line_norm) < USAGE_LIMIT_ECHO_MIN_CHARS:
        return False
    candidate = _ECHO_PREFIX_RE.sub("", line_norm).strip()
    if len(candidate) < USAGE_LIMIT_ECHO_MIN_CHARS:
        return False
    return candidate in echo_lines or candidate in echo_blob


def detect_usage_limit_exhaustion(
    text: str, *, tail_lines: int | None = None, echo_sources: tuple[str, ...] = ()
) -> str | None:
    """Detect quota exhaustion only in the (normalized) tail of reviewer output.

    Scanning the whole buffer made prompt/diff echoes containing ``429`` / ``quota
    exceeded`` falsely trip the fallback path. Only the last ``USAGE_LIMIT_TAIL_LINES``
    lines are considered, wrapped lines are re-joined, and fenced blocks, unified-diff
    runs, TUI/file-read echoes and caller-supplied ``echo_sources`` (the review prompt
    and rendered review brief, which carries the Issue body and diff) are dropped first,
    so echoed Issue text can never masquerade as an exhausted reviewer.
    """
    limit = USAGE_LIMIT_TAIL_LINES if tail_lines is None else max(0, tail_lines)
    cleaned = ANSI_ESCAPE_RE.sub("", text or "").replace("\r\n", "\n").replace("\r", "\n")
    lines = cleaned.splitlines()
    tail = lines[-limit:] if limit else lines
    echo_lines, echo_blob = _echo_corpus(echo_sources)
    kept: list[str] = []
    in_fence = False
    in_diff = False
    for raw_line in tail:
        stripped = raw_line.strip()
        if stripped.startswith("```"):
            in_fence = not in_fence
            in_diff = False
            continue
        if in_fence:
            continue
        if _DIFF_HEADER_RE.match(stripped):
            in_diff = True
            continue
        if in_diff:
            if not stripped or _DIFF_BODY_RE.match(raw_line):
                continue
            in_diff = False
        if (
            stripped.startswith("@@")
            or _ECHO_PREFIX_RE.match(stripped)
            or _FILE_GUTTER_RE.match(stripped)
        ):
            continue
        line_norm = _echo_norm(stripped)
        if echo_sources and _is_echoed(line_norm, echo_lines, echo_blob):
            continue
        kept.append(stripped)
    normalized = re.sub(r"\s+", " ", " ".join(kept)).strip()
    if not normalized:
        return None
    for pattern in USAGE_LIMIT_PATTERNS:
        match = pattern.search(normalized)
        if match:
            start = max(0, match.start() - 80)
            return normalized[start : match.end() + 120][:300]
    return None


def extract_pane_status(payload: dict[str, Any]) -> str:
    """Return the lowercased status word from a ``hc wait`` or ``hc get`` JSON dict.

    ``hc wait --json`` places a string/null in ``payload["status"]`` while
    ``hc get --json`` places an OSC 7501 ``{"state": ...}`` object there. Returns
    ``""`` when absent or ``None``.
    """
    raw = payload.get("status")
    if raw is None:
        return ""
    if isinstance(raw, dict):
        state = raw.get("state")
        if state is None:
            return ""
        return str(state).strip().lower()
    return str(raw).strip().lower()


def is_pane_ended_payload(payload: dict[str, Any]) -> bool:
    """True when a ``hc get``/``hc wait`` JSON dict proves the pane terminated."""
    if payload.get("ended") is True:
        return True
    state = str(payload.get("state") or "").strip().lower()
    if state in PANE_ENDED_STATES:
        return True
    return payload.get("exit_code") is not None


def classify_wait_failure(detail: str) -> str:
    """Classify a non-ok ``_wait_pane`` detail string.

    ``_wait_pane`` builds deterministic prefixes, so inspect the prefix rather than
    scanning the whole message (a pane's stderr may itself contain "timeout"). A
    ``timeout`` or ``stalled`` run means the pane is still alive and therefore cannot
    be evidence that the primary reviewer *ended* on quota exhaustion.
    """
    if detail.startswith("stalled"):
        return "stalled"
    if detail.startswith("hc wait timeout"):
        return "timeout"
    if detail.startswith("hc wait rc="):
        return "wait_error"
    return "ended"


def _match_verdict_key(line: str, key: str) -> str | None:
    """Return the raw value when ``line`` is a strict ``KEY: value`` verdict line."""
    pattern = re.compile(
        rf"^\s*(?:[-*•›│>]\s*)*(?:[`*]{{1,2}})?{re.escape(key)}(?:[`*]{{1,2}})?\s*[:：]\s*(.+?)\s*$",
        re.IGNORECASE,
    )
    match = pattern.match(line)
    return match.group(1) if match else None


def _clean_verdict_token(raw_rest: str) -> str | None:
    rest = raw_rest.strip()
    if not rest or "|" in rest:
        return None  # template echo like `APPROVE | REJECT | INCONCLUSIVE`
    rest = rest.lstrip("`*_\"' ")
    if not rest:
        return None
    token = rest.split()[0]
    token = token.strip("`*_\"'.,;:()[]。，；")
    return token or None


def _normalize_verdict_token(value: str) -> str:
    upper = value.upper()
    return {"PASS": "APPROVE", "FAIL": "REJECT"}.get(upper, upper)


def _extract_verdict_blocks(text: str) -> list[dict[str, str]]:
    """Return every complete 4-key verdict block with a bounded line gap.

    A block requires STANDARDS_VERDICT, SPEC_VERDICT, UNRESOLVED_FINDINGS and
    REVIEWED_SHA to appear in order with at most VERDICT_MAX_LINE_GAP intervening
    lines. Bare aliases (``STANDARDS`` / ``SPEC`` / ``UNRESOLVED``) are ignored.
    """
    lines = text.splitlines()
    blocks: list[dict[str, str]] = []
    for start_idx, line in enumerate(lines):
        rest = _match_verdict_key(line, REVIEW_VERDICT_KEYS[0])
        if rest is None:
            continue
        first_token = _clean_verdict_token(rest)
        if first_token is None:
            continue
        values: dict[str, str] = {REVIEW_VERDICT_KEYS[0]: first_token}
        pos = start_idx + 1
        complete = True
        for key in REVIEW_VERDICT_KEYS[1:]:
            found: tuple[int, str] | None = None
            window_end = min(len(lines), pos + VERDICT_MAX_LINE_GAP + 1)
            for cursor in range(pos, window_end):
                candidate = _match_verdict_key(lines[cursor], key)
                if candidate is None:
                    continue
                token = _clean_verdict_token(candidate)
                if token is None:
                    continue
                found = (cursor, token)
                break
            if found is None:
                complete = False
                break
            values[key] = found[1]
            pos = found[0] + 1
        if complete:
            blocks.append(values)
    return blocks


def _validated_verdict_blocks(text: str) -> list[tuple[str, str, int, str]]:
    validated: list[tuple[str, str, int, str]] = []
    for block in _extract_verdict_blocks(text):
        standards = _normalize_verdict_token(block["STANDARDS_VERDICT"])
        spec = _normalize_verdict_token(block["SPEC_VERDICT"])
        unresolved_raw = block["UNRESOLVED_FINDINGS"]
        sha = block["REVIEWED_SHA"].lower()
        if standards not in VALID_VERDICT_TOKENS:
            continue
        if spec not in VALID_VERDICT_TOKENS:
            continue
        if not unresolved_raw.isdigit():
            continue
        if not FULL_SHA_RE.match(sha):
            continue
        validated.append((standards, spec, int(unresolved_raw), sha))
    return validated


def detect_verdict_ambiguity(text: str) -> bool:
    """True when output carries >=2 complete, mutually conflicting valid verdict blocks."""
    cleaned = ANSI_ESCAPE_RE.sub("", text or "").replace("\r\n", "\n").replace("\r", "\n")
    return len(set(_validated_verdict_blocks(cleaned))) > 1


def parse_review_verdict(
    text: str,
    *,
    context: str,
    reviewer_model: str,
    primary_exhaustion_evidence: str | None = None,
) -> ReviewVerdict | None:
    cleaned_text = ANSI_ESCAPE_RE.sub("", text or "").replace("\r\n", "\n").replace("\r", "\n")
    validated = _validated_verdict_blocks(cleaned_text)
    if not validated:
        return None
    distinct = set(validated)
    if len(distinct) > 1:
        # Conflicting complete blocks -> fail-closed (never last-wins).
        return None
    standards, spec, unresolved, reviewed_sha = validated[0]
    return ReviewVerdict(
        standards=standards,
        spec=spec,
        unresolved=unresolved,
        reviewed_sha=reviewed_sha,
        context=context,
        reviewer_model=reviewer_model,
        raw_output=cleaned_text,
        primary_exhaustion_evidence=primary_exhaustion_evidence,
    )


def parse_hc_run_id(stdout: str) -> str:
    text = stdout.strip()
    if not text:
        raise BlockedError("hc_run_empty_output", "hc run returned empty stdout")
    try:
        payload = json.loads(text)
    except ValueError as exc:
        raise BlockedError("hc_run_invalid_json", f"hc run output was not JSON: {text[:200]}") from exc
    if isinstance(payload, dict):
        for key in ("address", "id", "pane_id", "session_id"):
            val = payload.get(key)
            if isinstance(val, str) and val.strip():
                candidate = val.strip()
                # Reject flag-like values (e.g. `--all`, `-a`) that would become
                # `hc kill --all` and any id outside the strict safe whitelist.
                if candidate.startswith("-") or not HC_ID_SAFE_RE.fullmatch(candidate):
                    raise BlockedError(
                        "hc_run_invalid_id",
                        f"Refusing unsafe hc run/pane id: {candidate!r}",
                    )
                return candidate
    raise BlockedError("hc_run_missing_id", f"hc run JSON missing id field: {text[:200]}")


def _validate_issue_number(value: Any) -> int:
    """Shared numeric admission for `--issues` and JSON batch entries."""
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"Invalid issue number: {value!r}")
    if value <= 0:
        raise ValueError(f"Invalid issue number: {value!r}")
    return value


def parse_batch_file(path: pathlib.Path) -> list[tuple[str | None, list[int]]]:
    """Parse a --batch chain file: JSON `[{"chain": ..., "issues": [...]}]` or lines `chain: 1,2,3`."""
    text = path.read_text(encoding="utf-8").strip()
    chains: list[tuple[str | None, list[int]]] = []
    if text.startswith("["):
        try:
            payload = json.loads(text)
        except ValueError as exc:
            raise ValueError(f"invalid JSON batch file {path}: {exc}") from exc
        if not isinstance(payload, list):
            raise ValueError(f"batch JSON must be a list in {path}")
        for item in payload:
            if not isinstance(item, dict) or "issues" not in item:
                raise ValueError(f"batch JSON entry missing 'issues' in {path}")
            raw_issues = item["issues"]
            if not isinstance(raw_issues, list) or not raw_issues:
                raise ValueError(f"empty 'issues' list in batch file {path}")
            issues = [_validate_issue_number(n) for n in raw_issues]
            chain_name = item.get("chain")
            if chain_name is not None and not isinstance(chain_name, str):
                raise ValueError(f"invalid 'chain' value in batch file {path}")
            chains.append((chain_name, issues))
    else:
        for raw in text.splitlines():
            line = raw.split("#", 1)[0].strip()
            if not line:
                continue
            name, _, nums = line.rpartition(":")
            chains.append((name.strip() or None, parse_issues_arg(nums)))
    if not chains or any(not issues for _, issues in chains):
        raise ValueError(f"empty chain in batch file {path}")
    flat = [n for _, issues in chains for n in issues]
    if len(flat) != len(set(flat)):
        raise ValueError("an issue appears in more than one chain")
    return chains

