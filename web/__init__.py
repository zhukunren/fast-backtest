"""
Web dashboard subsystem for backtest visualization.

Usage:
    python -m web          # Start Flask server
    python web/server.py   # Same, direct script
"""

from core import _register_moved_modules


def _previous_names() -> dict[str, str]:
    from ._module_moves import MOVED_MODULES

    return MOVED_MODULES


_register_moved_modules(__path__, _previous_names)
