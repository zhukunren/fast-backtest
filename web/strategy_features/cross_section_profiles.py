"""Native stock/date feature profiles for composite cross-sectional strategies."""

from __future__ import annotations

from typing import Any

from . import cross_section_profile_shared as _profile_shared
from .cross_section_profile_date import (
    _date_prior_mean,  # noqa: F401
    _date_rank,  # noqa: F401
    _date_stat,  # noqa: F401
    _date_state_features,  # noqa: F401
    _repeat_by_date,  # noqa: F401
)
from .cross_section_profile_graph import (
    make_acceleration_feature_graph,
    make_breadth_rotation_feature_graph,
    make_compression_feature_graph,
    make_intraday_feature_graph,
    make_trend_repair_feature_graph,
)
from .cross_section_profile_shared import (
    ACCELERATION_DATE_OUTPUTS,
    ACCELERATION_STOCK_OUTPUTS,
    BREADTH_ROTATION_DATE_OUTPUTS,
    BREADTH_ROTATION_STOCK_OUTPUTS,
    COMPRESSION_OUTPUTS,
    COMPRESSION_STOCK_OUTPUTS,
    INTRADAY_DATE_OUTPUTS,
    INTRADAY_STOCK_OUTPUTS,
    TREND_REPAIR_DATE_OUTPUTS,
    TREND_REPAIR_STOCK_OUTPUTS,
)
from .cross_section_profile_stock import _cross_section_stock_features as _cross_section_stock_features_impl

_STANDARD_FEATURE_BUILDER = _profile_shared._STANDARD_FEATURE_BUILDER


def configure_standard_feature_builder(builder: Any) -> None:
    global _STANDARD_FEATURE_BUILDER
    _STANDARD_FEATURE_BUILDER = builder
    _profile_shared.configure_standard_feature_builder(builder)


def _cross_section_stock_features(*args: Any, **kwargs: Any):
    _profile_shared._STANDARD_FEATURE_BUILDER = _STANDARD_FEATURE_BUILDER
    return _cross_section_stock_features_impl(*args, **kwargs)


__all__ = (
    "ACCELERATION_DATE_OUTPUTS",
    "ACCELERATION_STOCK_OUTPUTS",
    "BREADTH_ROTATION_DATE_OUTPUTS",
    "BREADTH_ROTATION_STOCK_OUTPUTS",
    "COMPRESSION_OUTPUTS",
    "COMPRESSION_STOCK_OUTPUTS",
    "INTRADAY_DATE_OUTPUTS",
    "INTRADAY_STOCK_OUTPUTS",
    "TREND_REPAIR_DATE_OUTPUTS",
    "TREND_REPAIR_STOCK_OUTPUTS",
    "make_acceleration_feature_graph",
    "make_breadth_rotation_feature_graph",
    "make_compression_feature_graph",
    "make_intraday_feature_graph",
    "make_trend_repair_feature_graph",
)
