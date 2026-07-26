from __future__ import annotations

from dataclasses import dataclass
from typing import Mapping

import numpy as np
import pandas as pd

from core.constants import COL_STOCK_CODE, COL_TRADE_DATE
from core.exceptions import DataValidationError
from core.invariants import ensure_trade_date_normalized


_REQUIRED_PRICE_COLUMNS = (COL_TRADE_DATE, COL_STOCK_CODE, "open", "high", "low", "close")
_WEIGHT_SUM_TOL = 1e-8


@dataclass(frozen=True, slots=True)
class StaticAllocationCostConfig:
    enable: bool = True
    commission_rate: float = 0.0003
    min_commission: float = 0.0
    stamp_duty_rate: float = 0.0
    slippage_bps: float = 0.0
    include_buy_commission: bool = True
    include_sell_commission: bool = True


@dataclass(frozen=True, slots=True)
class StaticAllocationConfig:
    target_weights: Mapping[str, float]
    target_weight_schedule: Mapping[object, Mapping[str, float]] | None = None
    initial_capital: float = 1_000_000.0
    lot_size: int = 100
    cash_buffer_pct: float = 0.0
    rebalance_frequency: str = "month_start"
    rebalance_dates: tuple[object, ...] = ()
    buy_price_col: str = "open"
    sell_price_col: str = "open"
    mark_price_col: str = "close"
    start_date: str | pd.Timestamp | None = None
    end_date: str | pd.Timestamp | None = None
    cost: StaticAllocationCostConfig = StaticAllocationCostConfig()
    normalize_weights: bool = False


@dataclass(frozen=True, slots=True)
class StaticAllocationResult:
    merged_df: pd.DataFrame
    orders_df: pd.DataFrame
    fills_df: pd.DataFrame
    positions_df: pd.DataFrame
    target_weights: dict[str, float]


def normalize_target_weights(
    target_weights: Mapping[str, float],
    *,
    normalize: bool = False,
) -> dict[str, float]:
    if not isinstance(target_weights, Mapping) or not target_weights:
        raise DataValidationError("target_weights must be a non-empty mapping.")

    out: dict[str, float] = {}
    for raw_code, raw_weight in target_weights.items():
        code = str(raw_code or "").strip().upper()
        if not code:
            raise DataValidationError("target_weights contains an empty stock_code.")
        if code in out:
            raise DataValidationError(
                f"target_weights contains duplicate stock_code after normalization: {code}"
            )
        try:
            weight = float(raw_weight)
        except Exception as exc:
            raise DataValidationError(
                f"target weight for {code} is not numeric: {raw_weight!r}"
            ) from exc
        if not np.isfinite(weight) or weight < 0:
            raise DataValidationError(
                f"target weight for {code} must be finite and non-negative."
            )
        if weight > 0:
            out[code] = weight

    if not out:
        raise DataValidationError("target_weights must contain at least one positive weight.")
    total = float(sum(out.values()))
    if total <= 0:
        raise DataValidationError("target_weights sum must be positive.")
    sorted_weights = sorted(out.items(), key=lambda item: item[0].casefold())
    if normalize:
        return {code: weight / total for code, weight in sorted_weights}
    if abs(total - 1.0) > _WEIGHT_SUM_TOL:
        raise DataValidationError(f"target_weights must sum to 1.0, got {total:.12f}.")
    return dict(sorted_weights)


def normalize_target_weight_schedule(
    target_weight_schedule: Mapping[object, Mapping[str, float]] | None,
    *,
    normalize: bool = False,
) -> tuple[tuple[pd.Timestamp, dict[str, float]], ...]:
    if not target_weight_schedule:
        return ()
    if not isinstance(target_weight_schedule, Mapping):
        raise DataValidationError(
            "target_weight_schedule must be a mapping of date -> target_weights."
        )

    out: list[tuple[pd.Timestamp, dict[str, float]]] = []
    seen_dates: set[pd.Timestamp] = set()
    for raw_date, raw_weights in target_weight_schedule.items():
        date = _normalize_bound(raw_date)
        if date is None:
            raise DataValidationError(
                "target_weight_schedule contains an empty effective date."
            )
        if date in seen_dates:
            raise DataValidationError(
                f"target_weight_schedule contains duplicate effective date: {date.date()}"
            )
        seen_dates.add(date)
        out.append((date, normalize_target_weights(raw_weights, normalize=normalize)))
    return tuple(sorted(out, key=lambda item: item[0]))


def _target_weights_for_date(
    base_weights: Mapping[str, float],
    schedule: tuple[tuple[pd.Timestamp, dict[str, float]], ...],
    date: pd.Timestamp,
) -> Mapping[str, float]:
    active: Mapping[str, float] = base_weights
    current = pd.Timestamp(date).normalize()
    for effective_date, weights in schedule:
        if current < effective_date:
            break
        active = weights
    return active


def _collect_target_codes(
    base_weights: Mapping[str, float],
    schedule: tuple[tuple[pd.Timestamp, dict[str, float]], ...],
) -> tuple[str, ...]:
    codes = set(base_weights)
    for _effective_date, weights in schedule:
        codes.update(weights)
    return tuple(sorted(codes, key=str.casefold))


def _normalize_bound(value: str | pd.Timestamp | None) -> pd.Timestamp | None:
    if value is None or str(value).strip() == "":
        return None
    return pd.Timestamp(value).normalize()


def _normalize_price_frame(
    stock_code: str,
    frame: pd.DataFrame,
    *,
    start_date: pd.Timestamp | None,
    end_date: pd.Timestamp | None,
) -> pd.DataFrame:
    if frame is None or frame.empty:
        raise DataValidationError(f"{stock_code}: price frame is empty.")
    missing = [col for col in _REQUIRED_PRICE_COLUMNS if col not in frame.columns]
    if missing:
        raise DataValidationError(f"{stock_code}: price frame missing columns: {missing}")

    out = ensure_trade_date_normalized(frame.copy(), col=COL_TRADE_DATE)
    out[COL_STOCK_CODE] = out[COL_STOCK_CODE].astype(str).str.strip().str.upper()
    if start_date is not None:
        out = out.loc[out[COL_TRADE_DATE].ge(start_date)].copy()
    if end_date is not None:
        out = out.loc[out[COL_TRADE_DATE].le(end_date)].copy()
    if out.empty:
        raise DataValidationError(f"{stock_code}: no price rows inside requested window.")

    for col in ("open", "high", "low", "close", "volume"):
        if col in out.columns:
            out[col] = pd.to_numeric(out[col], errors="coerce")
    for col in ("open", "high", "low", "close"):
        values = out[col].to_numpy(dtype="float64", copy=False)
        bad_mask = out[col].isna() | ~np.isfinite(values) | (out[col] <= 0)
        if bool(bad_mask.any()):
            sample = out.loc[bad_mask, [COL_TRADE_DATE, COL_STOCK_CODE]].head(5)
            raise DataValidationError(
                f"{stock_code}: invalid {col} values, sample={sample.to_dict(orient='records')}"
            )

    out = out.sort_values(COL_TRADE_DATE, kind="mergesort").reset_index(drop=True)
    duplicated = out[COL_TRADE_DATE].duplicated()
    if duplicated.any():
        sample = out.loc[duplicated, [COL_TRADE_DATE]].head(5).to_dict(orient="records")
        raise DataValidationError(f"{stock_code}: duplicate trade_date rows, sample={sample}")
    return out


def _prepare_price_frames(
    price_frames: Mapping[str, pd.DataFrame],
    *,
    target_weights: Mapping[str, float],
    start_date: pd.Timestamp | None,
    end_date: pd.Timestamp | None,
) -> dict[str, pd.DataFrame]:
    frames: dict[str, pd.DataFrame] = {}
    source_by_code = {
        str(code).strip().upper(): frame for code, frame in price_frames.items()
    }
    for code in target_weights:
        frame = source_by_code.get(code)
        if frame is None:
            raise DataValidationError(f"missing price frame for target asset: {code}")
        frames[code] = _normalize_price_frame(
            code,
            frame,
            start_date=start_date,
            end_date=end_date,
        )
    return frames


__all__ = [
    "StaticAllocationConfig",
    "StaticAllocationCostConfig",
    "StaticAllocationResult",
    "_collect_target_codes",
    "_normalize_bound",
    "_prepare_price_frames",
    "_target_weights_for_date",
    "normalize_target_weight_schedule",
    "normalize_target_weights",
]
