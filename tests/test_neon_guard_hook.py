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

    # Missing transcript fails closed for repo edits when agentName is not a Hydrogen subagent,
    # while brain artifacts remain allowed.
    assert (
        neon_guard_hook.evaluate_payload(
            _make_payload("edit_file", {"Path": repo_target}, conversation_id="conv-missing"),
            brain_root=tmp_path,
        )["decision"]
        == "deny"
    )
    assert (
        neon_guard_hook.evaluate_payload(
            _make_payload(
                "write_file",
                {"Path": str(tmp_path / "conv-missing" / "scratch" / "plan.md")},
                conversation_id="conv-missing",
            ),
            brain_root=tmp_path,
        )
        == ALLOW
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

    # 1. Malformed JSON / empty stdin / missing toolCall -> fail-closed exit != 0 + deny + warning.
    malformed = _run_hook("{not valid json")
    assert malformed.returncode != 0
    malformed_json = json.loads(malformed.stdout)
    assert malformed_json["decision"] == "deny"
    assert "fail-closed" in malformed_json["reason"]
    assert "[neon-guard]" in malformed.stderr

    empty = _run_hook("   ")
    assert empty.returncode != 0
    assert json.loads(empty.stdout)["decision"] == "deny"
    assert "[neon-guard]" in empty.stderr

    missing_tool = _run_hook(json.dumps({"modelName": "auto"}))
    assert missing_tool.returncode != 0
    assert json.loads(missing_tool.stdout)["decision"] == "deny"
    assert "[neon-guard]" in missing_tool.stderr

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


def test_fail_closed_diagnostics_emit_neon_guard_warnings_to_stderr(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    repo_target = str(REPO_ROOT / "README.md")
    brain_target = str(tmp_path / "conv-nope" / "plan.md")

    # 1. Missing transcript fails closed for repo edits and allows brain artifacts.
    res_missing = neon_guard_hook.evaluate_payload(
        _make_payload("edit_file", {"Path": repo_target}, conversation_id="conv-nope"),
        brain_root=tmp_path,
    )
    assert res_missing["decision"] == "deny"
    err = capsys.readouterr().err
    assert "[neon-guard]" in err
    assert "transcript not resolved" in err
    assert "failing closed" in err
    assert (
        neon_guard_hook.evaluate_payload(
            _make_payload("write_file", {"Path": brain_target}, conversation_id="conv-nope"),
            brain_root=tmp_path,
        )
        == ALLOW
    )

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

    # 3b. Empty transcript or unrecognized transcript model fails closed (deny repo, allow brain).
    empty_transcript = tmp_path / "conv-empty" / ".system_generated" / "logs" / "transcript.jsonl"
    empty_transcript.parent.mkdir(parents=True, exist_ok=True)
    empty_transcript.write_text("", encoding="utf-8")
    assert neon_guard_hook.detect_is_neon("", "conv-empty", tmp_path) is True
    assert "failing closed" in capsys.readouterr().err
    assert (
        neon_guard_hook.evaluate_payload(
            _make_payload("edit_file", {"Path": repo_target}, model_name="", conversation_id="conv-empty"),
            brain_root=tmp_path,
        )["decision"]
        == "deny"
    )
    assert (
        neon_guard_hook.evaluate_payload(
            _make_payload(
                "write_file",
                {"Path": str(tmp_path / "conv-empty" / "notes.md")},
                model_name="",
                conversation_id="conv-empty",
            ),
            brain_root=tmp_path,
        )
        == ALLOW
    )

    _write_transcript(
        tmp_path,
        "conv-unrecognized",
        [json.dumps({"type": "PLANNER_RESPONSE", "model": "mystery-unknown-model"})],
    )
    assert neon_guard_hook.detect_is_neon("unknown-tier", "conv-unrecognized", tmp_path) is True
    err_unrecognized = capsys.readouterr().err
    assert "unrecognized transcript model" in err_unrecognized
    assert "failing closed" in err_unrecognized
    assert (
        neon_guard_hook.evaluate_payload(
            _make_payload(
                "edit_file",
                {"Path": repo_target},
                model_name="unknown-tier",
                conversation_id="conv-unrecognized",
                agent_name="mystery-worker",
            ),
            brain_root=tmp_path,
        )["decision"]
        == "deny"
    )
    assert (
        neon_guard_hook.evaluate_payload(
            _make_payload(
                "write_file",
                {"Path": str(tmp_path / "conv-unrecognized" / "notes.md")},
                model_name="unknown-tier",
                conversation_id="conv-unrecognized",
                agent_name="mystery-worker",
            ),
            brain_root=tmp_path,
        )
        == ALLOW
    )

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


def test_hydrogen_subagent_agent_name_preserves_step_one_edits(tmp_path: Path) -> None:
    repo_target = str(REPO_ROOT / "README.md")
    _write_transcript(
        tmp_path,
        "conv-neon-parent",
        [json.dumps({"type": "PLANNER_RESPONSE", "model": "gemini-4-neon-medium"})],
    )

    # Step-1 coder/explore/cleaner/lane-reader has no transcript yet but runs on Hydrogen;
    # structured agentName must prevent a false Neon block even when no transcript exists
    # or the parent transcript is Neon (as long as modelName does not contain "neon").
    for agent_name in ("coder", "explore", "cleaner", "lane-reader"):
        for model_name, conv_id in (("auto", "conv-neon-parent"), ("", "conv-no-transcript")):
            payload = _make_payload(
                "write_file",
                {"Path": repo_target},
                model_name=model_name,
                conversation_id=conv_id,
                agent_name=agent_name,
            )
            assert neon_guard_hook.evaluate_payload(payload, brain_root=tmp_path) == ALLOW

    # Explicit "neon" in modelName still denies repo edits even if agentName="coder".
    neon_coder_payload = _make_payload(
        "write_file",
        {"Path": repo_target},
        model_name="gemini-4-neon-medium",
        conversation_id="conv-no-transcript",
        agent_name="coder",
    )
    assert (
        neon_guard_hook.evaluate_payload(neon_coder_payload, brain_root=tmp_path)["decision"]
        == "deny"
    )
    assert neon_guard_hook.detect_is_neon("gemini-4-neon-medium", "conv-no-transcript", tmp_path, agent_name="coder") is True

    # Any unknown agentName still falls back to the Neon transcript.
    unknown_payload = _make_payload(
        "write_file",
        {"Path": repo_target},
        model_name="auto",
        conversation_id="conv-neon-parent",
        agent_name="mystery-worker",
    )
    assert (
        neon_guard_hook.evaluate_payload(unknown_payload, brain_root=tmp_path)["decision"] == "deny"
    )

    # agy-master is always blocked from repo edits even on Hydrogen.
    master_edit = _make_payload(
        "edit_file",
        {"Path": repo_target},
        model_name="gemini-4-hydrogen-high",
        agent_name="agy-master",
    )
    assert neon_guard_hook.evaluate_payload(master_edit, brain_root=tmp_path)["decision"] == "deny"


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

    # 2. Malformed stdin through portable hooks command still exits non-zero and denies.
    res_bad = subprocess.run(
        command,
        shell=True,
        cwd=tmp_path,
        env=env,
        input="{not-json",
        text=True,
        capture_output=True,
        check=False,
    )
    assert res_bad.returncode != 0
    assert json.loads(res_bad.stdout)["decision"] == "deny"

    # 3. Running from a repo subdirectory without env overrides walks cwd.parents.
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

    # 4. Missing hook anywhere fails closed with deny.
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


@pytest.mark.parametrize("bad_args", [None, "", "   ", "{bad-json", "[1, 2]", 123])
def test_malformed_tool_args_fail_closed_even_on_hydrogen(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], bad_args: object
) -> None:
    payload = _make_payload(
        "edit_file",
        bad_args,  # type: ignore[arg-type]
        model_name="gemini-4-hydrogen-tiered-high",
    )
    result = neon_guard_hook.evaluate_payload(payload, brain_root=tmp_path)
    assert result["decision"] == "deny"
    assert "fail-closed" in result["reason"]
    assert "[neon-guard]" in capsys.readouterr().err


@pytest.mark.parametrize("empty_args", [{}, "{}"])
def test_empty_dict_args_deny_guarded_tools_and_allow_zero_arg_tools(
    tmp_path: Path, empty_args: dict[str, object] | str
) -> None:
    # Guarded tools without required args fail closed.
    subagent_res = neon_guard_hook.evaluate_payload(
        _make_payload("invoke_subagent", empty_args, model_name="gemini-4-hydrogen-tiered-high"),
        brain_root=tmp_path,
    )
    assert subagent_res["decision"] == "deny"

    for edit_tool in ("edit_file", "write_file"):
        edit_res = neon_guard_hook.evaluate_payload(
            _make_payload(edit_tool, empty_args, model_name="gemini-4-neon-medium"),
            brain_root=tmp_path,
        )
        assert edit_res["decision"] == "deny"

    # Valid zero-argument non-guarded tools are allowed.
    non_guarded = neon_guard_hook.evaluate_payload(
        _make_payload("list_resources", empty_args, model_name="gemini-4-neon-medium"),
        brain_root=tmp_path,
    )
    assert non_guarded == ALLOW


@pytest.mark.parametrize("missing_args", [None, ""])
def test_zero_arg_non_guarded_tool_denies_none_or_empty_string_args(
    tmp_path: Path, missing_args: object
) -> None:
    res = neon_guard_hook.evaluate_payload(
        _make_payload(
            "list_resources",
            missing_args,  # type: ignore[arg-type]
            model_name="gemini-4-neon-medium",
        ),
        brain_root=tmp_path,
    )
    assert res["decision"] == "deny"
    assert "fail-closed" in res["reason"]


def test_main_fails_closed_nonzero_on_unexpected_exception(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    import io

    valid_stdin = json.dumps(_make_payload("invoke_subagent", {"Model": "flash"}))
    monkeypatch.setattr("sys.stdin", io.StringIO(valid_stdin))

    def _boom(_payload: object) -> dict[str, str]:
        raise RuntimeError("boom")

    monkeypatch.setattr(neon_guard_hook, "evaluate_payload", _boom)
    assert neon_guard_hook.main() == 1
    out = json.loads(capsys.readouterr().out)
    assert out["decision"] == "deny"
    assert "RuntimeError" in out["reason"]


def test_agy_harness_plugin_workflow_contract_clauses() -> None:
    plugin_meta = json.loads((PLUGIN_DIR / "plugin.json").read_text(encoding="utf-8"))
    assert plugin_meta["name"] == "agy-harness"

    required_clauses = {
        "agents/coder.md": ("codex exec -s read-only", "NotificationTimeoutSeconds", "</dev/null"),
        "agents/cleaner.md": (
            "codex exec -s read-only",
            "codex_review_status.py",
            "NotificationTimeoutSeconds",
            "</dev/null",
            "pending-deploy-verify",
            "ready-for-agent",
        ),
        "agents/explore.md": ("NotificationTimeoutSeconds", "</dev/null"),
        "rules/AGENTS.md": (
            "NotificationTimeoutSeconds",
            "</dev/null",
            "pending-deploy-verify",
            "ready-for-agent",
        ),
    }
    for rel_path, clauses in required_clauses.items():
        text = (PLUGIN_DIR / rel_path).read_text(encoding="utf-8")
        for clause in clauses:
            assert clause in text, f"{rel_path} missing {clause!r}"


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

