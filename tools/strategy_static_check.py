"""Compatibility CLI for the strategy static-analysis library."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from strategies import static_check as _implementation

build_arg_parser = _implementation.build_arg_parser
check_strategy_files = _implementation.check_strategy_files
check_strategy_source = _implementation.check_strategy_source
main = _implementation.main

__all__ = [
    "build_arg_parser",
    "check_strategy_files",
    "check_strategy_source",
    "main",
]


def __getattr__(name: str):
    """Keep private helper access working during the compatibility window."""
    return getattr(_implementation, name)


if __name__ == "__main__":
    raise SystemExit(main())
