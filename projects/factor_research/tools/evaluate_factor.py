"""Compatibility wrapper for the factor-domain evaluation CLI.

Prefer:
    python -m projects.factor_research.factorlab.tools.evaluate_factor projects.factor_research.factors.builtin.price_volume_trend
"""
from __future__ import annotations

import argparse
import importlib
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def _load_impl():
    return importlib.import_module("projects.factor_research.factorlab.tools.evaluate_factor")


def _load_factor_eval_deps():
    return _load_impl()._load_factor_eval_deps()


def _parse_horizons(raw: str) -> tuple[int, ...]:
    return _load_impl()._parse_horizons(raw)


def main() -> int:
    impl = _load_impl()
    if globals().get("_load_factor_eval_deps") is not _load_factor_eval_deps:
        impl._load_factor_eval_deps = globals()["_load_factor_eval_deps"]
    impl.argparse = argparse
    return int(impl.main())


if __name__ == "__main__":
    raise SystemExit(main())
