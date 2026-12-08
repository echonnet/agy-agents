"""Lane exception hierarchy (safety, fail-closed halt, signal unwind)."""

from __future__ import annotations

class SafetyError(RuntimeError):
    """Raised when a hard safety guard (hands-off glob, protected branch, etc.) trips."""


class BlockedError(RuntimeError):
    """Fail-closed lane halt that preserves the worktree for AGY/Owner inspection."""

    def __init__(self, code: str, detail: str) -> None:
        super().__init__(f"{code}: {detail}")
        self.code = code
        self.detail = detail


class _TerminationRequested(Exception):
    """Raised from the SIGTERM/SIGINT handler to unwind `finally` cleanup before exit."""

