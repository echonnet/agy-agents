"""Unit and subprocess tests for plugins/agy-harness/scripts/neon_guard_hook.py."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
PLUGIN_DIR = REPO_ROOT / "plugins" / "agy-harness"
HOOK_SCRIPTS_DIR = PLUGIN_DIR / "scripts"
if str(HOOK_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(HOOK_SCRIPTS_DIR))

import neon_guard_hook  # noqa: E402

ALLOW = {"decision": "allow"}


def _make_payload(
    tool_name: str,
    args: dict[str, object] | str,
    *,
    model_name: str = "auto",
    conversation_id: str = "conv-123",
    cwd: str | None = None,
    transcript_path: str | None = None,
    artifact_dir: str | None = None,
    agent_name: str | None = None,
    parent_conversation_id: str | None = None,
) -> dict[str, object]:
    payload: dict[str, object] = {
        "conversationId": conversation_id,
        "modelName": model_name,
        "toolCall": {
            "id": "toolu_01",
            "name": tool_name,
            "args": args,
        },
    }
    if cwd is not None:
        payload["cwd"] = cwd
    if transcript_path is not None:
        payload["transcriptPath"] = transcript_path
    if artifact_dir is not None:
        payload["artifactDirectoryPath"] = artifact_dir
    if agent_name is not None:
        payload["agentName"] = agent_name
    if parent_conversation_id is not None:
        payload["parentConversationId"] = parent_conversation_id
    return payload


def _write_transcript(brain_root: Path, conv_id: str, lines: list[str]) -> Path:
    transcript = brain_root / conv_id / ".system_generated" / "logs" / "transcript.jsonl"
    transcript.parent.mkdir(parents=True, exist_ok=True)
    transcript.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return transcript


@pytest.mark.parametrize(
    "args",
    [
        {},
        {"Model": ""},
        {"Model": "   "},
        {"Model": "inherit"},
        {"Model": "INHERIT"},
        {"model": "inherit"},
        {"Model": "neon"},
        {"Model": "gemini-4-neon-medium"},
    ],
)
def test_invoke_subagent_denies_missing_empty_inherit_or_unknown(
    tmp_path: Path, args: dict[str, object]
) -> None:
    payload = _make_payload("invoke_subagent", args, model_name="gemini-4-hydrogen-tiered-high")
    result = neon_guard_hook.evaluate_payload(payload, brain_root=tmp_path)
    assert result["decision"] == "deny"
    assert "Model='flash'" in result["reason"]


@pytest.mark.parametrize(
    "args",
    [
        {"Model": "flash"},
        {"Model": "flash_lite"},
        {"Model": "pro"},
        {"Model": "FLASH"},
        {"Model": "Pro"},
        {"model": "flash_lite"},
        json.dumps({"Model": "flash"}),
    ],
)
def test_invoke_subagent_allows_explicit_cheap_tiers(
    tmp_path: Path, args: dict[str, object] | str
) -> None:
    payload = _make_payload("invoke_subagent", args, model_name="gemini-4-neon-medium")
    result = neon_guard_hook.evaluate_payload(payload, brain_root=tmp_path)
    assert result == ALLOW


@pytest.mark.parametrize(
    ("tool_name", "path_key"),
    [
        ("edit_file", "Path"),
        ("write_file", "Path"),
        ("replace_file_content", "TargetFile"),
        ("multi_replace_file_content", "TargetFile"),
        ("write_to_file", "TargetFile"),
        ("edit_file", "path"),
    ],
)
def test_neon_blocks_repo_edits_across_edit_tools(
    tmp_path: Path, tool_name: str, path_key: str
) -> None:
    repo_target = str(REPO_ROOT / "README.md")
    payload = _make_payload(
        tool_name,
        {path_key: repo_target},
        model_name="gemini-4-neon-medium",
    )
    result = neon_guard_hook.evaluate_payload(payload, brain_root=tmp_path)
    assert result["decision"] == "deny"
    assert "coder" in result["reason"]


@pytest.mark.parametrize("tool_name", ["write_file", "edit_file"])
def test_neon_allows_edits_inside_brain_root_and_artifact_dir(
    tmp_path: Path, tool_name: str
) -> None:
    brain_artifact = tmp_path / "conv-123" / "scratch" / "plan.md"
    payload = _make_payload(
        tool_name,
        {"Path": str(brain_artifact)},
        model_name="gemini-4-neon-medium",
    )
    assert neon_guard_hook.evaluate_payload(payload, brain_root=tmp_path) == ALLOW

    custom_artifact_dir = tmp_path / "custom-artifacts"
    custom_file = custom_artifact_dir / "report.md"
    payload_custom = _make_payload(
        tool_name,
        {"Path": str(custom_file)},
        model_name="gemini-4-neon-medium",
        artifact_dir=str(custom_artifact_dir),
    )
    assert (
        neon_guard_hook.evaluate_payload(payload_custom, brain_root=tmp_path / "other-brain")
        == ALLOW
    )


def test_neon_blocks_brain_root_traversal_and_root_itself(tmp_path: Path) -> None:
    escaped_path = tmp_path / "conv-123" / ".." / ".." / "etc" / "passwd"
    payload = _make_payload(
        "write_file",
        {"Path": str(escaped_path)},
        model_name="gemini-4-neon-medium",
    )
    assert neon_guard_hook.evaluate_payload(payload, brain_root=tmp_path)["decision"] == "deny"

    root_payload = _make_payload(
        "write_file",
        {"Path": str(tmp_path)},
        model_name="gemini-4-neon-medium",
    )
    assert neon_guard_hook.evaluate_payload(root_payload, brain_root=tmp_path)["decision"] == "deny"


@pytest.mark.parametrize(
    "model_name",
    [
        "gemini-4-hydrogen-tiered-high",
        "gemini-3-flash-preview",
        "carbon-1.0",
        "claude-sonnet-4-5",
    ],
)
@pytest.mark.parametrize("tool_name", ["edit_file", "write_file"])
def test_non_neon_models_allow_repo_edits(
    tmp_path: Path, model_name: str, tool_name: str
) -> None:
    payload = _make_payload(
        tool_name,
        {"Path": str(REPO_ROOT / "README.md")},
        model_name=model_name,
    )
    assert neon_guard_hook.evaluate_payload(payload, brain_root=tmp_path) == ALLOW


def test_auto_model_uses_structured_jsonl_planner_response(tmp_path: Path) -> None:
    repo_target = str(REPO_ROOT / "README.md")

    _write_transcript(
        tmp_path,
        "conv-neon",
        [
            json.dumps({"type": "PLANNER_RESPONSE", "model": "gemini-4-hydrogen-tiered-high"}),
            json.dumps({"type": "PLANNER_RESPONSE", "model": "gemini-4-neon-medium"}),
        ],
    )
    assert (
        neon_guard_hook.evaluate_payload(
            _make_payload("edit_file", {"Path": repo_target}, conversation_id="conv-neon"),
            brain_root=tmp_path,
        )["decision"]
        == "deny"
    )

    _write_transcript(
        tmp_path,
        "conv-hydrogen",
        [json.dumps({"type": "PLANNER_RESPONSE", "model": "gemini-4-hydrogen-tiered-high"})],
    )
    assert (
        neon_guard_hook.evaluate_payload(
            _make_payload("write_file", {"Path": repo_target}, conversation_id="conv-hydrogen"),
            brain_root=tmp_path,
        )
        == ALLOW
    )

    # Regression: Hydrogen coder editing a test mentioning "gemini-4-neon-medium" MUST stay allowed.
    _write_transcript(
        tmp_path,
        "conv-hydrogen-mentions-neon",
        [
            json.dumps({"type": "PLANNER_RESPONSE", "model": "gemini-4-hydrogen-tiered-high"}),
            json.dumps({"type": "GENERIC", "content": 'assert model_name == "gemini-4-neon-medium"'}),
            json.dumps({"type": "SYSTEM_MESSAGE", "model": "gemini-4-neon-high"}),
            "{malformed json line with gemini-4-neon-xhigh}",
        ],
    )
    assert (
        neon_guard_hook.evaluate_payload(
            _make_payload(
                "edit_file",
                {"Path": repo_target},
                conversation_id="conv-hydrogen-mentions-neon",
            ),
            brain_root=tmp_path,
        )
        == ALLOW
    )

    # Mid-session switch from neon -> hydrogen allows repo edits.
    _write_transcript(
        tmp_path,
        "conv-switched",
        [
            json.dumps({"type": "PLANNER_RESPONSE", "model": "gemini-4-neon-medium"}),
            json.dumps({"type": "PLANNER_RESPONSE", "model": "gemini-4-hydrogen-tiered-high"}),
        ],
    )
    assert (
        neon_guard_hook.evaluate_payload(
            _make_payload("edit_file", {"Path": repo_target}, conversation_id="conv-switched"),
            brain_root=tmp_path,
        )
        == ALLOW
    )

    # Direct transcriptPath in stdin payload works even when conversationId differs.
    direct_transcript = tmp_path / "direct.jsonl"
    direct_transcript.write_text(
        json.dumps({"type": "PLANNER_RESPONSE", "model": "gemini-4-neon-high"}) + "\n",
        encoding="utf-8",
    )
    assert (
        neon_guard_hook.evaluate_payload(
            _make_payload(
                "edit_file",
                {"Path": repo_target},
                conversation_id="unused",
                transcript_path=str(direct_transcript),
            ),
            brain_root=tmp_path,
        )["decision"]
        == "deny"
    )

    # Missing transcript fails closed so unverified sessions cannot bypass Neon guard.
    assert (
        neon_guard_hook.evaluate_payload(
            _make_payload("edit_file", {"Path": repo_target}, conversation_id="conv-missing"),
            brain_root=tmp_path,
        )["decision"]
        == "deny"
    )


def test_auto_model_reads_large_transcript_tail_and_guards_unsafe_conv_id(
    tmp_path: Path,
) -> None:
    padding = json.dumps({"type": "GENERIC", "content": "x" * (300 * 1024)})
    _write_transcript(
        tmp_path,
        "conv-large",
        [
            json.dumps({"type": "PLANNER_RESPONSE", "model": "gemini-4-hydrogen-tiered-high"}),
            padding,
            json.dumps({"type": "PLANNER_RESPONSE", "model": "gemini-4-neon-medium"}),
        ],
    )
    assert neon_guard_hook.detect_is_neon("auto", "conv-large", tmp_path) is True
    assert neon_guard_hook.detect_is_neon("auto", "../conv-large", tmp_path) is True
    assert neon_guard_hook.detect_is_neon("auto", "conv/large", tmp_path) is True


def test_subprocess_e2e_from_plugin_dir(tmp_path: Path) -> None:
    env = os.environ.copy()
    env["AGY_BRAIN_ROOT"] = str(tmp_path)

    def _run_hook(stdin_text: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            ["python3", "scripts/neon_guard_hook.py"],
            cwd=PLUGIN_DIR,
            env=env,
            input=stdin_text,
            text=True,
            capture_output=True,
            check=False,
        )

    # 1. Malformed JSON -> fail-closed exit 0 with explicit deny decision + diagnostic warning.
    malformed = _run_hook("{not valid json")
    assert malformed.returncode == 0
    malformed_json = json.loads(malformed.stdout)
    assert malformed_json["decision"] == "deny"
    assert "fail-closed" in malformed_json["reason"]
    assert "[neon-guard]" in malformed.stderr

    # 2. invoke_subagent with inherit -> deny.
    inherit_res = _run_hook(
        json.dumps(_make_payload("invoke_subagent", {"Model": "inherit"}))
    )
    assert inherit_res.returncode == 0
    assert json.loads(inherit_res.stdout)["decision"] == "deny"

    # 3. invoke_subagent with flash -> explicit allow.
    flash_res = _run_hook(
        json.dumps(_make_payload("invoke_subagent", {"Model": "flash"}))
    )
    assert flash_res.returncode == 0
    assert json.loads(flash_res.stdout) == ALLOW

    # 4. Neon transcript + repo edit -> deny; brain artifact write -> explicit allow.
    _write_transcript(
        tmp_path,
        "conv-e2e",
        [json.dumps({"type": "PLANNER_RESPONSE", "model": "gemini-4-neon-medium"})],
    )
    repo_edit = _run_hook(
        json.dumps(
            _make_payload(
                "edit_file",
                {"Path": str(REPO_ROOT / "README.md")},
                conversation_id="conv-e2e",
            )
        )
    )
    assert repo_edit.returncode == 0
    assert json.loads(repo_edit.stdout)["decision"] == "deny"

    brain_write = _run_hook(
        json.dumps(
            _make_payload(
                "write_file",
                {"Path": str(tmp_path / "conv-e2e" / "plan.md")},
                conversation_id="conv-e2e",
            )
        )
    )
    assert brain_write.returncode == 0
    assert json.loads(brain_write.stdout) == ALLOW


@pytest.mark.parametrize(
    "args",
    [
        {},
        {"Model": ""},
        {"Model": "inherit"},
        {"model": "INHERIT"},
        {"Model": None},
        {"Model": 123},
        {"Model": "neon"},
        "{not-valid-json",
    ],
)
def test_neon_invoke_subagent_strictly_blocks_missing_inherit_or_invalid_model(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], args: dict[str, object] | str
) -> None:
    payload_direct = _make_payload(
        "invoke_subagent",
        args,
        model_name="gemini-4-neon-medium",
    )
    res_direct = neon_guard_hook.evaluate_payload(payload_direct, brain_root=tmp_path)
    assert res_direct["decision"] == "deny"

    _write_transcript(
        tmp_path,
        "conv-neon-sub",
        [json.dumps({"type": "PLANNER_RESPONSE", "model": "gemini-4-neon-high"})],
    )
    payload_auto = _make_payload(
        "invoke_subagent",
        args,
        model_name="auto",
        conversation_id="conv-neon-sub",
    )
    res_auto = neon_guard_hook.evaluate_payload(payload_auto, brain_root=tmp_path)
    assert res_auto["decision"] == "deny"
    if isinstance(args, str):
        assert "[neon-guard]" in capsys.readouterr().err


def test_diagnostics_and_fail_closed_parse_guards(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    # 1. Missing transcript fails closed and emits diagnostic warning.
    res_missing = neon_guard_hook.evaluate_payload(
        _make_payload("edit_file", {"Path": str(REPO_ROOT / "README.md")}, conversation_id="conv-nope"),
        brain_root=tmp_path,
    )
    assert res_missing["decision"] == "deny"
    err = capsys.readouterr().err
    assert "[neon-guard]" in err
    assert "transcript not resolved" in err
    assert "failing closed" in err

    # 2. Unsafe conversationId fails closed and emits diagnostic warning.
    assert neon_guard_hook.detect_is_neon("auto", "../escape", tmp_path) is True
    err = capsys.readouterr().err
    assert "[neon-guard]" in err
    assert "unsafe conversationId" in err

    # 3. Transcript tail miss (>256KB trailing padding pushes PLANNER_RESPONSE out of tail) fails closed.
    padding = json.dumps({"type": "GENERIC", "content": "x" * (300 * 1024)})
    _write_transcript(
        tmp_path,
        "conv-tail-miss",
        [
            json.dumps({"type": "PLANNER_RESPONSE", "model": "gemini-4-neon-medium"}),
            padding,
        ],
    )
    assert neon_guard_hook.detect_is_neon("auto", "conv-tail-miss", tmp_path) is True
    err = capsys.readouterr().err
    assert "[neon-guard]" in err
    assert "transcript tail miss" in err

    # 4. Invalid payload / missing toolCall / malformed args fail closed and emit warning.
    assert neon_guard_hook.evaluate_payload(["not-a-dict"], brain_root=tmp_path)["decision"] == "deny"
    assert "[neon-guard]" in capsys.readouterr().err
    assert neon_guard_hook.evaluate_payload({"modelName": "auto"}, brain_root=tmp_path)["decision"] == "deny"
    assert "[neon-guard]" in capsys.readouterr().err
    assert (
        neon_guard_hook.evaluate_payload(
            _make_payload("edit_file", "{bad-json", model_name="gemini-4-hydrogen-tiered-high"),
            brain_root=tmp_path,
        )["decision"]
        == "deny"
    )
    assert "[neon-guard]" in capsys.readouterr().err

    # 5. Unreadable transcript OSError emits diagnostic warning.
    transcript = _write_transcript(
        tmp_path,
        "conv-oserror",
        [json.dumps({"type": "PLANNER_RESPONSE", "model": "gemini-4-neon-medium"})],
    )

    def _boom(*args: object, **kwargs: object) -> object:
        raise OSError("permission denied")

    monkeypatch.setattr(Path, "open", _boom)
    assert neon_guard_hook._extract_latest_model_from_jsonl(transcript) is None
    err = capsys.readouterr().err
    assert "[neon-guard]" in err
    assert "failed to read transcript" in err


@pytest.mark.parametrize(
    "args",
    [
        {"TypeName": "explore", "Model": "flash"},
        {"TypeName": "coder", "Model": "flash"},
        {"TypeName": "cleaner", "Model": "flash"},
        {"TypeName": "repo-coordinator", "Model": "flash"},
        {"TypeName": "backlog-triager", "Model": "flash"},
        {"TypeName": "", "Model": "flash"},
        {"Model": "flash"},
        {"TypeName": None, "Model": "flash"},
        {"TypeName": 123, "Model": "flash"},
        json.dumps({"TypeName": "explore", "Model": "flash"}),
    ],
)
def test_agy_master_denies_non_lane_reader_subagents(
    tmp_path: Path, args: dict[str, object] | str
) -> None:
    payload = _make_payload(
        "invoke_subagent",
        args,
        model_name="gemini-4-hydrogen-high",
        agent_name="agy-master",
    )
    result = neon_guard_hook.evaluate_payload(payload, brain_root=tmp_path)
    assert result["decision"] == "deny"
    assert "lane-reader" in result["reason"]


@pytest.mark.parametrize(
    "args",
    [
        {"TypeName": "lane-reader", "Model": "flash"},
        {"typename": "lane-reader", "model": "flash"},
        {"TypeName": "LANE-READER", "Model": "FLASH"},
        json.dumps({"TypeName": "lane-reader", "Model": "flash"}),
    ],
)
def test_agy_master_allows_lane_reader_only(
    tmp_path: Path, args: dict[str, object] | str
) -> None:
    payload = _make_payload(
        "invoke_subagent",
        args,
        model_name="gemini-4-hydrogen-high",
        agent_name="agy-master",
    )
    assert neon_guard_hook.evaluate_payload(payload, brain_root=tmp_path) == ALLOW


def test_agy_master_denies_run_workflow_outside_general_agy(tmp_path: Path) -> None:
    master_payload = _make_payload(
        "run_workflow",
        {"workflow": "repo-audit"},
        model_name="gemini-4-hydrogen-high",
        agent_name="agy-master",
    )
    master_result = neon_guard_hook.evaluate_payload(master_payload, brain_root=tmp_path)
    assert master_result["decision"] == "deny"
    assert "run_workflow" in master_result["reason"]

    # `general agy` keeps full native capabilities, including run_workflow.
    general_payload = _make_payload(
        "run_workflow",
        {"workflow": "repo-audit"},
        model_name="gemini-4-hydrogen-high",
        agent_name="",
    )
    assert neon_guard_hook.evaluate_payload(general_payload, brain_root=tmp_path) == ALLOW


def test_structured_model_name_precedes_transcript_fallback(tmp_path: Path) -> None:
    repo_target = str(REPO_ROOT / "README.md")
    _write_transcript(
        tmp_path,
        "conv-neon-parent",
        [json.dumps({"type": "PLANNER_RESPONSE", "model": "gemini-4-neon-medium"})],
    )
    _write_transcript(
        tmp_path,
        "conv-hydrogen-parent",
        [json.dumps({"type": "PLANNER_RESPONSE", "model": "gemini-4-hydrogen-tiered-high"})],
    )

    # Explicit structured Hydrogen model wins over a Neon parent transcript.
    assert (
        neon_guard_hook.evaluate_payload(
            _make_payload(
                "edit_file",
                {"Path": repo_target},
                model_name="gemini-4-hydrogen-tiered-high",
                conversation_id="conv-neon-parent",
            ),
            brain_root=tmp_path,
        )
        == ALLOW
    )

    # Explicit structured Neon model wins over a Hydrogen parent transcript.
    assert (
        neon_guard_hook.evaluate_payload(
            _make_payload(
                "edit_file",
                {"Path": repo_target},
                model_name="gemini-4-neon-medium",
                conversation_id="conv-hydrogen-parent",
            ),
            brain_root=tmp_path,
        )["decision"]
        == "deny"
    )


def test_unverified_agent_name_fails_closed_without_verified_non_neon_model(tmp_path: Path) -> None:
    repo_target = str(REPO_ROOT / "README.md")
    _write_transcript(
        tmp_path,
        "conv-neon-parent",
        [json.dumps({"type": "PLANNER_RESPONSE", "model": "gemini-4-neon-medium"})],
    )
    _write_transcript(
        tmp_path,
        "conv-hydrogen-coder",
        [json.dumps({"type": "PLANNER_RESPONSE", "model": "gemini-4-hydrogen-tiered-high"})],
    )

    # Unverified agentName="coder" MUST NOT bypass Neon guard when modelName is "auto"/missing
    # and the resolved transcript is Neon or missing (fail-closed True / deny).
    coder_neon_tx = _make_payload(
        "write_file",
        {"Path": repo_target},
        model_name="auto",
        conversation_id="conv-neon-parent",
        agent_name="coder",
    )
    assert neon_guard_hook.evaluate_payload(coder_neon_tx, brain_root=tmp_path)["decision"] == "deny"

    coder_missing_tx = _make_payload(
        "edit_file",
        {"Path": repo_target},
        model_name="auto",
        conversation_id="conv-missing",
        agent_name="coder",
    )
    assert neon_guard_hook.evaluate_payload(coder_missing_tx, brain_root=tmp_path)["decision"] == "deny"
    assert neon_guard_hook.detect_is_neon(None, None, tmp_path, agent_name="coder") is True
    assert neon_guard_hook.detect_is_neon("auto", "conv-missing", tmp_path, agent_name="coder") is True

    # Explicit verified non-Neon modelName (e.g. flash / Hydrogen) allows coder edits.
    for non_neon_model in ("flash", "gemini-4-hydrogen-tiered-high"):
        coder_verified_model = _make_payload(
            "edit_file",
            {"Path": repo_target},
            model_name=non_neon_model,
            conversation_id="conv-missing",
            agent_name="coder",
        )
        assert neon_guard_hook.evaluate_payload(coder_verified_model, brain_root=tmp_path) == ALLOW
        assert (
            neon_guard_hook.detect_is_neon(
                non_neon_model, "conv-missing", tmp_path, agent_name="coder"
            )
            is False
        )

    # Verified non-Neon transcript also allows coder edits when modelName is "auto".
    coder_hydrogen_tx = _make_payload(
        "edit_file",
        {"Path": repo_target},
        model_name="auto",
        conversation_id="conv-hydrogen-coder",
        agent_name="coder",
    )
    assert neon_guard_hook.evaluate_payload(coder_hydrogen_tx, brain_root=tmp_path) == ALLOW

    # Even for coder, an explicit Neon modelName stays blocked.
    coder_neon_model = _make_payload(
        "edit_file",
        {"Path": repo_target},
        model_name="gemini-4-neon-medium",
        conversation_id="conv-hydrogen-coder",
        agent_name="coder",
    )
    assert neon_guard_hook.evaluate_payload(coder_neon_model, brain_root=tmp_path)["decision"] == "deny"

    # Read-only / non-edit subagents and unknown agentNames also fail closed.
    for agent_name in ("explore", "cleaner", "lane-reader", "mystery-worker"):
        blocked_payload = _make_payload(
            "write_file",
            {"Path": repo_target},
            model_name="auto",
            conversation_id="conv-neon-parent",
            agent_name=agent_name,
        )
        assert neon_guard_hook.evaluate_payload(blocked_payload, brain_root=tmp_path)["decision"] == "deny"

    # agy-master is always blocked from repo edits even on Hydrogen.
    master_edit = _make_payload(
        "edit_file",
        {"Path": repo_target},
        model_name="gemini-4-hydrogen-high",
        agent_name="agy-master",
    )
    assert neon_guard_hook.evaluate_payload(master_edit, brain_root=tmp_path)["decision"] == "deny"


def test_missing_or_unrecognized_metadata_fails_closed(tmp_path: Path) -> None:
    repo_target = str(REPO_ROOT / "README.md")

    # Missing modelName + missing conversationId/transcript -> fail-closed True / deny.
    assert neon_guard_hook.detect_is_neon(None, None, tmp_path) is True
    assert neon_guard_hook.detect_is_neon("", "", tmp_path) is True
    assert neon_guard_hook.detect_is_neon("unrecognized-model", "conv-missing", tmp_path) is True

    minimal_edit = {
        "toolCall": {
            "id": "toolu_min",
            "name": "edit_file",
            "args": {"Path": repo_target},
        }
    }
    assert neon_guard_hook.evaluate_payload(minimal_edit, brain_root=tmp_path)["decision"] == "deny"

    # Missing metadata still enforces invoke_subagent Model check and allows brain-root writes.
    minimal_subagent = {
        "toolCall": {
            "id": "toolu_sub",
            "name": "invoke_subagent",
            "args": {},
        }
    }
    assert neon_guard_hook.evaluate_payload(minimal_subagent, brain_root=tmp_path)["decision"] == "deny"

    brain_write = {
        "conversationId": "conv-missing",
        "toolCall": {
            "id": "toolu_brain",
            "name": "write_file",
            "args": {"Path": str(tmp_path / "conv-missing" / "notes.md")},
        },
    }
    assert neon_guard_hook.evaluate_payload(brain_write, brain_root=tmp_path) == ALLOW

    # Empty transcript or transcript with unrecognized model fails closed.
    _write_transcript(tmp_path, "conv-empty", [])
    assert neon_guard_hook.detect_is_neon("auto", "conv-empty", tmp_path) is True

    _write_transcript(
        tmp_path,
        "conv-unknown",
        [json.dumps({"type": "PLANNER_RESPONSE", "model": "mystery-tier"})],
    )
    assert neon_guard_hook.detect_is_neon("auto", "conv-unknown", tmp_path) is True


def test_auto_model_falls_back_to_parent_conversation_transcript(tmp_path: Path) -> None:
    repo_target = str(REPO_ROOT / "README.md")
    _write_transcript(
        tmp_path,
        "conv-neon-parent",
        [json.dumps({"type": "PLANNER_RESPONSE", "model": "gemini-4-neon-medium"})],
    )
    payload = _make_payload(
        "edit_file",
        {"Path": repo_target},
        model_name="auto",
        conversation_id="conv-missing-child",
        parent_conversation_id="conv-neon-parent",
    )
    assert neon_guard_hook.evaluate_payload(payload, brain_root=tmp_path)["decision"] == "deny"


def test_hooks_config_routes_master_guard_tools(tmp_path: Path) -> None:
    hooks = json.loads((PLUGIN_DIR / "hooks.json").read_text(encoding="utf-8"))
    entry = hooks["agy-harness-neon-guard"]["PreToolUse"][0]
    matcher = entry["matcher"]
    for tool in ("invoke_subagent", "run_workflow", "edit_file", "write_to_file"):
        assert tool in matcher

    command = entry["hooks"][0]["command"]
    env = os.environ.copy()
    env["AGY_HARNESS_ROOT"] = str(REPO_ROOT)
    env["AGY_BRAIN_ROOT"] = str(tmp_path)
    # 1. Explicit AGY_HARNESS_ROOT resolves the hook from outside the repo.
    res = subprocess.run(
        command,
        shell=True,
        cwd=tmp_path,
        env=env,
        input=json.dumps(_make_payload("invoke_subagent", {"Model": "inherit"})),
        text=True,
        capture_output=True,
        check=False,
    )
    assert res.returncode == 0
    assert json.loads(res.stdout)["decision"] == "deny"

    # 2. Running from a repo subdirectory without env overrides walks cwd.parents.
    sub_env = os.environ.copy()
    sub_env.pop("AGY_HARNESS_ROOT", None)
    sub_env["AGENTS_HOME"] = str(tmp_path / "empty-agents")
    sub_env["HOME"] = str(tmp_path / "empty-home")
    sub_env["AGY_BRAIN_ROOT"] = str(tmp_path)
    res_sub = subprocess.run(
        command,
        shell=True,
        cwd=REPO_ROOT / "scripts" / "lane_runner",
        env=sub_env,
        input=json.dumps(_make_payload("invoke_subagent", {"Model": "flash"})),
        text=True,
        capture_output=True,
        check=False,
    )
    assert res_sub.returncode == 0
    assert json.loads(res_sub.stdout) == ALLOW

    # 3. Missing hook anywhere fails closed with deny.
    res_miss = subprocess.run(
        command,
        shell=True,
        cwd=tmp_path,
        env=sub_env,
        input=json.dumps(_make_payload("invoke_subagent", {"Model": "flash"})),
        text=True,
        capture_output=True,
        check=False,
    )
    assert res_miss.returncode == 0
    assert json.loads(res_miss.stdout)["decision"] == "deny"


def test_subprocess_e2e_agy_master_enforcement(tmp_path: Path) -> None:
    env = os.environ.copy()
    env["AGY_BRAIN_ROOT"] = str(tmp_path)

    def _run_hook(payload: dict[str, object]) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            ["python3", "scripts/neon_guard_hook.py"],
            cwd=PLUGIN_DIR,
            env=env,
            input=json.dumps(payload),
            text=True,
            capture_output=True,
            check=False,
        )

    explore_res = _run_hook(
        _make_payload(
            "invoke_subagent",
            {"TypeName": "explore", "Model": "flash"},
            agent_name="agy-master",
        )
    )
    assert explore_res.returncode == 0
    assert json.loads(explore_res.stdout)["decision"] == "deny"

    lane_reader_res = _run_hook(
        _make_payload(
            "invoke_subagent",
            {"TypeName": "lane-reader", "Model": "flash"},
            agent_name="agy-master",
        )
    )
    assert lane_reader_res.returncode == 0
    assert json.loads(lane_reader_res.stdout) == ALLOW

    run_workflow_res = _run_hook(
        _make_payload("run_workflow", {"workflow": "repo-audit"}, agent_name="agy-master")
    )
    assert run_workflow_res.returncode == 0
    assert json.loads(run_workflow_res.stdout)["decision"] == "deny"

