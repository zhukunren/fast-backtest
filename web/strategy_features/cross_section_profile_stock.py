"""Stock-scoped calculations for cross-sectional feature profiles."""
from __future__ import annotations

from collections.abc import Mapping, Sequence

import numpy as np

from strategies.native_feature_runtime import safe_divide, stock_rolling, stock_shift

from . import cross_section_profile_shared as _shared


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
    if _shared._STANDARD_FEATURE_BUILDER is None:
        raise RuntimeError("native cross-section profiles are not configured")
    base = _shared._STANDARD_FEATURE_BUILDER(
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
