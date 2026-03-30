from __future__ import annotations

from functools import lru_cache
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
from types import ModuleType

import pandas as pd


@lru_cache(maxsize=1)
def _load_common_impl() -> ModuleType:
    # Load strategies/catalog/builtin/common.py directly to avoid importing
    # strategies.catalog.builtin.__init__, which has eager strategy imports.
    module_path = Path(__file__).resolve().parents[1] / "catalog" / "builtin" / "common.py"
    spec = spec_from_file_location("strategies._builtin_common_impl", module_path)
    if spec is None or spec.loader is None:
        raise ImportError(f"Cannot load builtin common module: {module_path}")
    module = module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def preprocess_ohlcv(df: pd.DataFrame) -> pd.DataFrame:
    return _load_common_impl().preprocess_ohlcv(df)


def finalize_signals(
    df: pd.DataFrame,
    buy_cond: pd.Series,
    sell_cond: pd.Series,
) -> pd.DataFrame:
    return _load_common_impl().finalize_signals(df, buy_cond, sell_cond)


__all__ = ["preprocess_ohlcv", "finalize_signals"]
