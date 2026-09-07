"""Native stock/date feature profiles for composite cross-sectional strategies."""
from __future__ import annotations

from collections.abc import Mapping, Sequence
from functools import partial

import numpy as np

from .feature_graph import FeatureGraph
from .native_kernels import _date_row_groups
from .native_feature_runtime import make_native_date_feature_node, make_native_stock_feature_graph, safe_divide, stock_rolling, stock_shift


_STANDARD_FEATURE_BUILDER = None


def configure_standard_feature_builder(builder) -> None:
    global _STANDARD_FEATURE_BUILDER
    _STANDARD_FEATURE_BUILDER = builder


BREADTH_ROTATION_STOCK_OUTPUTS = (
    "ret_1", "ret_5", "ret_20", "gap_pct", "close_pos",
    "volume_ratio", "amount_base20", "path20", "efficiency20",
)
BREADTH_ROTATION_DATE_OUTPUTS = (
    "ret_20_rank", "ret_5_rank", "efficiency_rank", "close_pos_rank", "volume_ratio_rank",
    "market_volume", "market_limit5", "market_deep_down20", "market_gap20",
    "market_deep_down5", "market_breadth_delta", "market_limit20", "market_close",
    "market_volume20", "market_breadth",
)
ACCELERATION_STOCK_OUTPUTS = (
    "acc_ret_1", "acc_ret_3", "acc_ret_10", "acc_ret_20", "acc_gap",
    "acc_volume_ratio", "acc_amount_base", "acc_close_pos", "acc_upper_rejection",
)
ACCELERATION_DATE_OUTPUTS = (
    "acc_market_volume", "acc_market_volume20", "acc_market_volume_delta",
    "acc_market_dispersion", "acc_market_dispersion20", "acc_market_breadth20",
    "acc_market_limit20", "acc_market_gap20", "acc_market_gap_delta",
    "acc_market_deep_down20",
)
INTRADAY_STOCK_OUTPUTS = (
    "ret_1", "ret_20", "gap_pct", "close_pos", "intraday_recovery",
    "close_position", "lower_tail", "volume_ratio", "amount_base20",
)
INTRADAY_DATE_OUTPUTS = (
    "market_return", "market_breadth", "market_close", "market_volume", "market_dispersion",
    "market_limit", "market_return5", "market_return20", "market_breadth5", "market_breadth20",
    "market_close5", "market_close20", "market_volume5", "market_volume20",
    "market_dispersion5", "market_dispersion20", "market_limit5", "market_limit20",
    "market_volume_delta", "market_gap20",
)
TREND_REPAIR_STOCK_OUTPUTS = (
    "one_day_return", "return_20", "return_60", "opening_gap", "intraday_change",
    "average_5", "average_20", "average_60", "close_location", "volume_multiple", "amount_floor",
)
TREND_REPAIR_DATE_OUTPUTS = (
    "market_return", "market_breadth", "market_gap", "market_close", "market_volume",
    "market_dispersion", "market_limit", "market_deep_down", "market_return5", "market_return20",
    "market_breadth5", "market_breadth20", "market_gap5", "market_gap20", "market_close5",
    "market_close20", "market_volume5", "market_volume20", "market_dispersion5",
    "market_dispersion20", "market_limit5", "market_limit20", "market_deep_down5",
    "market_deep_down20", "market_breadth_delta",
)
COMPRESSION_OUTPUTS = (
    "market_breadth_delta", "market_volume", "market_breadth10", "market_gap5",
    "market_return10", "market_close", "market_gap20", "market_breadth3",
    "market_deep_down",
)
COMPRESSION_STOCK_OUTPUTS = (
    "amount_floor", "participation", "daily_move", "gap_move", "session_location",
    "envelope", "quietness", "prior_top",
)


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
            output[int(date_id)] = float(np.std(valid, ddof=1)) if len(valid) > 1 else np.nan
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
    for position, date_id in enumerate(unique_dates):
        prior = [
            values.get(unique_dates[index], np.nan)
            for index in range(max(0, position - window), position)
        ]
        valid = np.asarray(prior, dtype=np.float64)
        valid = valid[np.isfinite(valid)]
        output[date_id] = float(np.mean(valid)) if len(valid) >= window else np.nan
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
        valid_values = sample[valid]
        order = np.argsort(valid_values, kind="stable")
        sorted_values = valid_values[order]
        ranks = np.empty(len(order), dtype=np.float64)
        start = 0
        while start < len(order):
            stop = start + 1
            while stop < len(order) and sorted_values[stop] == sorted_values[start]:
                stop += 1
            ranks[start:stop] = (start + 1 + stop) / (2.0 * len(order))
            start = stop
        output[rows[valid][order]] = ranks
    return output


def _cross_section_stock_features(
    values: Mapping[str, np.ndarray],
    stock_ids: np.ndarray,
    *,
    output_names: Sequence[str],
    family: str,
) -> Mapping[str, object]:
    standard_names = {
        "ret_1", "ret_2", "ret_3", "ret_5", "ret_10", "ret_20", "ret_60",
        "ret_120", "prev_close", "prev_ret_1", "gap_pct", "intraday_ret",
        "close_pos", "lower_shadow_pct", "upper_shadow_pct", "volume_ratio",
        "amount_base_20", "amount_base20", "range_pct", "body_pct",
        "high_20_prior", "prior_bottom",
    }
    if _STANDARD_FEATURE_BUILDER is None:
        raise RuntimeError("native cross-section profiles are not configured")
    base = _STANDARD_FEATURE_BUILDER(
        values,
        stock_ids,
        output_names=tuple(standard_names),
        source_profile="none",
        range_denominator="close",
    )
    if family == "breadth_rotation":
        path20 = stock_rolling(
            stock_shift(np.abs(base["ret_1"]), stock_ids, 1),
            stock_ids,
            20,
            mode="sum",
        )
        base["path20"] = path20
        base["efficiency20"] = safe_divide(np.abs(base["ret_20"]), path20)
    elif family == "acceleration":
        base["acc_ret_1"] = base["ret_1"]
        base["acc_ret_3"] = base["ret_3"]
        base["acc_ret_10"] = base["ret_10"]
        base["acc_ret_20"] = base["ret_20"]
        base["acc_gap"] = base["gap_pct"]
        base["acc_volume_ratio"] = base["volume_ratio"]
        base["acc_amount_base"] = base["amount_base_20"]
        base["acc_close_pos"] = base["close_pos"]
        base["acc_upper_rejection"] = base["upper_shadow_pct"]
    elif family == "intraday":
        base["intraday_recovery"] = base["intraday_ret"]
        base["close_position"] = base["close_pos"]
        base["lower_tail"] = base["lower_shadow_pct"]
        base["amount_base20"] = base["amount_base_20"]
    elif family == "trend_repair":
        base["one_day_return"] = base["ret_1"]
        base["return_20"] = base["ret_20"]
        base["return_60"] = base["ret_60"]
        base["opening_gap"] = base["gap_pct"]
        base["intraday_change"] = base["intraday_ret"]
        base["average_5"] = stock_rolling(
            stock_shift(values["close"], stock_ids, 1), stock_ids, 5
        )
        base["average_20"] = stock_rolling(
            stock_shift(values["close"], stock_ids, 1), stock_ids, 20
        )
        base["average_60"] = stock_rolling(
            stock_shift(values["close"], stock_ids, 1), stock_ids, 60
        )
        base["close_location"] = base["close_pos"]
        base["volume_multiple"] = base["volume_ratio"]
        base["amount_floor"] = base["amount_base_20"]
    elif family == "compression":
        base["daily_move"] = base["ret_1"]
        base["gap_move"] = base["gap_pct"]
        base["session_location"] = base["close_pos"]
        base["participation"] = base["volume_ratio"]
        base["amount_floor"] = base["amount_base_20"]
        base["prior_top"] = base["high_20_prior"]
        base["envelope"] = safe_divide(base["prior_top"], base["prior_bottom"]) - 1.0
        base["quietness"] = stock_rolling(
            stock_shift(base["daily_move"], stock_ids, 1),
            stock_ids,
            10,
            mode="std",
        )
    else:
        raise ValueError(f"unsupported native stock profile: {family!r}")
    return {name: base[name] for name in output_names}


def _make_date_wave_graph(
    *,
    kernel_id: str,
    family: str,
    stock_output_names: Sequence[str],
    date_output_names: Sequence[str],
) -> FeatureGraph:
    stock_names = tuple(stock_output_names)
    date_names = tuple(date_output_names)
    stock_builder = partial(
        _cross_section_stock_features,
        output_names=stock_names,
        family=family,
    )
    graph = make_native_stock_feature_graph(
        kernel_id=f"{kernel_id}_stock",
        input_names=("stock_code", "open", "high", "low", "close", "volume", "amount"),
        output_names=stock_names,
        builder=stock_builder,
        lookback=120,
        warmup=120,
    )
    date_builder = partial(
        _date_state_features,
        family=family,
        output_names=date_names,
    )
    date_kernel = make_native_date_feature_node(
        kernel_id=f"{kernel_id}_date",
        input_names=stock_names,
        output_names=date_names,
        builder=date_builder,
        halo=20,
    )
    graph.add(
        node_id=f"{kernel_id}_date",
        outputs=date_names,
        inputs=stock_names,
        kernel=date_kernel,
        scope="date",
        halo=20,
        parallel_safe=True,
        backend="numpy",
        source_hash=date_kernel.source_hash,
    )
    return graph


def make_breadth_rotation_feature_graph(*, kernel_id: str) -> FeatureGraph:
    return _make_date_wave_graph(
        kernel_id=kernel_id,
        family="breadth_rotation",
        stock_output_names=BREADTH_ROTATION_STOCK_OUTPUTS,
        date_output_names=BREADTH_ROTATION_DATE_OUTPUTS,
    )


def make_acceleration_feature_graph(*, kernel_id: str) -> FeatureGraph:
    return _make_date_wave_graph(
        kernel_id=kernel_id,
        family="acceleration",
        stock_output_names=ACCELERATION_STOCK_OUTPUTS,
        date_output_names=ACCELERATION_DATE_OUTPUTS,
    )


def make_intraday_feature_graph(*, kernel_id: str) -> FeatureGraph:
    return _make_date_wave_graph(
        kernel_id=kernel_id,
        family="intraday",
        stock_output_names=INTRADAY_STOCK_OUTPUTS,
        date_output_names=INTRADAY_DATE_OUTPUTS,
    )


def make_trend_repair_feature_graph(*, kernel_id: str) -> FeatureGraph:
    return _make_date_wave_graph(
        kernel_id=kernel_id,
        family="trend_repair",
        stock_output_names=TREND_REPAIR_STOCK_OUTPUTS,
        date_output_names=TREND_REPAIR_DATE_OUTPUTS,
    )


def make_compression_feature_graph(*, kernel_id: str) -> FeatureGraph:
    return _make_date_wave_graph(
        kernel_id=kernel_id,
        family="compression",
        stock_output_names=COMPRESSION_STOCK_OUTPUTS,
        date_output_names=COMPRESSION_OUTPUTS,
    )


__all__ = (
    "ACCELERATION_DATE_OUTPUTS", "ACCELERATION_STOCK_OUTPUTS",
    "BREADTH_ROTATION_DATE_OUTPUTS", "BREADTH_ROTATION_STOCK_OUTPUTS",
    "COMPRESSION_OUTPUTS", "COMPRESSION_STOCK_OUTPUTS",
    "INTRADAY_DATE_OUTPUTS", "INTRADAY_STOCK_OUTPUTS",
    "TREND_REPAIR_DATE_OUTPUTS", "TREND_REPAIR_STOCK_OUTPUTS",
    "make_acceleration_feature_graph", "make_breadth_rotation_feature_graph",
    "make_compression_feature_graph", "make_intraday_feature_graph",
    "make_trend_repair_feature_graph",
)
