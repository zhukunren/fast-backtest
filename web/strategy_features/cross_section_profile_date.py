"""Date-scoped calculations for cross-sectional feature profiles."""
from __future__ import annotations

from collections.abc import Mapping, Sequence

import numpy as np

from core.array_ops import grouped_rows as _date_row_groups, rank_values


def _repeat_by_date(
    date_ids: np.ndarray,
    daily: Mapping[int, float],
) -> np.ndarray:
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


def _date_stat(
    values: np.ndarray,
    date_ids: np.ndarray,
    *,
    operation: str,
    threshold: float | None = None,
) -> dict[int, float]:
    output: dict[int, float] = {}
    for date_id, rows in _date_row_groups(date_ids):
        sample = np.asarray(values[rows], dtype=np.float64)
        if operation == "positive_ratio":
            output[int(date_id)] = float(np.mean(sample > 0.0))
            continue
        if operation == "threshold_ratio":
            if threshold is None:
                raise ValueError("threshold_ratio requires threshold")
            output[int(date_id)] = float(np.mean(sample > float(threshold)))
            continue
        if operation == "below_ratio":
            if threshold is None:
                raise ValueError("below_ratio requires threshold")
            output[int(date_id)] = float(np.mean(sample < float(threshold)))
            continue
        valid = sample[np.isfinite(sample)]
        if not len(valid):
            output[int(date_id)] = np.nan
        elif operation == "median":
            output[int(date_id)] = float(np.median(valid))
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
                output[int(date_id)] = np.nan
            elif consecutive >= count:
                output[int(date_id)] = 0.0
            else:
                output[int(date_id)] = float(
                    np.sqrt(squared_deviations / (count - 1))
                )
        else:
            output[int(date_id)] = float(np.mean(valid))
    return output


def _date_prior_mean(
    values: Mapping[int, float],
    date_ids: np.ndarray,
    window: int,
) -> dict[int, float]:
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
            [values.get(unique_dates[index - 1], np.nan) for index in range(1, len(unique_dates))],
            dtype=np.float64,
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


def _date_state_features(
    values: Mapping[str, np.ndarray],
    date_ids: np.ndarray,
    *,
    family: str,
    output_names: Sequence[str],
) -> Mapping[str, object]:
    if family == "breadth_rotation":
        bases = {
            "market_return": _date_stat(values["ret_1"], date_ids, operation="median"),
            "market_breadth": _date_stat(values["ret_1"], date_ids, operation="positive_ratio"),
            "market_gap": _date_stat(values["gap_pct"], date_ids, operation="median"),
            "market_close": _date_stat(values["close_pos"], date_ids, operation="median"),
            "market_volume": _date_stat(values["volume_ratio"], date_ids, operation="median"),
            "market_limit": _date_stat(
                values["ret_1"], date_ids, operation="threshold_ratio", threshold=0.095
            ),
            "market_deep_down": _date_stat(
                values["ret_1"], date_ids, operation="below_ratio", threshold=-0.07
            ),
        }
        output: dict[str, np.ndarray] = {}
        for name, daily in bases.items():
            output[name] = _repeat_by_date(date_ids, daily)
            for window in (3, 5, 10, 20):
                prior = _date_prior_mean(daily, date_ids, window)
                output[f"{name}{window}"] = _repeat_by_date(date_ids, prior)
        output["market_breadth_delta"] = output["market_breadth"] - output["market_breadth20"]
        output["market_gap_delta"] = output["market_gap"] - output["market_gap20"]
        output["market_volume_delta"] = output["market_volume"] - output["market_volume20"]
        result = {
            "ret_20_rank": _date_rank(values["ret_20"], date_ids),
            "ret_5_rank": _date_rank(values["ret_5"], date_ids),
            "efficiency_rank": _date_rank(values["efficiency20"], date_ids),
            "close_pos_rank": _date_rank(values["close_pos"], date_ids),
            "volume_ratio_rank": _date_rank(values["volume_ratio"], date_ids),
            **output,
        }
        return {name: result[name] for name in output_names}

    if family == "acceleration":
        bases = {
            "acc_market_return": _date_stat(values["acc_ret_1"], date_ids, operation="median"),
            "acc_market_breadth": _date_stat(values["acc_ret_1"], date_ids, operation="positive_ratio"),
            "acc_market_gap": _date_stat(values["acc_gap"], date_ids, operation="median"),
            "acc_market_close": _date_stat(values["acc_close_pos"], date_ids, operation="median"),
            "acc_market_volume": _date_stat(values["acc_volume_ratio"], date_ids, operation="median"),
            "acc_market_dispersion": _date_stat(values["acc_ret_1"], date_ids, operation="std"),
            "acc_market_limit": _date_stat(
                values["acc_ret_1"], date_ids, operation="threshold_ratio", threshold=0.095
            ),
            "acc_market_deep_down": _date_stat(
                values["acc_ret_1"], date_ids, operation="below_ratio", threshold=-0.07
            ),
        }
        output: dict[str, np.ndarray] = {}
        for name, daily in bases.items():
            output[name] = _repeat_by_date(date_ids, daily)
            prior = _date_prior_mean(daily, date_ids, 20)
            output[f"{name}20"] = _repeat_by_date(date_ids, prior)
        output["acc_market_gap_delta"] = output["acc_market_gap"] - output["acc_market_gap20"]
        output["acc_market_volume_delta"] = output["acc_market_volume"] - output["acc_market_volume20"]
        result = {
            "acc_market_volume": output["acc_market_volume"],
            "acc_market_volume20": output["acc_market_volume20"],
            "acc_market_volume_delta": output["acc_market_volume_delta"],
            "acc_market_dispersion": output["acc_market_dispersion"],
            "acc_market_dispersion20": output["acc_market_dispersion20"],
            "acc_market_breadth20": output["acc_market_breadth20"],
            "acc_market_limit20": output["acc_market_limit20"],
            "acc_market_gap20": output["acc_market_gap20"],
            "acc_market_gap_delta": output["acc_market_gap_delta"],
            "acc_market_deep_down20": output["acc_market_deep_down20"],
        }
        return {name: result[name] for name in output_names}

    if family == "intraday":
        bases = {
            "market_return": _date_stat(values["ret_1"], date_ids, operation="median"),
            "market_breadth": _date_stat(values["ret_1"], date_ids, operation="positive_ratio"),
            "market_close": _date_stat(values["close_position"], date_ids, operation="median"),
            "market_volume": _date_stat(values["volume_ratio"], date_ids, operation="median"),
            "market_dispersion": _date_stat(values["ret_1"], date_ids, operation="std"),
            "market_limit": _date_stat(
                values["ret_1"], date_ids, operation="threshold_ratio", threshold=0.095
            ),
            "market_gap": _date_stat(values["gap_pct"], date_ids, operation="median"),
        }
        output: dict[str, np.ndarray] = {}
        for name, daily in bases.items():
            output[name] = _repeat_by_date(date_ids, daily)
            for window in (5, 20):
                output[f"{name}{window}"] = _repeat_by_date(
                    date_ids, _date_prior_mean(daily, date_ids, window)
                )
        output["market_volume_delta"] = output["market_volume"] - output["market_volume20"]
        output["market_gap20"] = output["market_gap20"]
        return {name: output[name] for name in output_names}

    if family == "trend_repair":
        bases = {
            "market_return": _date_stat(values["one_day_return"], date_ids, operation="median"),
            "market_breadth": _date_stat(values["one_day_return"], date_ids, operation="positive_ratio"),
            "market_gap": _date_stat(values["opening_gap"], date_ids, operation="median"),
            "market_close": _date_stat(values["close_location"], date_ids, operation="median"),
            "market_volume": _date_stat(values["volume_multiple"], date_ids, operation="median"),
            "market_dispersion": _date_stat(values["one_day_return"], date_ids, operation="std"),
            "market_limit": _date_stat(
                values["one_day_return"], date_ids, operation="threshold_ratio", threshold=0.095
            ),
            "market_deep_down": _date_stat(
                values["one_day_return"], date_ids, operation="below_ratio", threshold=-0.07
            ),
        }
        output: dict[str, np.ndarray] = {}
        for name, daily in bases.items():
            output[name] = _repeat_by_date(date_ids, daily)
            for window in (5, 20):
                output[f"{name}{window}"] = _repeat_by_date(
                    date_ids, _date_prior_mean(daily, date_ids, window)
                )
        output["market_breadth_delta"] = output["market_breadth"] - output["market_breadth20"]
        return {name: output[name] for name in output_names}

    if family == "compression":
        bases = {
            "market_return": _date_stat(values["daily_move"], date_ids, operation="median"),
            "market_breadth": _date_stat(values["daily_move"], date_ids, operation="positive_ratio"),
            "market_gap": _date_stat(values["gap_move"], date_ids, operation="median"),
            "market_close": _date_stat(values["session_location"], date_ids, operation="median"),
            "market_volume": _date_stat(values["participation"], date_ids, operation="median"),
            "market_dispersion": _date_stat(values["daily_move"], date_ids, operation="std"),
            "market_limit": _date_stat(
                values["daily_move"], date_ids, operation="threshold_ratio", threshold=0.095
            ),
            "market_deep_down": _date_stat(
                values["daily_move"], date_ids, operation="below_ratio", threshold=-0.07
            ),
        }
        output: dict[str, np.ndarray] = {}
        for name, daily in bases.items():
            output[name] = _repeat_by_date(date_ids, daily)
            for window in (3, 5, 10, 20):
                output[f"{name}{window}"] = _repeat_by_date(
                    date_ids, _date_prior_mean(daily, date_ids, window)
                )
        output["market_breadth_delta"] = output["market_breadth"] - output["market_breadth20"]
        return {name: output[name] for name in output_names}

    raise ValueError(f"unsupported native date profile: {family!r}")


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
