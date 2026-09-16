"""Prefix-causality evidence for factor feature plans."""
from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

import numpy as np
import pandas as pd

from quant_runtime.row_space import RowSpace
from quant_runtime.stores import BaseColumnStore, BaseRef, FeatureRef, FeatureStore


def _row_keys(row_space: RowSpace) -> tuple[tuple[str, str], ...]:
    return tuple(
        (
            row_space.stock_codes[int(asset_id)],
            row_space.trade_dates[int(date_id)],
        )
        for asset_id, date_id in zip(
            row_space.asset_id_by_row,
            row_space.date_id_by_row,
            strict=True,
        )
    )


def _prefix_date_ids(date_count: int, *, max_checks: int) -> tuple[int, ...]:
    if date_count < 2:
        return ()
    count = min(max(1, int(max_checks)), date_count - 1)
    return tuple(
        sorted(
            {
                int(value)
                for value in np.linspace(0, date_count - 2, num=count, dtype=np.int64)
            }
        )
    )


def _normalized_frame(frame: pd.DataFrame) -> pd.DataFrame:
    if not isinstance(frame, pd.DataFrame):
        raise TypeError("prefix causality requires a DataFrame")
    if not {"stock_code", "trade_date"}.issubset(frame.columns):
        raise ValueError("prefix causality frame requires stock_code and trade_date")
    normalized = frame.copy()
    normalized["stock_code"] = normalized["stock_code"].astype(str).str.strip().str.upper()
    normalized["trade_date"] = pd.to_datetime(normalized["trade_date"], errors="raise").dt.normalize()
    return normalized.sort_values(["stock_code", "trade_date"], kind="mergesort").reset_index(drop=True)


def _prefix_row_space(
    frame: pd.DataFrame,
    *,
    source_row_space: RowSpace,
    source_rows_by_key: Mapping[tuple[str, str], int],
    calendar_dates: pd.DatetimeIndex,
) -> RowSpace:
    keys = tuple(
        (str(code), pd.Timestamp(date).strftime("%Y-%m-%d"))
        for code, date in zip(frame["stock_code"], frame["trade_date"], strict=True)
    )
    source_rows = np.asarray([source_rows_by_key[key] for key in keys], dtype=np.int64)
    masks = {
        name: values[source_rows]
        for name, values in source_row_space.availability_masks.items()
    }
    eligibility = (
        None
        if source_row_space.eligibility_mask is None
        else source_row_space.eligibility_mask[source_rows]
    )
    return RowSpace.from_frame(
        frame,
        trading_dates=calendar_dates,
        universe_mask=source_row_space.universe_mask[source_rows],
        availability_masks=masks,
        eligibility_mask=eligibility,
    )


def _prefix_base_store(
    frame: pd.DataFrame,
    *,
    row_space: RowSpace,
    base_refs: Sequence[BaseRef],
) -> BaseColumnStore:
    frame_keys = tuple(
        (str(code), pd.Timestamp(date).strftime("%Y-%m-%d"))
        for code, date in zip(frame["stock_code"], frame["trade_date"], strict=True)
    )
    if len(set(frame_keys)) != len(frame_keys):
        raise ValueError("prefix causality frame contains duplicate stock/date keys")
    base = BaseColumnStore(row_space)
    target_keys = _row_keys(row_space)
    for ref in base_refs:
        if ref.name not in frame.columns:
            raise ValueError(f"prefix causality input column is missing: {ref.name}")
        values = pd.to_numeric(frame[ref.name], errors="coerce").to_numpy()
        by_key = dict(zip(frame_keys, values, strict=True))
        base.register(ref, np.asarray([by_key[key] for key in target_keys]))
    return base.seal()


def verify_feature_prefix_causality(
    *,
    feature_plan: Any,
    feature_store: FeatureStore,
    feature_ref: FeatureRef,
    frame: pd.DataFrame,
    calendar_values: Sequence[object],
    row_space: RowSpace,
    base_refs: Sequence[BaseRef],
    parameters: Mapping[str, Any] | None = None,
    max_checks: int = 3,
) -> dict[str, object]:
    """Compare a factor feature with deterministic historical prefixes.

    A custom kernel receives complete arrays, so static source inspection cannot
    prove that it ignores future rows.  Each prefix is therefore independently
    rebuilt and compared by stock/date key with the same rows from the full run.
    """

    source = _normalized_frame(frame)
    source_keys = tuple(
        (str(code), pd.Timestamp(date).strftime("%Y-%m-%d"))
        for code, date in zip(source["stock_code"], source["trade_date"], strict=True)
    )
    full_keys = _row_keys(row_space)
    if len(source_keys) != row_space.n_rows or set(source_keys) != set(full_keys):
        return {
            "status": "failed",
            "reason": "row_space_mismatch",
            "checks": (),
        }
    date_ids = _prefix_date_ids(row_space.n_dates, max_checks=max_checks)
    if not date_ids:
        return {
            "status": "not_verified",
            "reason": "insufficient_history",
            "checks": (),
        }
    calendar = pd.DatetimeIndex(pd.to_datetime(list(calendar_values), errors="raise")).normalize()
    calendar = calendar.unique().sort_values()
    source_rows_by_key = {key: index for index, key in enumerate(full_keys)}
    full_values = np.asarray(feature_store.get(feature_ref), dtype=float)
    full_values_by_key = dict(zip(full_keys, full_values, strict=True))
    checks: list[dict[str, object]] = []

    for date_id in date_ids:
        cutoff = pd.Timestamp(row_space.trade_dates[date_id]).normalize()
        prefix = source.loc[source["trade_date"] <= cutoff].copy()
        prefix_calendar = calendar[calendar <= cutoff]
        try:
            prefix_row_space = _prefix_row_space(
                prefix,
                source_row_space=row_space,
                source_rows_by_key=source_rows_by_key,
                calendar_dates=prefix_calendar,
            )
            prefix_store = _prefix_base_store(
                prefix,
                row_space=prefix_row_space,
                base_refs=base_refs,
            )
            prefix_features = feature_plan.execute(prefix_store, parameters=parameters)
            actual = np.asarray(prefix_features.get(feature_ref), dtype=float)
            keys = _row_keys(prefix_row_space)
            expected = np.asarray([full_values_by_key[key] for key in keys], dtype=float)
        except Exception as exc:
            return {
                "status": "failed",
                "reason": "prefix_execution_failed",
                "cutoff": cutoff.strftime("%Y-%m-%d"),
                "error": f"{type(exc).__name__}: {exc}",
                "checks": tuple(checks),
            }

        matches = np.isclose(expected, actual, rtol=1e-10, atol=1e-12, equal_nan=True)
        mismatch_rows = np.flatnonzero(~matches)
        checks.append({"cutoff": cutoff.strftime("%Y-%m-%d"), "rows": int(len(keys))})
        if len(mismatch_rows):
            row = int(mismatch_rows[0])
            return {
                "status": "failed",
                "reason": "prefix_mismatch",
                "cutoff": cutoff.strftime("%Y-%m-%d"),
                "stock_code": keys[row][0],
                "trade_date": keys[row][1],
                "expected": float(expected[row]) if np.isfinite(expected[row]) else None,
                "actual": float(actual[row]) if np.isfinite(actual[row]) else None,
                "mismatch_count": int(len(mismatch_rows)),
                "checks": tuple(checks),
            }

    return {
        "status": "passed",
        "checks": tuple(checks),
        "feature_ref": feature_ref.name,
    }


def verify_factor_prefix_causality(
    *,
    feature_plan: Any,
    feature_store: FeatureStore,
    feature_refs: Sequence[FeatureRef],
    frame: pd.DataFrame,
    calendar_values: Sequence[object],
    row_space: RowSpace,
    base_refs: Sequence[BaseRef],
    parameters: Mapping[str, Any] | None = None,
    max_checks: int = 3,
) -> dict[str, object]:
    """Verify every feature column that can affect final factor evaluation.

    Neutralization consumes declared exposure columns after primary feature
    generation. Validating only the primary feature would leave a path for an
    exposure kernel to leak future values into the evaluated factor.
    """

    refs = tuple(dict.fromkeys(ref for ref in feature_refs if isinstance(ref, FeatureRef)))
    if not refs:
        return {"status": "not_verified", "reason": "no_feature_refs", "features": ()}
    reports: list[dict[str, object]] = []
    for ref in refs:
        report = verify_feature_prefix_causality(
            feature_plan=feature_plan,
            feature_store=feature_store,
            feature_ref=ref,
            frame=frame,
            calendar_values=calendar_values,
            row_space=row_space,
            base_refs=base_refs,
            parameters=parameters,
            max_checks=max_checks,
        )
        reports.append(report)
        if report.get("status") != "passed":
            return {**report, "feature_ref": ref.name, "features": tuple(reports)}
    return {"status": "passed", "features": tuple(reports)}


__all__ = ["verify_factor_prefix_causality", "verify_feature_prefix_causality"]
