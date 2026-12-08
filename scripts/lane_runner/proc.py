"""Process, clock and git-lock primitives.

``CLOCK`` is the single time source for pane waits and stage timings; tests replace
it with a deterministic fake. Lock helpers never touch the network.
"""

from __future__ import annotations

import contextlib
import errno
import fcntl
import os
import pathlib
import subprocess
import time
from collections.abc import Callable, Iterator

from .constants import (
    DEFAULT_COMMAND_TIMEOUT,
    GIT_LOCK_FILENAME,
    GIT_LOCK_POLL_SECONDS,
    GIT_LOCK_TIMEOUT_DEFAULT,
    MERGE_LOCK_FILENAME,
)
from .errors import BlockedError, SafetyError
from .models import CommandResult, CommandRunner

# Single replaceable monotonic clock. Every wait/stall/timing computation reads it.
CLOCK = time.monotonic

def default_runner(
    cmd: list[str],
    *,
    cwd: str | pathlib.Path | None = None,
    input_text: str | None = None,
    timeout: int | None = None,
) -> CommandResult:
    proc = subprocess.run(
        cmd,
        cwd=str(cwd) if cwd else None,
        input=input_text,
        text=True,
        capture_output=True,
        timeout=timeout,
        check=False,
    )
    return CommandResult(proc.returncode, proc.stdout, proc.stderr)


def _resolve_git_common_dir(
    repo_path: str | pathlib.Path, *, runner: CommandRunner = default_runner
) -> pathlib.Path:
    res = runner(
        ["git", "-C", str(repo_path), "rev-parse", "--git-common-dir"],
        timeout=DEFAULT_COMMAND_TIMEOUT,
    )
    if res.returncode != 0:
        detail = (res.stderr or res.stdout or "").strip()[:200]
        raise SafetyError(f"Unable to resolve git common dir for {repo_path}: {detail}")
    raw = (res.stdout or "").strip()
    if not raw:
        raise SafetyError(f"Empty git common dir for {repo_path}")
    common = pathlib.Path(raw)
    if not common.is_absolute():
        common = (pathlib.Path(repo_path) / common).resolve()
    return common


def git_lock_path(
    repo_path: str | pathlib.Path,
    *,
    lock_name: str = GIT_LOCK_FILENAME,
    runner: CommandRunner = default_runner,
) -> pathlib.Path:
    """Resolve the shared lock path (independent of $TMPDIR) for a repo/worktree."""
    return _resolve_git_common_dir(repo_path, runner=runner) / lock_name


@contextlib.contextmanager
def _repo_flock(
    repo_path: str | pathlib.Path,
    *,
    lock_name: str,
    timeout: int,
    runner: CommandRunner,
) -> Iterator[None]:
    lock_path = git_lock_path(repo_path, lock_name=lock_name, runner=runner)
    try:
        lock_path.parent.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise SafetyError(f"Unable to create git lock directory {lock_path.parent}: {exc}") from exc
    try:
        fd = os.open(lock_path, os.O_CREAT | os.O_NOFOLLOW | os.O_RDWR, 0o600)
    except OSError as exc:
        if exc.errno in {errno.ELOOP, errno.EMLINK}:
            raise SafetyError(
                f"Refusing to use symlinked lock file (fail-closed): {lock_path}"
            ) from exc
        raise
    try:
        deadline = time.monotonic() + max(0, timeout)
        while True:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except OSError as exc:
                if exc.errno not in {errno.EWOULDBLOCK, errno.EAGAIN, errno.EACCES}:
                    raise
                if time.monotonic() >= deadline:
                    raise BlockedError(
                        "git_lock_timeout",
                        f"Timed out after {timeout}s acquiring {lock_name} at {lock_path}",
                    ) from exc
                time.sleep(GIT_LOCK_POLL_SECONDS)
        try:
            yield
        finally:
            fcntl.flock(fd, fcntl.LOCK_UN)
    finally:
        os.close(fd)


@contextlib.contextmanager
def repo_git_lock(
    repo_path: str | pathlib.Path,
    *,
    timeout: int | None = None,
    runner: CommandRunner = default_runner,
) -> Iterator[None]:
    """Per-repo local-.git flock stored at ``<git-common-dir>/lane-run.lock``.

    Narrowly-scoped network operations (``git fetch``, ``gh pr merge``,
    ``git push --delete``) must NOT run inside this critical section; use
    ``repo_merge_lock`` for remote ordering. ``lane-closeout.sh`` is invoked with
    ``--ff-sync`` only (its remote branch delete is performed separately, outside this
    lock), so the inner critical section covers local ``.git`` mutations (worktree
    removal, ``branch -D``, fast-forward merge) while the outer merge lock keeps remote
    ordering intact.
    """
    effective_timeout = GIT_LOCK_TIMEOUT_DEFAULT if timeout is None else timeout
    with _repo_flock(
        repo_path,
        lock_name=GIT_LOCK_FILENAME,
        timeout=effective_timeout,
        runner=runner,
    ):
        yield


@contextlib.contextmanager
def repo_merge_lock(
    repo_path: str | pathlib.Path,
    *,
    timeout: int | None = None,
    runner: CommandRunner = default_runner,
) -> Iterator[None]:
    """Separate cross-process lock for remote-mutating operations (merge/closeout)."""
    effective_timeout = GIT_LOCK_TIMEOUT_DEFAULT if timeout is None else timeout
    with _repo_flock(
        repo_path,
        lock_name=MERGE_LOCK_FILENAME,
        timeout=effective_timeout,
        runner=runner,
    ):
        yield


def worktree_add_command(
    repo_path: str | pathlib.Path,
    worktree: str | pathlib.Path,
    branch: str,
    base: str,
    *,
    branch_exists: bool,
) -> list[str]:
    """Build the ``git worktree add`` argv for attach-vs-create.

    Shared by the live runner and the ``--dry-run`` plan so the printed command can
    never diverge from what actually executes. ``branch_exists`` must come from
    ``git show-ref --verify refs/heads/<branch>``.
    """
    cmd = ["git", "-C", str(repo_path), "worktree", "add"]
    if branch_exists:
        cmd.extend([str(worktree), branch])
    else:
        cmd.extend(["-b", branch, str(worktree), f"origin/{base}"])
    return cmd

