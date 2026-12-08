#!/usr/bin/env python3
"""Compatibility shim for the modular :mod:`lane_runner` package.

The implementation lives in ``scripts/lane_runner/``. This file only puts ``scripts/`` on
``sys.path`` (once), re-exports every symbol the pre-split module exposed, and forwards
``main(argv)``. It deliberately contains no business logic.
"""

from __future__ import annotations

import pathlib
import sys

_SCRIPTS_DIR = str(pathlib.Path(__file__).resolve().parent)
if _SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, _SCRIPTS_DIR)

from lane_runner import *  # noqa: F401,F403,E402
from lane_runner import __all__ as _LANE_ALL  # noqa: F401,E402
from lane_runner import main as main  # noqa: F401,E402

if __name__ == "__main__":
    sys.exit(main())
