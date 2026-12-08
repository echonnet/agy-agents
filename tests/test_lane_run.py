"""Core state-machine contract tests for scripts/lane-run.py and scripts/lane_runner."""

from __future__ import annotations

import importlib.util
import json
import pathlib
import sys
import threading
from typing import Any

import pytest

SCRIPT_PATH = pathlib.Path(__file__).resolve().parents[1] / "scripts" / "lane-run.py"
SPEC = importlib.util.spec_from_file_location("lane_run", SCRIPT_PATH)
assert SPEC and SPEC.loader
lane_run = importlib.util.module_from_spec(SPEC)
sys.modules["lane_run"] = lane_run
SPEC.loader.exec_module(lane_run)

BASE_SHA = "1" * 40
R1_SHA = "a" * 40
R2_SHA = "b" * 40


def _make_issue_payload(
    number: int = 101,
    *,
    title: str = "Fix preflight check",
    labels: list[str] | None = None,
    tier: str | None = "auto",
    verify: str | None = "dev",
    chain: str = "preflight",
    include_brief: bool = True,
    state: str = "OPEN",
    test_seam: str | None = "pytest tests/test_preflight.py",
    body: str = "raw body",
    author_association: str = "OWNER",
    body_association: str | None = "OWNER",
) -> dict[str, Any]:
    lines = ["## Agent Brief", "", "**Priority:** P1", f"**Chain:** {chain} (Depends on: none)"]
    if test_seam is not None:
        lines.append(f"**Test Seam:** {test_seam}".rstrip())
    lines.append("**Skills:** implement, tdd, verification-workflow")
    if tier is not None:
        lines.append(f"**Tier:** {tier}")
    if verify is not None:
        lines.append(f"**Verify:** {verify}")
    lines.extend(["", "### Acceptance criteria", "- Preflight exits 0 cleanly."])
    comments = [{"body": "\n".join(lines), "authorAssociation": author_association}] if include_brief else []
    payload: dict[str, Any] = {
        "number": number,
        "title": title,
        "body": body,
        "labels": [{"name": lbl} for lbl in (labels or [])],
        "comments": comments,
        "state": state,
    }
    if body_association is not None:
        payload["authorAssociation"] = body_association
    return payload


class FakeClock:
    def __init__(self) -> None:
        self.value = 0.0

    def __call__(self) -> float:
        return self.value

    def advance(self, seconds: float) -> None:
        self.value += max(0.0, float(seconds))


class FakeEnv:
    """Minimal scriptable command runner for deterministic LaneRunner contract tests."""

    def __init__(self, tmp_path: pathlib.Path, *, issues: dict[int, dict[str, Any]], **opts: Any) -> None:
        self.tmp_path = tmp_path
        self.clock = opts.get("clock") or FakeClock()
        lane_run.proc.CLOCK = self.clock
        self.issues = issues
        self.changed_files: list[str] = opts.get("changed_files", ["src/preflight.py", "tests/test_preflight.py"])
        self.r1_verdict_text: str = opts.get(
            "r1_verdict_text",
            f"OK\nSTANDARDS_VERDICT: APPROVE\nSPEC_VERDICT: APPROVE\nUNRESOLVED_FINDINGS: 0\nREVIEWED_SHA: {R1_SHA}\n",
        )
        self.r1_fallback_verdict_text: str = opts.get("r1_fallback_verdict_text", "")
        self.tier3_verdict_text: str = opts.get("tier3_verdict_text", "")
        self.r2_verdict_text: str = opts.get(
            "r2_verdict_text",
            f"Fixed\nSTANDARDS_VERDICT: APPROVE\nSPEC_VERDICT: APPROVE\nUNRESOLVED_FINDINGS: 0\nREVIEWED_SHA: {R2_SHA}\n",
        )
        self.opts = opts
        self.calls: list[list[str]] = []
        self.pr_bodies: list[str] = []
        self.issue_comments: list[str] = []
        self.pane_counter = 0
        self.pane_roles: dict[str, str] = {}
        self.current_head: dict[str, str] = {}
        self._lock = threading.Lock()

    def __call__(
        self,
        cmd: list[str],
        *,
        cwd: str | pathlib.Path | None = None,  # noqa: ARG002
        input_text: str | None = None,
        timeout: int | None = None,  # noqa: ARG002
    ) -> Any:
        self.calls.append(cmd)
        if cmd[:3] == ["gh", "issue", "view"]:
            num = int(cmd[3])
            if num not in self.issues:
                return lane_run.CommandResult(1, "", f"issue #{num} not found")
            return lane_run.CommandResult(0, json.dumps(self.issues[num]), "")

        if cmd[:2] == ["gh", "api"]:
            if self.opts.get("blocked_by_rc", 0) != 0:
                return lane_run.CommandResult(
                    self.opts["blocked_by_rc"],
                    self.opts.get("blocked_by_stdout", ""),
                    self.opts.get("blocked_by_stderr", "HTTP 404: Not Found"),
                )
            path = next((tok for tok in cmd[2:] if "/" in tok), "")
            issue_num = int(path.rstrip("/").split("/")[-3])
            return lane_run.CommandResult(0, json.dumps(self.opts.get("blocked_by", {}).get(issue_num, [])), "")

        if cmd[:3] == ["gh", "pr", "list"]:
            return lane_run.CommandResult(0, json.dumps(self.opts.get("existing_prs", [])), "")

        if cmd[:3] == ["gh", "pr", "view"]:
            pr_view = self.opts.get("pr_view")
            if pr_view is None:
                return lane_run.CommandResult(1, "", "no pull requests found for branch")
            return lane_run.CommandResult(0, json.dumps(pr_view), "")

        if cmd[0] == "git":
            return self._handle_git(cmd)

        if cmd[0] == lane_run.HC_BIN or cmd[0] == self.opts.get("hc_bin_override"):
            return self._handle_hc(cmd)

        if cmd[:3] == ["gh", "pr", "create"]:
            if self.opts.get("pr_create_rc", 0) != 0:
                return lane_run.CommandResult(
                    self.opts["pr_create_rc"],
                    "",
                    self.opts.get("pr_create_stderr", "pull request create failed"),
                )
            self.pr_bodies.append(input_text or "")
            return lane_run.CommandResult(0, "https://github.com/org/demo/pull/42\n", "")

        if cmd[:3] == ["gh", "pr", "edit"]:
            self.pr_bodies.append(input_text or "")
            return lane_run.CommandResult(0, "", "")

        if cmd[:2] == ["python3", lane_run.CODEX_REVIEW_STATUS]:
            rc = self.opts.get("publish_rc", 0)
            return lane_run.CommandResult(rc, json.dumps({"published": rc == 0}), "" if rc == 0 else "publish failed")

        if cmd[:3] == ["gh", "pr", "merge"]:
            return lane_run.CommandResult(0, "", "")

        if cmd[:3] == ["gh", "issue", "close"]:
            return lane_run.CommandResult(0, "", "")

        if cmd[:3] == ["gh", "issue", "comment"]:
            self.issue_comments.append(cmd[cmd.index("--body") + 1])
            return lane_run.CommandResult(0, "", "")

        if cmd[0] == lane_run.LANE_CLOSEOUT:
            return lane_run.CommandResult(0, "", self.opts.get("closeout_stderr", ""))

        raise AssertionError(f"Unexpected command: {cmd}")

    def _handle_git(self, cmd: list[str]) -> Any:
        if "--git-common-dir" in cmd:
            return lane_run.CommandResult(0, str(self.tmp_path / "gitcommon") + "\n", "")
        if "--show-toplevel" in cmd:
            if self.opts.get("scratch_ignore_rc") is None:
                return lane_run.CommandResult(1, "", "not a git repo")
            return lane_run.CommandResult(0, str(self.tmp_path) + "\n", "")
        if "check-ignore" in cmd:
            rc = self.opts.get("scratch_ignore_rc", 1)
            return lane_run.CommandResult(rc, "", "" if rc == 0 else "not ignored")
        if "show-ref" in cmd or "ls-remote" in cmd:
            return lane_run.CommandResult(1 if "show-ref" in cmd else 0, "", "")
        if "fetch" in cmd or "push" in cmd or ("worktree" in cmd and ("remove" in cmd or "prune" in cmd)):
            return lane_run.CommandResult(0, "", "")
        if "--abbrev-ref" in cmd:
            return lane_run.CommandResult(0, f"{self.opts.get('resume_branch', 'unknown')}\n", "")
        if "merge-base" in cmd:
            return lane_run.CommandResult(0, f"{BASE_SHA}\n", "")
        if "rev-parse" in cmd:
            target = cmd[-1]
            wt = cmd[2]
            sha = BASE_SHA if target.startswith("origin/") else self.current_head.get(wt, BASE_SHA)
            return lane_run.CommandResult(0, f"{sha}\n", "")
        if "worktree" in cmd and "add" in cmd:
            idx = cmd.index("add")
            wt = pathlib.Path(cmd[idx + 3] if "-b" in cmd else cmd[idx + 1])
            wt.mkdir(parents=True, exist_ok=True)
            self.current_head[str(wt)] = BASE_SHA
            return lane_run.CommandResult(0, "", "")
        if "status" in cmd:
            dirty = " M src/dirty.py\n" if self.opts.get("dirty_after_worker") else ""
            return lane_run.CommandResult(0, dirty, "")
        if "diff" in cmd and "--raw" in cmd:
            entries = [f":100644 100644 0000000 0000000 M\x00{p}\x00" for p in self.changed_files]
            return lane_run.CommandResult(0, "".join(entries), "")
        if "diff" in cmd:
            return lane_run.CommandResult(0, "\n".join(self.opts.get("diff_text_added", ["+ok = True"])) + "\n", "")
        raise AssertionError(f"Unexpected git command: {cmd}")

    def _handle_hc(self, cmd: list[str]) -> Any:
        sub = cmd[1]
        if sub == "run":
            with self._lock:
                self.pane_counter += 1
                pane_id = f"pane-{self.pane_counter}"
            name = cmd[cmd.index("--name") + 1]
            wt = cmd[cmd.index("--cwd") + 1]
            self.pane_roles[pane_id] = name
            if name.endswith("-triage") and not self.opts.get("triage_skip_draft"):
                marker = "write the draft Agent Brief to "
                draft = pathlib.Path(cmd[-1][cmd[-1].index(marker) + len(marker) :].rstrip("."))
                draft.write_text("## Agent Brief\n- **Priority:** P1\n- **Chain:** core (Depends on: none)\n- **Test Seam:** pytest\n- **Tier:** auto\n- **Verify:** dev\n- **Skills:** implement, tdd\n", encoding="utf-8")
            elif "-oc-r2" in name:
                self.current_head[wt] = R2_SHA
                self._write_settlement(cmd[-1], R2_SHA)
            elif "-oc" in name and "oc-rev" not in name and not self.opts.get("skip_settlement_write"):
                self.current_head[wt] = R1_SHA
                self._write_settlement(cmd[-1], R1_SHA)
            return lane_run.CommandResult(0, json.dumps({"address": pane_id, "state": "live"}), "")
        if sub == "wait":
            name = self.pane_roles.get(cmd[2], "")
            chunk = int(cmd[cmd.index("--timeout") + 1]) if "--timeout" in cmd else 1
            self.clock.advance(max(1, chunk))
            if "-oc" in name and "oc-rev" not in name and self.opts.get("worker_wait_json"):
                return lane_run.CommandResult(0, self.opts["worker_wait_json"], "")
            if "-codex" in name and not name.endswith("-fb") and self.opts.get("codex_wait_json"):
                return lane_run.CommandResult(0, self.opts["codex_wait_json"], "")
            return lane_run.CommandResult(0, json.dumps({"reason": "ended"}), "")
        if sub == "get":
            return lane_run.CommandResult(0, json.dumps({"state": "ended", "ended": True}), "")
        if sub == "read":
            name = self.pane_roles.get(cmd[2], "")
            if "oc-rev" in name:
                return lane_run.CommandResult(0, self.tier3_verdict_text, "")
            if name.endswith("-codex-r1-fb"):
                return lane_run.CommandResult(0, self.r1_fallback_verdict_text, "")
            if name.endswith("-codex-r1"):
                return lane_run.CommandResult(0, self.r1_verdict_text, "")
            if name.endswith("-codex-r2"):
                return lane_run.CommandResult(0, self.r2_verdict_text, "")
            return lane_run.CommandResult(0, self.opts.get("worker_pane_tail", "worker tail\n"), "")
        if sub == "ls":
            return lane_run.CommandResult(0, json.dumps({"terminals": self.opts.get("hc_terminals", [])}), "")
        if sub in {"kill", "rm", "label"}:
            return lane_run.CommandResult(0, "", "")
        raise AssertionError(f"Unexpected hc command: {cmd}")

    def _write_settlement(self, prompt: str, sha: str) -> None:
        marker = "write settlement to "
        path = pathlib.Path(prompt[prompt.index(marker) + len(marker) :].rstrip("."))
        path.parent.mkdir(parents=True, exist_ok=True)
        lines = [
            f"COMMIT_SHA: {sha}",
            "BRANCH: feat/test",
            "SKILLS_APPLIED: implement, tdd",
            "SEAMS_TESTED: pytest tests/test_preflight.py",
            "CHECKS: pytest exit=0",
            f"GAPS: {self.opts.get('settlement_gaps', 'none')}",
        ]
        if self.opts.get("settlement_hold_reason"):
            lines.append(f"HOLD_REASON: {self.opts['settlement_hold_reason']}")
        path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def _make_runner(
    tmp_path: pathlib.Path, env: FakeEnv, *, repo_name: str = "demo", **kwargs: Any
) -> lane_run.LaneRunner:
    repo = tmp_path / "repos" / repo_name
    repo.mkdir(parents=True, exist_ok=True)
    return lane_run.LaneRunner(
        repo_path=repo,
        gh_repo=f"org/{repo_name}",
        scratch_root=tmp_path / "scratch",
        worktrees_root=tmp_path / "worktrees",
        runner=env,
        merge_backoff=0.0,
        **kwargs,
    )


def test_safety_guards_and_parsing_contracts(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("AGY_HANDS_OFF_GLOBS", raising=False)
    lane_run.assert_not_hands_off("/tmp/normal-repo", "feat/issue-1")
    with pytest.raises(lane_run.SafetyError):
        lane_run.assert_not_hands_off("/workspace/vendor/legacy-core", globs="vendor/legacy-*,*.locked")
    with pytest.raises(lane_run.SafetyError):
        lane_run.assert_not_hands_off("org/app.locked", globs="vendor/legacy-*,*.locked")
    with pytest.raises(lane_run.SafetyError):
        lane_run.assert_not_protected_branch("dev")
    with pytest.raises(lane_run.SafetyError):
        lane_run.assert_not_protected_branch("main")
    assert lane_run.derive_gh_repo("git@github.com:org/demo.git") == "org/demo"
    assert lane_run.parse_issues_arg("101, #102, 101") == [101, 102]


def test_issue_spec_fail_closed_and_brief_authority() -> None:
    default_spec = lane_run.build_issue_spec(_make_issue_payload(101, tier=None, verify="dev"))
    assert default_spec.tier == "hold"
    assert default_spec.tier_reason == "default_fail_closed_hold"
    with pytest.raises(lane_run.BlockedError, match="missing_test_seam"):
        lane_run.build_issue_spec(_make_issue_payload(102, test_seam=None))
    with pytest.raises(lane_run.BlockedError, match="placeholder_test_seam"):
        lane_run.build_issue_spec(_make_issue_payload(103, test_seam="TBD"))
    with pytest.raises(lane_run.BlockedError, match="verify_mode_conflict"):
        lane_run.build_issue_spec(_make_issue_payload(104, verify="dev", labels=["runtime-verify"]))
    with pytest.raises(lane_run.BlockedError, match="issue_not_open"):
        lane_run.build_issue_spec(_make_issue_payload(105, state="CLOSED"))

    untrusted = _make_issue_payload(106, author_association="NONE", body_association="NONE")
    assert lane_run.extract_agent_brief_from_issue(untrusted) is None
    fenced = {
        "number": 107,
        "title": "Fenced",
        "body": "```markdown\n## Agent Brief\n**Tier:** auto\n```",
        "authorAssociation": "OWNER",
        "comments": [],
        "state": "OPEN",
    }
    assert lane_run.extract_agent_brief_from_issue(fenced) is None


def test_validate_brief_draft_and_review_verdict_parser() -> None:
    good = "## Agent Brief\n- **Priority:** P1\n- **Chain:** core\n- **Test Seam:** pytest tests/a.py\n- **Tier:** auto\n- **Verify:** dev\n- **Skills:** implement, tdd\n"
    assert lane_run.validate_brief_draft(good)["valid"] is True
    bad = "## Agent Brief\n- **Tier:** auto\n- Edit `CHANGELOG.md`\n"
    res = lane_run.validate_brief_draft(bad)
    assert res["valid"] is False
    assert "changelog_edit_requested" in res["issues_found"]

    sha64 = "c" * 64
    raw = f"\x1b[32mSTANDARDS_VERDICT: APPROVE\x1b[0m\nSPEC_VERDICT: APPROVE\nUNRESOLVED_FINDINGS: 0\nREVIEWED_SHA: {sha64}\n"
    verdict = lane_run.parse_review_verdict(raw, context="primary", reviewer_model="gpt-5")
    assert verdict is not None and verdict.reviewed_sha == sha64
    conflict = (
        f"STANDARDS_VERDICT: APPROVE\nSPEC_VERDICT: APPROVE\nUNRESOLVED_FINDINGS: 0\nREVIEWED_SHA: {R1_SHA}\n"
        f"STANDARDS_VERDICT: REJECT\nSPEC_VERDICT: APPROVE\nUNRESOLVED_FINDINGS: 1\nREVIEWED_SHA: {R1_SHA}\n"
    )
    assert lane_run.parse_review_verdict(conflict, context="primary", reviewer_model="gpt-5") is None

    assert lane_run.scan_live_activation_patch("+++ b/config.py\n+LIVE_MODE = true\n") == (
        "config.py",
        "+LIVE_MODE = true",
    )
    assert lane_run.scan_live_activation_patch("+++ b/config.py\n+# LIVE_MODE = true\n") is None


def test_admission_blocked_by_and_dry_run(tmp_path: pathlib.Path) -> None:
    env = FakeEnv(
        tmp_path,
        issues={101: _make_issue_payload(101), 102: _make_issue_payload(102)},
        blocked_by={102: [{"number": 99, "state": "OPEN"}]},
    )
    runner = _make_runner(tmp_path, env)
    blocked = runner.run_issue(102)
    assert blocked.status == "BLOCKED"
    assert "issue_blocked_by_open_dependency" in blocked.reason
    assert not any(c[:2] == [lane_run.HC_BIN, "run"] for c in env.calls)

    dry = _make_runner(tmp_path, env, dry_run=True).run_issue(101)
    assert dry.status == "DRY_RUN"
    assert dry.dry_run_steps

    env_unignored = FakeEnv(tmp_path, issues={101: _make_issue_payload(101)}, scratch_ignore_rc=1)
    unsafe = _make_runner(tmp_path, env_unignored).run_issue(101)
    assert unsafe.status == "BLOCKED"
    assert "scratch_not_ignored" in unsafe.reason


def test_chain_auto_merge_and_runtime_verify(tmp_path: pathlib.Path) -> None:
    env = FakeEnv(
        tmp_path,
        issues={
            101: _make_issue_payload(101, tier="auto", verify="dev"),
            102: _make_issue_payload(102, tier="auto", verify="runtime"),
        },
    )
    outcomes = _make_runner(tmp_path, env).run_chain([101, 102])
    assert [o.status for o in outcomes] == ["MERGED", "MERGED"]
    assert outcomes[0].issue_state == "closed"
    assert outcomes[1].issue_state == "open:runtime-verify"
    assert len(env.issue_comments) == 1
    assert lane_run._exit_code(outcomes) == lane_run.EXIT_OK


def test_high_risk_downgrade_stack_on_hold_and_changelog_block(tmp_path: pathlib.Path) -> None:
    env_risk = FakeEnv(
        tmp_path,
        issues={101: _make_issue_payload(101, tier="auto"), 102: _make_issue_payload(102, tier="auto")},
        changed_files=[".github/workflows/ci.yml"],
    )
    stacked = _make_runner(tmp_path, env_risk, stack_on_hold=True).run_chain([101, 102])
    assert [o.status for o in stacked] == ["MERGE_READY", "MERGE_READY"]
    assert "high_risk_path" in stacked[0].reason
    assert lane_run._exit_code(stacked) == lane_run.EXIT_MERGE_READY

    env_cl = FakeEnv(tmp_path, issues={103: _make_issue_payload(103)}, changed_files=["CHANGELOG.md"])
    cl_out = _make_runner(tmp_path, env_cl).run_issue(103)
    assert cl_out.status == "BLOCKED"
    assert "changelog_modified_on_dev" in cl_out.reason
    assert cl_out.worktree_state.startswith("preserved:")


def test_r2_fix_and_r2_hard_cap_and_codex_fallback_chain(tmp_path: pathlib.Path) -> None:
    r1_reject = f"Bug\nSTANDARDS_VERDICT: REJECT\nSPEC_VERDICT: APPROVE\nUNRESOLVED_FINDINGS: 1\nREVIEWED_SHA: {R1_SHA}\n"
    env_r2 = FakeEnv(tmp_path, issues={101: _make_issue_payload(101)}, r1_verdict_text=r1_reject)
    ok = _make_runner(tmp_path, env_r2).run_issue(101)
    assert ok.status == "MERGED"
    assert ok.review_rounds == 2

    r2_reject = f"Still broken\nSTANDARDS_VERDICT: REJECT\nSPEC_VERDICT: APPROVE\nUNRESOLVED_FINDINGS: 1\nREVIEWED_SHA: {R2_SHA}\n"
    env_cap = FakeEnv(
        tmp_path,
        issues={101: _make_issue_payload(101)},
        r1_verdict_text=r1_reject,
        r2_verdict_text=r2_reject,
    )
    cap = _make_runner(tmp_path, env_cap).run_issue(101)
    assert cap.status == "BLOCKED"
    assert "r2_hard_cap_unresolved" in cap.reason

    env_fb = FakeEnv(
        tmp_path,
        issues={101: _make_issue_payload(101)},
        r1_verdict_text="You hit your usage limit for gpt-5.",
        r1_fallback_verdict_text="Fallback reviewer output truncated without verdict",
        tier3_verdict_text=f"STANDARDS_VERDICT: APPROVE\nSPEC_VERDICT: APPROVE\nUNRESOLVED_FINDINGS: 0\nREVIEWED_SHA: {R1_SHA}\n",
    )
    fb = _make_runner(tmp_path, env_fb).run_issue(101)
    assert fb.status == "MERGED"
    assert fb.review_context == "fallback"
    assert fb.reviewer_model == "opencode/reviewer"


def test_stall_watchdog_missing_settlement_and_resume(tmp_path: pathlib.Path) -> None:
    env_stall = FakeEnv(
        tmp_path,
        issues={101: _make_issue_payload(101)},
        worker_wait_json=json.dumps({"reason": "timeout"}),
        worker_pane_tail="static output\n",
    )
    stalled = _make_runner(tmp_path, env_stall, stall_timeout=5, wait_chunk=3).run_issue(101)
    assert stalled.status == "BLOCKED"
    assert "opencode_r1_stalled" in stalled.reason
    assert (tmp_path / "scratch" / "demo-101" / "opencode_r1_tail.txt").exists()

    # Resume reuses clean committed worktree without launching writer again.
    wt = tmp_path / "worktrees" / "demo-101-fix-preflight-check"
    wt.mkdir(parents=True, exist_ok=True)
    scratch = tmp_path / "scratch" / "demo-101"
    scratch.mkdir(parents=True, exist_ok=True)
    (scratch / "WRITER_SETTLEMENT.md").write_text(f"COMMIT_SHA: {R1_SHA}\nCHECKS: pytest exit=0\n", encoding="utf-8")
    env_resume = FakeEnv(
        tmp_path,
        issues={101: _make_issue_payload(101)},
        resume_branch="fix/issue-101-fix-preflight-check",
    )
    env_resume.current_head[str(wt)] = R1_SHA
    resumed = _make_runner(tmp_path, env_resume, resume=True).run_issue(101)
    assert resumed.status == "MERGED"
    assert not any("-oc" in c and "-rev" not in c for c in env_resume.calls)

    # Branch mismatch on resume fails closed.
    env_mismatch = FakeEnv(
        tmp_path,
        issues={101: _make_issue_payload(101)},
        resume_branch="feat/wrong-branch",
    )
    wt.mkdir(parents=True, exist_ok=True)
    mismatch = _make_runner(tmp_path, env_mismatch, resume=True).run_issue(101)
    assert mismatch.status == "BLOCKED"
    assert "resume_branch_mismatch" in mismatch.reason


def test_triage_batch_status_digest_and_cli(tmp_path: pathlib.Path, capsys: pytest.CaptureFixture[str]) -> None:
    env = FakeEnv(tmp_path, issues={10: _make_issue_payload(10, include_brief=False)})
    runner = _make_runner(tmp_path, env)
    triage = runner.run_triage([10])
    assert triage[0]["status"] == "DRAFTED"
    assert triage[0]["valid"] is True

    # _execute_chains serializes same-repo chains and runs distinct repos.
    out_batch = lane_run._execute_chains(
        lambda name: _make_runner(tmp_path, env, repo_name=name or "demo"),
        [("repo-a", [10]), ("repo-b", [10])],
    )
    assert len(out_batch) == 2

    # status_digest reads outcome.json written by runner.
    runner._persist_outcome(
        lane_run.LaneOutcome(issue=10, repo_name="demo", chain="c", status="MERGED", tier="auto", verify_mode="dev")
    )
    digest = runner.status_digest()
    assert digest and digest[0]["issue"] == 10

    # Protected base refusal in CLI.
    repo = tmp_path / "repos" / "demo"
    assert lane_run.main(["--repo-path", str(repo), "--status", "--base", "main"]) == lane_run.EXIT_USAGE
    assert "refusing protected base" in capsys.readouterr().err


def test_idempotent_pr_attach_and_no_force_push(tmp_path: pathlib.Path) -> None:
    # 1. Existing OPEN PR targeting same base is attached via gh pr edit (no gh pr create).
    env_open = FakeEnv(
        tmp_path,
        issues={101: _make_issue_payload(101)},
        pr_view={"number": 77, "url": "https://github.com/org/demo/pull/77", "state": "OPEN", "baseRefName": "dev"},
    )
    out = _make_runner(tmp_path, env_open).run_issue(101)
    assert out.status == "MERGED"
    assert out.pr_number == 77
    assert any(c[:3] == ["gh", "pr", "edit"] for c in env_open.calls)
    assert not any(c[:3] == ["gh", "pr", "create"] for c in env_open.calls)
    push_cmds = [c for c in env_open.calls if c[0] == "git" and "push" in c and "--delete" not in c]
    assert push_cmds and not any(flag in push_cmds[0] for flag in ("--force", "-f", "--force-with-lease"))

    # 2. Race where gh pr create returns "already exists" falls back to gh pr list --base dev + gh pr edit.
    env_race = FakeEnv(
        tmp_path,
        issues={102: _make_issue_payload(102)},
        pr_create_rc=1,
        pr_create_stderr="a pull request for branch fix/issue-102 into branch dev already exists",
        existing_prs=[{"number": 88, "url": "https://github.com/org/demo/pull/88"}],
    )
    out_race = _make_runner(tmp_path, env_race).run_issue(102)
    assert out_race.status == "MERGED"
    assert out_race.pr_number == 88
    assert any(c[:3] == ["gh", "pr", "list"] and "--base" in c for c in env_race.calls)
    assert any(c[:3] == ["gh", "pr", "edit"] and "88" in c for c in env_race.calls)


def test_environment_preflight_tmpdir_and_precommit(
    tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    env = FakeEnv(tmp_path, issues={101: _make_issue_payload(101)})

    # 1. Unwritable tempdir fails closed at admission before any worktree/hc run.
    bad_tmp = tmp_path / "readonly-tmp"
    bad_tmp.mkdir()
    bad_tmp.chmod(0o555)
    monkeypatch.setattr(lane_run.runner.tempfile, "gettempdir", lambda: str(bad_tmp))
    try:
        out_tmp = _make_runner(tmp_path, env).run_issue(101)
    finally:
        bad_tmp.chmod(0o755)
    assert out_tmp.status == "BLOCKED"
    assert "preflight_tmpdir_unwritable" in out_tmp.reason
    assert not any(c[:2] == [lane_run.HC_BIN, "run"] for c in env.calls)

    # 2. .pre-commit-config.yaml without pre-commit on PATH or .venv/bin fails closed.
    monkeypatch.undo()
    repo = tmp_path / "repos" / "pc-demo"
    repo.mkdir(parents=True, exist_ok=True)
    (repo / ".pre-commit-config.yaml").write_text("repos: []\n", encoding="utf-8")
    monkeypatch.setattr(lane_run.runner.shutil, "which", lambda name: None if name == "pre-commit" else "/usr/bin/" + name)
    out_pc = _make_runner(tmp_path, env, repo_name="pc-demo").run_issue(101)
    assert out_pc.status == "BLOCKED"
    assert "preflight_precommit_missing" in out_pc.reason

    # 3. Executable .venv/bin/pre-commit satisfies preflight.
    venv_pc = repo / ".venv" / "bin" / "pre-commit"
    venv_pc.parent.mkdir(parents=True, exist_ok=True)
    venv_pc.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    venv_pc.chmod(0o755)
    assert _make_runner(tmp_path, env, repo_name="pc-demo").run_issue(101).status == "MERGED"


def test_finalize_merged_auto_gc_finished_panes_portable_hc(
    tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    portable_hc = "/portable/bin/hc"
    monkeypatch.delenv("HC_BIN", raising=False)
    monkeypatch.setattr(lane_run.runner.shutil, "which", lambda name: portable_hc if name == "hc" else None)
    terminals = [
        {"address": "t-done-1", "state": "finished", "labels": {"repo": "demo", "issue": "101"}},
        {"address": "t-live-2", "state": "live", "labels": {"repo": "demo", "issue": "101"}},
        {"address": "t-other-3", "state": "finished", "labels": {"repo": "demo", "issue": "999"}},
        {"address": "--all", "state": "finished", "labels": {"repo": "demo", "issue": "101"}},
    ]
    env = FakeEnv(
        tmp_path,
        issues={101: _make_issue_payload(101)},
        hc_terminals=terminals,
        hc_bin_override=portable_hc,
    )
    out = _make_runner(tmp_path, env).run_issue(101)
    assert out.status == "MERGED"
    assert [portable_hc, "ls", "--all", "--json", "--label", "repo=demo", "--label", "issue=101"] in env.calls
    assert [portable_hc, "rm", "t-done-1"] in env.calls
    assert not any(c[:2] == [portable_hc, "rm"] and c[2] in {"t-live-2", "t-other-3", "--all"} for c in env.calls)
