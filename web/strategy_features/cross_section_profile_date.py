"""Date-scoped calculations for cross-sectional feature profiles."""

from __future__ import annotations

from collections.abc import Mapping, Sequence

import numpy as np

from core.array_ops import grouped_rows as _date_row_groups
from core.array_ops import rank_values
from quant_runtime.cross_section.date_reduction import DateReductionExecutor


def _repeat_by_date(date_ids: np.ndarray, daily: Mapping[int, float]) -> np.ndarray:
    output = np.full(len(date_ids), np.nan, dtype=np.float64)
    keys = np.asarray(sorted(daily), dtype=np.int64)
    if not len(keys):
        return output
    positions = np.searchsorted(keys, date_ids)
    positions = np.minimum(positions, len(keys) - 1)
    present = keys[positions] == date_ids
    values = np.asarray([daily[int(key)] for key in keys], dtype=np.float64)
    output[present] = values[positions[present]]
    return output


def _date_sample_stat(sample: np.ndarray, operation: str, threshold: float | None) -> float:
    if operation == "positive_ratio":
        return float(np.mean(sample > 0.0))
    if operation == "threshold_ratio":
        if threshold is None:
            raise ValueError("threshold_ratio requires threshold")
        return float(np.mean(sample > float(threshold)))
    if operation == "below_ratio":
        if threshold is None:
            raise ValueError("below_ratio requires threshold")
        return float(np.mean(sample < float(threshold)))
    valid = sample[np.isfinite(sample)]
    if not len(valid):
        return np.nan
    elif operation == "median":
        return float(np.median(valid))
    elif operation == "std":
        # Match pandas GroupBy.std's compensated Welford update.  The
        # date kernels are part of the exact migration boundary, so a
        # mathematically equivalent two-pass ``np.std`` is insufficient:
        # it can differ in the final bit and alter downstream thresholds.
        count = 0
        mean = 0.0
        squared_deviations = 0.0
        compensation = 0.0
        previous = 0.0
        consecutive = 0
        for value in valid:
            numeric = float(value)
            consecutive = consecutive + 1 if numeric == previous else 1
            previous_mean = mean - compensation
            adjusted = numeric - compensation
            delta = adjusted - mean
            compensation = delta + mean - adjusted
            count += 1
            mean += delta / count
            squared_deviations += (numeric - previous_mean) * (numeric - mean)
            previous = numeric
        if count <= 1:
            return np.nan
        elif consecutive >= count:
            return 0.0
        else:
            return float(np.sqrt(squared_deviations / (count - 1)))
    else:
        return float(np.mean(valid))


def _date_stat(
    values: np.ndarray, date_ids: np.ndarray, *, operation: str, threshold: float | None = None
) -> dict[int, float]:
    return {
        int(date): _date_sample_stat(np.asarray(values[rows], dtype=np.float64), operation, threshold)
        for date, rows in _date_row_groups(date_ids)
    }


def _date_prior_mean(values: Mapping[int, float], date_ids: np.ndarray, window: int) -> dict[int, float]:
    unique_dates = np.unique(date_ids)
    output: dict[int, float] = {}
    if not len(unique_dates):
        return output

    # Match pandas' fixed-window rolling reducer.  In particular, its
    # compensated sum keeps separate add/remove compensation terms as the
    # window advances; recomputing each window from scratch changes the last
    # bit of shared outputs and can change exact migration comparisons.
    shifted = np.full(len(unique_dates), np.nan, dtype=np.float64)
    if len(unique_dates) > 1:
        shifted[1:] = np.asarray(
            [values.get(unique_dates[index - 1], np.nan) for index in range(1, len(unique_dates))], dtype=np.float64
        )
    start_previous = 0
    end_previous = 0
    total = 0.0
    compensation_add = 0.0
    compensation_remove = 0.0
    count = 0
    negative_count = 0
    previous = np.nan
    consecutive = 0
    for position, date_id in enumerate(unique_dates):
        start = max(0, position - window + 1)
        end = position + 1
        if position == 0:
            start_previous = start
            end_previous = end
            ranges_to_remove = range(0)
            ranges_to_add = range(start, end)
        else:
            ranges_to_remove = range(start_previous, start)
            ranges_to_add = range(end_previous, end)
        for index in ranges_to_remove:
            value = shifted[index]
            if np.isnan(value):
                continue
            count -= 1
            negative_count -= 1 if value < 0.0 else 0
            y = -value - compensation_remove
            t = total + y
            compensation_remove = t - total - y
            total = t
        for index in ranges_to_add:
            value = shifted[index]
            if np.isnan(value):
                continue
            count += 1
            negative_count += 1 if value < 0.0 else 0
            y = value - compensation_add
            t = total + y
            compensation_add = t - total - y
            total = t
            consecutive = consecutive + 1 if value == previous else 1
            previous = value
        if count < window or count == 0:
            output[date_id] = np.nan
        else:
            result = total / count
            if consecutive >= count:
                result = previous
            elif negative_count == 0 and result < 0.0:
                result = 0.0
            elif negative_count == count and result > 0.0:
                result = 0.0
            output[date_id] = result
        start_previous = start
        end_previous = end
    return output


_DATE_STATISTICS = {
    "breadth_rotation": (
        ("market_return", "ret_1", "median", None),
        ("market_breadth", "ret_1", "positive_ratio", None),
        ("market_gap", "gap_pct", "median", None),
        ("market_close", "close_pos", "median", None),
        ("market_volume", "volume_ratio", "median", None),
        ("market_limit", "ret_1", "threshold_ratio", 0.095),
        ("market_deep_down", "ret_1", "below_ratio", -0.07),
    ),
    "acceleration": (
        ("acc_market_return", "acc_ret_1", "median", None),
        ("acc_market_breadth", "acc_ret_1", "positive_ratio", None),
        ("acc_market_gap", "acc_gap", "median", None),
        ("acc_market_close", "acc_close_pos", "median", None),
        ("acc_market_volume", "acc_volume_ratio", "median", None),
        ("acc_market_dispersion", "acc_ret_1", "std", None),
        ("acc_market_limit", "acc_ret_1", "threshold_ratio", 0.095),
        ("acc_market_deep_down", "acc_ret_1", "below_ratio", -0.07),
    ),
    "intraday": (
        ("market_return", "ret_1", "median", None),
        ("market_breadth", "ret_1", "positive_ratio", None),
        ("market_close", "close_position", "median", None),
        ("market_volume", "volume_ratio", "median", None),
        ("market_dispersion", "ret_1", "std", None),
        ("market_limit", "ret_1", "threshold_ratio", 0.095),
        ("market_gap", "gap_pct", "median", None),
    ),
    "trend_repair": (
        ("market_return", "one_day_return", "median", None),
        ("market_breadth", "one_day_return", "positive_ratio", None),
        ("market_gap", "opening_gap", "median", None),
        ("market_close", "close_location", "median", None),
        ("market_volume", "volume_multiple", "median", None),
        ("market_dispersion", "one_day_return", "std", None),
        ("market_limit", "one_day_return", "threshold_ratio", 0.095),
        ("market_deep_down", "one_day_return", "below_ratio", -0.07),
    ),
    "compression": (
        ("market_return", "daily_move", "median", None),
        ("market_breadth", "daily_move", "positive_ratio", None),
        ("market_gap", "gap_move", "median", None),
        ("market_close", "session_location", "median", None),
        ("market_volume", "participation", "median", None),
        ("market_dispersion", "daily_move", "std", None),
        ("market_limit", "daily_move", "threshold_ratio", 0.095),
        ("market_deep_down", "daily_move", "below_ratio", -0.07),
    ),
}
_DATE_RANKS = {
    "breadth_rotation": (
        ("ret_20_rank", "ret_20"),
        ("ret_5_rank", "ret_5"),
        ("efficiency_rank", "efficiency20"),
        ("close_pos_rank", "close_pos"),
        ("volume_ratio_rank", "volume_ratio"),
    ),
    "acceleration": (),
    "intraday": (),
    "trend_repair": (),
    "compression": (),
}


_DATE_WINDOWS = {
    "breadth_rotation": (3, 5, 10, 20),
    "acceleration": (20,),
    "intraday": (5, 20),
    "trend_repair": (5, 20),
    "compression": (3, 5, 10, 20),
}
_DATE_DELTAS = {
    "breadth_rotation": {
        "market_breadth_delta": "market_breadth",
        "market_gap_delta": "market_gap",
        "market_volume_delta": "market_volume",
    },
    "acceleration": {"acc_market_gap_delta": "acc_market_gap", "acc_market_volume_delta": "acc_market_volume"},
    "intraday": {"market_volume_delta": "market_volume"},
    "trend_repair": {"market_breadth_delta": "market_breadth"},
    "compression": {"market_breadth_delta": "market_breadth"},
}


def _date_state_features(
    values: Mapping[str, np.ndarray],
    date_ids: np.ndarray,
    *,
    family: str,
    output_names: Sequence[str],
    parallel_executor=None,
    parallel_workers: int = 1,
    diagnostics=None,
) -> Mapping[str, object]:
    if family not in _DATE_STATISTICS:
        raise ValueError(f"unsupported native date profile: {family!r}")
    needed = set(output_names)
    deltas = {name: base for name, base in _DATE_DELTAS[family].items() if name in needed}
    for base in deltas.values():
        needed.update((base, f"{base}20"))
    windows = _DATE_WINDOWS[family]
    specifications = tuple(
        item
        for item in _DATE_STATISTICS[family]
        if item[0] in needed or any(f"{item[0]}{window}" in needed for window in windows)
    )
    rank_columns = tuple(item for item in _DATE_RANKS[family] if item[0] in needed)
    reduction = DateReductionExecutor(
        values,
        date_ids,
        _date_sample_stat,
        executor=parallel_executor,
        workers=parallel_workers,
        diagnostics=diagnostics,
        native_reductions=True,
    )
    bases, output = reduction.execute(specifications, rank_columns)
    for name, daily in bases.items():
        if name in needed:
            output[name] = reduction.broadcast(daily)
        for window in windows:
            target = f"{name}{window}"
            if target in needed:
                output[target] = reduction.broadcast(_date_prior_mean(daily, reduction.dates, window))
    for name, base in deltas.items():
        output[name] = output[base] - output[f"{base}20"]
    return {name: output[name] for name in output_names}


def _date_rank(values: np.ndarray, date_ids: np.ndarray) -> np.ndarray:
    output = np.full(len(values), np.nan, dtype=np.float64)
    for _date_id, rows in _date_row_groups(date_ids):
        sample = np.asarray(values[rows], dtype=np.float64)
        valid = np.isfinite(sample)
        if not bool(valid.any()):
            continue
        order, ranks = rank_values(sample[valid], as_percent=True)
        output[rows[valid][order]] = ranks
    return output
