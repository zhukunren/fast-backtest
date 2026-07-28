from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

import pandas as pd

from core.invariants import assert_price_frame_preserved, capture_price_frame_invariants
from strategies.protocol import (
    PanelFeatureFunction,
    PanelSignalFunction,
    TargetWeightFunction,
)
from strategies.signals import preprocess_ohlcv
from strategies.factory import create_strategy_class as _create_strategy_class
from strategies.templates.guardrails import apply_guardrails
from strategies.timing import (
    TimingSignalHook,
    build_board_time_ok as _build_board_time_ok,
    build_index_time_ok,
)


StrategySignalHook = Callable[[pd.DataFrame], tuple[pd.Series, pd.Series, pd.DataFrame]]
MarketFeaturesHook = Callable[[pd.DataFrame], pd.DataFrame]


@dataclass(slots=True)
class TemplateRuntime:
    """Fixed strategy wrapper; AI-authored modules should edit hooks, not this class."""

    strategy_meta: dict[str, Any]
    build_strategy_signals_hook: StrategySignalHook
    build_market_features_hook: MarketFeaturesHook
    build_index_timing_signal: TimingSignalHook
    build_board_timing_signal: TimingSignalHook

    def _prepare_price_frame(self, df: pd.DataFrame) -> pd.DataFrame:
        # One explicit copy protects caller-owned frames while hooks freely add columns.
        return preprocess_ohlcv(df.copy())

    def trade_function(self, df: pd.DataFrame) -> pd.DataFrame:
        out = self._prepare_price_frame(df)
        expected = capture_price_frame_invariants(out, error_cls=ValueError)
        buy_cond, sell_cond, out = self.build_strategy_signals_hook(out)
        if out is None:
            raise ValueError("build_strategy_signals() must return the working DataFrame as the third value.")
        assert_price_frame_preserved(expected, out, source="build_strategy_signals()", error_cls=ValueError)
        return apply_guardrails(out, buy_cond, sell_cond, self.strategy_meta["sort_spec"])

    def build_market_features(self, df: pd.DataFrame) -> pd.DataFrame:
        out = self._prepare_price_frame(df)
        expected = capture_price_frame_invariants(
            out,
            include_price_values=False,
            error_cls=ValueError,
        )
        features = self.build_market_features_hook(out)
        if features is None or features.empty:
            raise ValueError("build_market_features_hook() returned an empty DataFrame.")
        assert_price_frame_preserved(
            expected,
            features,
            source="build_market_features_hook()",
            error_cls=ValueError,
        )

        rank_specs = self.strategy_meta.get("market_rank_specs", []) or []
        feature_cols = [
            str(item.get("feature_col", "")).strip()
            for item in rank_specs
            if isinstance(item, dict) and str(item.get("feature_col", "")).strip()
        ]
        aggregate_specs = self.strategy_meta.get("market_aggregate_specs", []) or []
        aggregate_source_cols = [
            str(item.get("source_col", "")).strip()
            for item in aggregate_specs
            if isinstance(item, dict) and str(item.get("source_col", "")).strip()
        ]
        required = {
            "trade_date",
            "stock_code",
            *feature_cols,
            *aggregate_source_cols,
        }
        missing = required - set(features.columns)
        if missing:
            raise ValueError(f"build_market_features_hook() missing columns: {sorted(missing)}")
        return features.copy()

    def build_time_ok(self, stock_code: str) -> pd.DataFrame:
        return build_index_time_ok(
            strategy_meta=self.strategy_meta,
            build_index_timing_signal=self.build_index_timing_signal,
            stock_code=stock_code,
        )

    def build_board_time_ok(self, board_code: str) -> pd.DataFrame:
        return _build_board_time_ok(
            strategy_meta=self.strategy_meta,
            build_board_timing_signal=self.build_board_timing_signal,
            board_code=board_code,
        )

    def reset_runtime_state(self) -> None:
        """This runtime keeps no mutable strategy-local state."""

    def create_strategy_class(
        self,
        *,
        trade_function: Callable[[pd.DataFrame], pd.DataFrame] | None = None,
        strategy_semantics: dict[str, Any] | None = None,
        strategy_description: dict[str, Any] | None = None,
        strategy_limits: dict[str, Any] | None = None,
        build_market_features: Callable[[pd.DataFrame], pd.DataFrame] | None = None,
        build_panel_features: PanelFeatureFunction | None = None,
        build_panel_signals: PanelSignalFunction | None = None,
        build_target_weights: TargetWeightFunction | None = None,
        build_time_ok: Callable[[str], pd.DataFrame] | None = None,
        build_board_time_ok: Callable[[str], pd.DataFrame] | None = None,
        class_name: str = "Strategy",
    ):
        return _create_strategy_class(
            trade_function=trade_function or self.trade_function,
            strategy_meta=self.strategy_meta,
            strategy_semantics=strategy_semantics,
            strategy_description=strategy_description,
            strategy_limits=strategy_limits,
            build_market_features=build_market_features or self.build_market_features,
            build_panel_features=build_panel_features,
            build_panel_signals=build_panel_signals,
            build_target_weights=build_target_weights,
            build_time_ok=build_time_ok or self.build_time_ok,
            build_board_time_ok=build_board_time_ok or self.build_board_time_ok,
            reset_runtime_state=self.reset_runtime_state,
            class_name=class_name,
        )


def create_template_runtime(
    *,
    strategy_meta: dict[str, Any],
    build_strategy_signals: StrategySignalHook,
    build_market_features_hook: MarketFeaturesHook,
    build_index_timing_signal: TimingSignalHook,
    build_board_timing_signal: TimingSignalHook,
) -> TemplateRuntime:
    if not isinstance(strategy_meta, dict):
        raise TypeError("strategy_meta must be a dict")
    return TemplateRuntime(
        strategy_meta=strategy_meta,
        build_strategy_signals_hook=build_strategy_signals,
        build_market_features_hook=build_market_features_hook,
        build_index_timing_signal=build_index_timing_signal,
        build_board_timing_signal=build_board_timing_signal,
    )


__all__ = [
    "MarketFeaturesHook",
    "StrategySignalHook",
    "TemplateRuntime",
    "create_template_runtime",
]
