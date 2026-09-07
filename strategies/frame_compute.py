"""Run one complete-panel formula and project its derived arrays.

The public strategy contract is array-native.  These adapters keep formula-heavy
strategies readable while ensuring a formula is invoked exactly once for the
sealed panel.  Time-series formulas must enforce their own ``stock_code``
boundaries with grouped operations.
"""
from __future__ import annotations

from collections.abc import Callable, Iterable, Iterator, Mapping
from contextlib import contextmanager
from threading import Lock

import numpy as np
import pandas as pd

from core.panel_contracts import FeatureBatch, SignalBatch
from core.panel_native import PanelView
from core.constants import (
    COL_STOCK_CODE,
    COL_TRADE_DATE,
    DIRECTION_BUY,
    DIRECTION_SELL,
    SIGNAL_COL_BUY_RAW,
    SIGNAL_COL_DIRECTION,
    SIGNAL_COL_SELL_RAW,
    SIGNAL_COLS_ALL,
)
from core.exceptions import StrategyError
from core.invariants import PANEL_SORTED_ATTR
from strategies.signals import coerce_signal_bool_array


FrameBuilder = Callable[[pd.DataFrame], object]
_BUILDER_COW_LOCK = Lock()
_BUILDER_COW_USERS = 0
_BUILDER_COW_ORIGINAL: object = None


@contextmanager
def _isolated_builder_frame(source: pd.DataFrame) -> Iterator[pd.DataFrame]:
    """Yield an isolated formula input without eagerly copying all blocks.

    Panel columns can contain millions of rows.  A deep copy before every
    formula invocation can briefly require another full-size consolidated
    block, which is both slow and likely to exhaust memory.  Pandas' copy-on-
    write mode gives the builder the same isolation contract while copying
    only columns that it actually mutates.
    """
    global _BUILDER_COW_USERS, _BUILDER_COW_ORIGINAL
    # Pandas options are process-global. Overlapping builders must restore
    # the original setting only after the last reader has finished.
    enabled = True
    with _BUILDER_COW_LOCK:
        if _BUILDER_COW_USERS == 0:
            try:
                _BUILDER_COW_ORIGINAL = pd.get_option("mode.copy_on_write")
            except (KeyError, ValueError):
                enabled = False
            else:
                pd.set_option("mode.copy_on_write", True)
        if enabled:
            _BUILDER_COW_USERS += 1
    try:
        yield source.copy(deep=not enabled)
    finally:
        if enabled:
            with _BUILDER_COW_LOCK:
                _BUILDER_COW_USERS -= 1
                if _BUILDER_COW_USERS == 0:
                    pd.set_option("mode.copy_on_write", _BUILDER_COW_ORIGINAL)


def frame_from_view(
    panel: PanelView,
    *,
    columns: Iterable[str] | None = None,
) -> pd.DataFrame:
    names = tuple(columns) if columns is not None else panel.column_names
    missing = sorted(set(names) - set(panel.column_names), key=str.casefold)
    if missing:
        raise StrategyError(f"strategy frame input is missing columns: {missing}")
    frame = pd.DataFrame(
        {name: panel.column(name) for name in names},
        copy=False,
    )
    # PricePanel is sealed in canonical stock/date order.  Preserve that
    # fact for formula helpers so they do not repeat a full-panel sort (which
    # can allocate hundreds of MiB for multi-million-row backtests).
    frame.attrs[PANEL_SORTED_ATTR] = True
    return frame


def _framework_output_columns(meta: Mapping[str, object]) -> frozenset[str]:
    output: set[str] = set(SIGNAL_COLS_ALL)
    for raw in meta.get("market_rank_specs", ()) or ():
        getter = raw.get if isinstance(raw, Mapping) else lambda name, default=None: getattr(raw, name, default)
        output.update(
            str(getter(name, "") or "").strip()
            for name in ("rank_col", "pct_col", "count_col")
        )
    for raw in meta.get("market_aggregate_specs", ()) or ():
        getter = raw.get if isinstance(raw, Mapping) else lambda name, default=None: getattr(raw, name, default)
        output.add(str(getter("output_col", "") or "").strip())
    for raw in meta.get("cross_section_transform_specs", ()) or ():
        getter = raw.get if isinstance(raw, Mapping) else lambda name, default=None: getattr(raw, name, default)
        output.add(str(getter("output_col", "") or "").strip())
    return frozenset(name for name in output if name)


def _with_default_index(frame: pd.DataFrame) -> pd.DataFrame:
    """Normalize an output index without copying all data blocks."""
    index = frame.index
    if (
        isinstance(index, pd.RangeIndex)
        and index.start == 0
        and index.step == 1
        and index.stop == len(frame)
    ):
        return frame
    # A shallow frame plus index replacement preserves positional semantics
    # while avoiding the eager block consolidation performed by reset_index.
    out = frame.copy(deep=False)
    out.index = pd.RangeIndex(len(out))
    return out


def _validate_result_alignment(
    source: pd.DataFrame,
    result: object,
    *,
    stage: str,
) -> pd.DataFrame:
    if not isinstance(result, pd.DataFrame):
        raise StrategyError(f"{stage} formula must return pandas.DataFrame")
    if len(result) != len(source):
        raise StrategyError(
            f"{stage} formula must preserve row count ({len(source)} vs {len(result)})"
        )
    normalized = _with_default_index(result)
    source = _with_default_index(source)
    missing_keys = sorted(
        {COL_TRADE_DATE, COL_STOCK_CODE} - set(normalized.columns),
        key=str.casefold,
    )
    if missing_keys:
        raise StrategyError(f"{stage} formula removed panel keys: {missing_keys}")
    shared_columns = sorted(
        set(source.columns).intersection(normalized.columns),
        key=str.casefold,
    )
    for name in shared_columns:
        if not source[name].equals(normalized[name]):
            ownership = "panel key" if name in {COL_TRADE_DATE, COL_STOCK_CODE} else "input"
            raise StrategyError(f"{stage} formula changed {ownership} column {name!r}")
    return normalized


def _feature_columns(
    source: pd.DataFrame,
    result: pd.DataFrame,
    *,
    forbidden: frozenset[str],
) -> dict[str, np.ndarray]:
    source_arrays = [source[name].to_numpy(copy=False) for name in source.columns]
    extracted: dict[str, np.ndarray] = {}
    for name in result.columns:
        if name in source.columns or name in forbidden:
            continue
        values = result[name].to_numpy(copy=False)
        # A formula may expose an alias (for example ``out["b"] = out["a"]``)
        # or return an input column under a new name.  Detach only those
        # aliases; ordinary independent columns stay zero-copy.
        shared = any(np.shares_memory(values, base) for base in source_arrays)
        if not shared:
            shared = any(np.shares_memory(values, prior) for prior in extracted.values())
        if shared:
            values = np.array(values, copy=True)
        extracted[str(name)] = values
    return extracted


def _signal_result(
    source: pd.DataFrame,
    built: object,
) -> tuple[pd.DataFrame, object | None, object | None]:
    if isinstance(built, tuple) and len(built) == 3:
        buy_raw, sell_raw, result = built
        return (
            _validate_result_alignment(source, result, stage="compute_signals"),
            buy_raw,
            sell_raw,
        )
    return (
        _validate_result_alignment(source, built, stage="compute_signals"),
        None,
        None,
    )


def _coerce_raw_signals(
    result: pd.DataFrame,
    buy_raw: object | None,
    sell_raw: object | None,
) -> tuple[np.ndarray, np.ndarray]:
    if buy_raw is not None or sell_raw is not None:
        if buy_raw is None or sell_raw is None:
            raise StrategyError(
                "compute_signals formula must return both buy and sell conditions"
            )
        return (
            coerce_signal_bool_array(
                buy_raw,
                column_name=SIGNAL_COL_BUY_RAW,
                expected_index=result.index,
                error_cls=StrategyError,
            ),
            coerce_signal_bool_array(
                sell_raw,
                column_name=SIGNAL_COL_SELL_RAW,
                expected_index=result.index,
                error_cls=StrategyError,
            ),
        )
    if SIGNAL_COL_BUY_RAW in result.columns and SIGNAL_COL_SELL_RAW in result.columns:
        return (
            coerce_signal_bool_array(
                result[SIGNAL_COL_BUY_RAW],
                column_name=SIGNAL_COL_BUY_RAW,
                expected_index=result.index,
                error_cls=StrategyError,
            ),
            coerce_signal_bool_array(
                result[SIGNAL_COL_SELL_RAW],
                column_name=SIGNAL_COL_SELL_RAW,
                expected_index=result.index,
                error_cls=StrategyError,
            ),
        )
    if SIGNAL_COL_DIRECTION in result.columns:
        directions = result[SIGNAL_COL_DIRECTION].astype(str).str.strip().str.casefold()
        return (
            directions.eq(DIRECTION_BUY).to_numpy(dtype=bool, copy=False),
            directions.eq(DIRECTION_SELL).to_numpy(dtype=bool, copy=False),
        )
    raise StrategyError(
        "compute_signals formula must return raw conditions or produce "
        "buy_signal_raw and sell_signal_raw"
    )


def compute_feature_batch(
    panel: PanelView,
    builder: FrameBuilder,
    *,
    strategy_meta: Mapping[str, object],
    input_columns: Iterable[str] | None = None,
) -> FeatureBatch:
    """Build aligned feature columns from one complete panel invocation."""
    source = frame_from_view(panel, columns=input_columns)
    with _isolated_builder_frame(source) as isolated:
        built = builder(isolated)
    result = _validate_result_alignment(source, built, stage="compute_features")
    return FeatureBatch(
        columns=_feature_columns(
            source,
            result,
            forbidden=_framework_output_columns(strategy_meta),
        )
    )


def compute_signal_batch(
    panel: PanelView,
    builder: FrameBuilder,
    *,
    input_columns: Iterable[str] | None = None,
) -> SignalBatch:
    """Build aligned signal arrays from one complete panel invocation."""
    source = frame_from_view(panel, columns=input_columns)
    with _isolated_builder_frame(source) as isolated:
        built = builder(isolated)
    result, buy_source, sell_source = _signal_result(source, built)
    buy_raw, sell_raw = _coerce_raw_signals(result, buy_source, sell_source)
    # Signal masks are small relative to the panel and must never retain a
    # view into a panel/base column after the builder context has exited.
    buy_raw = np.array(buy_raw, dtype=bool, copy=True)
    sell_raw = np.array(sell_raw, dtype=bool, copy=True)
    columns = {
        str(name): values
        for name, values in _feature_columns(
            source,
            result,
            forbidden=frozenset(SIGNAL_COLS_ALL),
        ).items()
    }
    return SignalBatch(
        buy_raw=buy_raw,
        sell_raw=sell_raw,
        columns=columns,
    )


__all__ = [
    "compute_feature_batch",
    "compute_signal_batch",
    "frame_from_view",
]
