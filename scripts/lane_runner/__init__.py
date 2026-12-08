"""lane_runner package: the modular implementation behind ``scripts/lane-run.py``.

Every public (and test-observed private) symbol is re-exported here so the legacy shim can
keep the pre-split import contract: ``spec_from_file_location("lane_run", ...).exec_module``
exposes exactly the names callers already relied on.
"""

from __future__ import annotations

from . import cli, constants, errors, github, models, parsing, proc, render, runner
from .cli import *
from .constants import *
from .errors import *
from .github import *
from .models import *
from .parsing import *
from .proc import *
from .render import *
from .runner import *

# Private names that external callers / tests use directly. They are not exported by
# ``import *`` because of the leading underscore, so import them explicitly.
from .cli import (  # noqa: F401
    _ArgumentParser,
    _emit_compact_error,
    _handle_signal,
    _install_signal_handlers,
)
from .constants import _COMMENT_LINE_PREFIXES, _TYPECHANGE_STATUS  # noqa: F401
from .errors import _TerminationRequested  # noqa: F401
from .models import _atomic_write_json  # noqa: F401
from .parsing import (  # noqa: F401
    _cleanup_untracked_settlement_artifacts,
    _extract_brief_field,
    _extract_brief_section,
    _is_api_unavailable_404,
    _is_fresh,
    _is_settlement_artifact_path,
    _untracked_porcelain_path,
    _validate_issue_number,
)
from .runner import (  # noqa: F401
    _execute_chains,
    _exit_code,
    _synthetic_error_outcome,
)

__all__ = [name for name in list(globals()) if not name.startswith("__")]
