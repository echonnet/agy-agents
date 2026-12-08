#!/usr/bin/env python3
"""PreToolUse hook for agy-harness preventing Neon subagent leakage and repo edits."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

ALLOW_DECISION: dict[str, str] = {"decision": "allow"}
ALLOWED_SUBAGENT_MODELS = frozenset({"flash", "flash_lite", "pro"})
EDIT_TOOLS = frozenset(
    {
        "edit_file",
        "write_file",
        "replace_file_content",
        "multi_replace_file_content",
        "write_to_file",
    }
)
NON_NEON_HINTS = ("hydrogen", "flash", "carbon", "claude")
# Subagents that run on Hydrogen (model: flash) even when their parent
# conversation was started on a Neon model. Trusting the structured agentName
# preserves Hydrogen step-1 execution before any transcript exists.
HYDROGEN_AGENT_NAMES = frozenset({"coder", "explore", "cleaner", "lane-reader"})
MASTER_AGENT_NAME = "agy-master"
MASTER_ALLOWED_SUBAGENT_TYPES = frozenset({"lane-reader"})
RUN_WORKFLOW_TOOL = "run_workflow"
TRANSCRIPT_TAIL_BYTES = 256 * 1024
DEFAULT_BRAIN_ROOT = Path("~/.gemini/antigravity-cli/brain")

INVOKE_SUBAGENT_DENY_REASON = (
    "Blocked by agy-harness neon-guard: invoke_subagent must pass Model='flash' "
    "(or 'flash_lite'/'pro' -> Hydrogen), never 'inherit' or omitted, "
    "to prevent Neon subagent leakage."
)
MASTER_INVOKE_SUBAGENT_DENY_REASON = (
    "Blocked by agy-harness neon-guard: the agy-master brain may invoke_subagent "
    "TypeName='lane-reader' ONLY (Model='flash'). Delivery/recon subagents "
    "('explore', 'coder', 'cleaner', 'repo-coordinator', 'backlog-triager', ...) "
    "are forbidden in /agy-master; delivery belongs to scripts/lane-run.py."
)
MASTER_RUN_WORKFLOW_DENY_REASON = (
    "Blocked by agy-harness neon-guard: agy-master must not call run_workflow. "
    "Lane delivery belongs to scripts/lane-run.py and recon to the read-only "
    "lane-reader subagent."
)
NEON_EDIT_DENY_REASON = (
    "Blocked by agy-harness neon-guard: Neon main agent cannot edit/write repo files "
    "directly. Delegate code/config/doc edits to the Hydrogen 'coder' subagent "
    "(TypeName='coder', Model='flash') to preserve Neon context. "
    "Artifacts under .gemini/antigravity-cli/brain/ remain allowed."
)
PAYLOAD_PARSE_DENY_REASON = (
    "Blocked by agy-harness neon-guard: failed to parse hook payload, args, or missing toolCall "
    "(fail-closed)."
)


def _warn(message: str) -> None:
    """Emit a diagnostic warning to stderr so fail-closed/fallback paths are observable."""
    try:
        sys.stderr.write(f"[neon-guard] {message}\n")
    except OSError:
        pass


def get_brain_root() -> Path:
    """Return the resolved antigravity brain root, honoring AGY_BRAIN_ROOT."""
    override = os.environ.get("AGY_BRAIN_ROOT", "").strip()
    base = Path(override) if override else DEFAULT_BRAIN_ROOT
    return base.expanduser().resolve(strict=False)


def _is_safe_conversation_id(conversation_id: object) -> bool:
    """Return True if conversation_id is a safe single path segment."""
    if not isinstance(conversation_id, str) or not conversation_id:
        return False
    if conversation_id in {".", ".."}:
        return False
    return (
        "/" not in conversation_id
        and "\\" not in conversation_id
        and ".." not in conversation_id
        and "\x00" not in conversation_id
    )


def _resolve_transcript_path(
    conversation_id: object,
    brain_root: Path | str,
    transcript_path: object = None,
) -> Path | None:
    """Resolve the transcript JSONL file path from payload or brain_root."""
    if isinstance(transcript_path, str) and transcript_path.strip():
        try:
            candidate = Path(transcript_path).expanduser().resolve(strict=False)
            if candidate.is_file():
                return candidate
        except OSError as exc:
            _warn(f"transcriptPath lookup error for {transcript_path!r}: {exc}")

    if not _is_safe_conversation_id(conversation_id):
        if conversation_id is not None and conversation_id != "":
            _warn(f"unsafe conversationId {conversation_id!r}; skipping transcript lookup")
        return None

    try:
        resolved_root = Path(brain_root).expanduser().resolve(strict=False)
        conv_dir = (resolved_root / str(conversation_id)).resolve(strict=False)
        if conv_dir == resolved_root or not conv_dir.is_relative_to(resolved_root):
            return None
        candidate = conv_dir / ".system_generated" / "logs" / "transcript.jsonl"
        return candidate if candidate.is_file() else None
    except OSError as exc:
        _warn(f"transcript path lookup error: {exc}")
        return None


def _extract_latest_model_from_jsonl(transcript_path: Path) -> str | None:
    """Return the newest top-level JSONL model string (PLANNER_RESPONSE or untyped)."""
    try:
        with transcript_path.open("rb") as handle:
            handle.seek(0, os.SEEK_END)
            size = handle.tell()
            truncated = size > TRANSCRIPT_TAIL_BYTES
            handle.seek(max(0, size - TRANSCRIPT_TAIL_BYTES), os.SEEK_SET)
            tail = handle.read().decode("utf-8", errors="replace")
    except OSError as exc:
        _warn(f"failed to read transcript {transcript_path}: {exc}")
        return None

    if truncated and "\n" in tail:
        tail = tail.split("\n", 1)[1]

    decode_errors = 0
    for line in reversed(tail.splitlines()):
        stripped = line.strip()
        if not stripped or '"model"' not in stripped:
            continue
        try:
            obj = json.loads(stripped)
        except json.JSONDecodeError:
            decode_errors += 1
            continue
        if not isinstance(obj, dict):
            continue
        rec_type = obj.get("type")
        if rec_type is not None and rec_type != "PLANNER_RESPONSE":
            continue
        model_val = obj.get("model")
        if isinstance(model_val, str) and model_val.strip():
            return model_val.strip()

    scope = f"last {TRANSCRIPT_TAIL_BYTES} bytes" if truncated else "transcript"
    suffix = f" ({decode_errors} malformed JSONL lines)" if decode_errors else ""
    _warn(f"transcript tail miss: no PLANNER_RESPONSE model found in {scope} of {transcript_path}{suffix}")
    return None


def detect_is_neon(
    model_name: object,
    conversation_id: object,
    brain_root: Path | str,
    transcript_path: object = None,
    *,
    parent_conversation_id: object = None,
    agent_name: object = None,
) -> bool:
    """Detect whether the current session must be guarded as Neon (fail-closed True).

    Structured stdin fields are authoritative: an explicit ``modelName`` wins
    (Neon checked before non-Neon hints), then a known Hydrogen ``agentName``
    (subagents enforced onto Hydrogen via invoke_subagent guard, preserving
    step-1 edits before a child transcript exists), and only then the transcript
    fallback keyed by ``conversationId`` / ``parentConversationId``. Any missing,
    unreadable, or unrecognized transcript model fails closed (returns ``True``).
    """
    lowered = model_name.strip().lower() if isinstance(model_name, str) else ""
    if "neon" in lowered:
        return True
    if any(hint in lowered for hint in NON_NEON_HINTS):
        return False

    resolved_agent = agent_name.strip().lower() if isinstance(agent_name, str) else ""
    if resolved_agent in HYDROGEN_AGENT_NAMES:
        return False

    resolved_transcript = _resolve_transcript_path(
        conversation_id, brain_root, transcript_path=transcript_path
    )
    if resolved_transcript is None and isinstance(parent_conversation_id, str):
        resolved_transcript = _resolve_transcript_path(parent_conversation_id, brain_root)
    if resolved_transcript is None:
        _warn(
            f"transcript not resolved for model={model_name!r} "
            f"conversationId={conversation_id!r} "
            f"parentConversationId={parent_conversation_id!r}; failing closed"
        )
        return True

    latest_model = _extract_latest_model_from_jsonl(resolved_transcript)
    if not latest_model:
        _warn(f"no model resolved from {resolved_transcript}; failing closed")
        return True
    latest_lower = latest_model.lower()
    if "neon" in latest_lower:
        return True
    if any(hint in latest_lower for hint in NON_NEON_HINTS):
        return False
    _warn(f"unrecognized transcript model {latest_model!r} in {resolved_transcript}; failing closed")
    return True


def _structured_agent_name(payload: dict[str, object]) -> str:
    """Return the normalized structured agentName from the hook payload."""
    raw = payload.get("agentName")
    return raw.strip().lower() if isinstance(raw, str) else ""


def _is_agy_master(payload: dict[str, object]) -> bool:
    return _structured_agent_name(payload) == MASTER_AGENT_NAME


def _structured_type_name(args: dict[str, object]) -> str:
    """Return the normalized structured TypeName from invoke_subagent args."""
    raw = _get_arg_ci(args, "TypeName", "typeName", "type")
    return raw.strip().lower() if isinstance(raw, str) else ""


def _is_inside_allowed_root(
    target_path: object,
    allowed_roots: list[Path],
    agent_cwd: object = None,
) -> bool:
    """Return True iff target_path resolves strictly inside any allowed root."""
    if not isinstance(target_path, str) or not target_path.strip():
        return False
    try:
        expanded = Path(target_path).expanduser()
        if not expanded.is_absolute() and isinstance(agent_cwd, str) and agent_cwd.strip():
            expanded = Path(agent_cwd).expanduser() / expanded
        resolved_target = expanded.resolve(strict=False)
        for root in allowed_roots:
            resolved_root = root.expanduser().resolve(strict=False)
            if resolved_target != resolved_root and resolved_target.is_relative_to(resolved_root):
                return True
        return False
    except OSError as exc:
        _warn(f"allowed-root path check error for {target_path!r}: {exc}")
        return False


def _parse_args(raw_args: object) -> dict[str, object]:
    """Normalize toolCall.args from dict or JSON string into a dict (fail-closed)."""
    if raw_args is None:
        _warn("missing toolCall.args (None); failing closed")
        raise ValueError("missing toolCall.args")
    if isinstance(raw_args, dict):
        return raw_args
    if isinstance(raw_args, str):
        if not raw_args.strip():
            _warn("empty toolCall.args string; failing closed")
            raise ValueError("empty toolCall.args string")
        try:
            parsed = json.loads(raw_args)
        except json.JSONDecodeError as exc:
            _warn(f"failed to parse toolCall.args JSON: {exc}; failing closed")
            raise ValueError(f"malformed toolCall.args JSON: {exc}") from exc
        if isinstance(parsed, dict):
            return parsed
        _warn(
            f"toolCall.args JSON decoded to {type(parsed).__name__}, expected dict; failing closed"
        )
        raise ValueError(f"toolCall.args JSON decoded to {type(parsed).__name__}")
    _warn(f"unexpected toolCall.args type {type(raw_args).__name__}; failing closed")
    raise ValueError(f"unexpected toolCall.args type {type(raw_args).__name__}")


def _get_arg_ci(args: dict[str, object], *names: str) -> object:
    """Case-insensitive lookup across candidate argument names."""
    for name in names:
        if name in args:
            return args[name]
    lowered = {k.lower(): v for k, v in args.items() if isinstance(k, str)}
    for name in names:
        val = lowered.get(name.lower())
        if val is not None:
            return val
    return None


def evaluate_payload(payload: object, brain_root: Path | None = None) -> dict[str, str]:
    """Evaluate a PreToolUse hook payload and return a hook decision dict."""
    if not isinstance(payload, dict):
        _warn(f"invalid payload type {type(payload).__name__}; failing closed")
        return {"decision": "deny", "reason": PAYLOAD_PARSE_DENY_REASON}
    tool_call = payload.get("toolCall")
    if not isinstance(tool_call, dict):
        _warn("missing or invalid toolCall in payload; failing closed")
        return {"decision": "deny", "reason": PAYLOAD_PARSE_DENY_REASON}

    tool_name = tool_call.get("name")
    try:
        args = _parse_args(tool_call.get("args"))
    except ValueError:
        return {"decision": "deny", "reason": PAYLOAD_PARSE_DENY_REASON}
    is_master = _is_agy_master(payload)

    if tool_name == RUN_WORKFLOW_TOOL and is_master:
        _warn("agy-master run_workflow blocked by structured agentName")
        return {"decision": "deny", "reason": MASTER_RUN_WORKFLOW_DENY_REASON}

    if tool_name == "invoke_subagent":
        if is_master and _structured_type_name(args) not in MASTER_ALLOWED_SUBAGENT_TYPES:
            _warn(
                "agy-master invoke_subagent blocked for TypeName="
                f"{_get_arg_ci(args, 'TypeName', 'typeName', 'type')!r}"
            )
            return {"decision": "deny", "reason": MASTER_INVOKE_SUBAGENT_DENY_REASON}
        raw_model = _get_arg_ci(args, "Model", "model")
        model_tier = raw_model.strip().lower() if isinstance(raw_model, str) else ""
        if model_tier not in ALLOWED_SUBAGENT_MODELS:
            return {"decision": "deny", "reason": INVOKE_SUBAGENT_DENY_REASON}
        return dict(ALLOW_DECISION)

    if tool_name in EDIT_TOOLS:
        resolved_root = (
            Path(brain_root).expanduser().resolve(strict=False)
            if brain_root is not None
            else get_brain_root()
        )
        if not (
            is_master
            or detect_is_neon(
                payload.get("modelName"),
                payload.get("conversationId"),
                resolved_root,
                transcript_path=payload.get("transcriptPath"),
                parent_conversation_id=payload.get("parentConversationId"),
                agent_name=payload.get("agentName"),
            )
        ):
            return dict(ALLOW_DECISION)

        allowed_roots = [resolved_root]
        artifact_dir = payload.get("artifactDirectoryPath")
        if isinstance(artifact_dir, str) and artifact_dir.strip():
            allowed_roots.append(Path(artifact_dir))

        target = _get_arg_ci(args, "Path", "TargetFile", "path") or ""
        if _is_inside_allowed_root(target, allowed_roots, payload.get("cwd")):
            return dict(ALLOW_DECISION)
        return {"decision": "deny", "reason": NEON_EDIT_DENY_REASON}

    return dict(ALLOW_DECISION)


def main() -> int:
    """Read PreToolUse JSON from stdin and emit decision JSON to stdout."""
    exit_code = 0
    try:
        raw_stdin = sys.stdin.read()
        if not raw_stdin.strip():
            raise ValueError("empty stdin hook payload")
        payload = json.loads(raw_stdin)
        if not isinstance(payload, dict) or not isinstance(payload.get("toolCall"), dict):
            _warn("invalid hook payload or missing toolCall; failing closed")
            decision = {"decision": "deny", "reason": PAYLOAD_PARSE_DENY_REASON}
            exit_code = 1
        else:
            decision = evaluate_payload(payload)
    except Exception as exc:
        _warn(f"hook parse/evaluation error ({type(exc).__name__}): {exc}; failing closed")
        decision = {
            "decision": "deny",
            "reason": f"{PAYLOAD_PARSE_DENY_REASON} ({type(exc).__name__})",
        }
        exit_code = 1

    try:
        sys.stdout.write(json.dumps(decision) + "\n")
    except OSError:
        return 1
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
