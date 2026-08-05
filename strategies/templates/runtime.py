from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

import pandas as pd

from core.invariants import assert_price_frame_preserved, capture_price_frame_invariants
from data.market_panel import _normalize_panel_frame
from strategies.factory import create_strategy_class as _create_strategy_class
from strategies.panel import mark_panel_sorted
from strategies.signals import preprocess_ohlcv
from strategies.templates.guardrails import apply_guardrails
from strategies.timing import (
    TimingSignalHook,
    build_board_time_ok as _build_board_time_ok,
    build_index_time_ok,
)


PanelFeatureSourceHook = Callable[[pd.DataFrame], pd.DataFrame]
PanelSignalAuthorHook = Callable[
    [pd.DataFrame], tuple[pd.Series, pd.Series, pd.DataFrame]
]
StrategySignalHook = Callable[[pd.DataFrame], tuple[pd.Series, pd.Series, pd.DataFrame]]
MarketFeaturesHook = Callable[[pd.DataFrame], pd.DataFrame]


@dataclass(slots=True)
class TemplateRuntime:
    """Fixed panel runtime used by the authoring templates."""

    strategy_meta: dict[str, Any]
    build_signal_frame_hook: PanelSignalAuthorHook
    build_panel_feature_sources_hook: PanelFeatureSourceHook
    build_index_timing_signal: TimingSignalHook
    build_board_timing_signal: TimingSignalHook

    def _prepare_panel(self, panel: pd.DataFrame) -> pd.DataFrame:
        return _normalize_panel_frame(panel.copy())

    def build_panel_features(self, panel: pd.DataFrame) -> pd.DataFrame:
        source = self._prepare_panel(panel)
        expected = capture_price_frame_invariants(source, include_price_values=False, error_cls=ValueError)
        frames: list[pd.DataFrame] = []
        for _, group in source.groupby("stock_code", sort=False):
            features = self.build_panel_feature_sources_hook(group.copy())
            if not isinstance(features, pd.DataFrame):
                raise ValueError("build_panel_feature_sources() must return a DataFrame")
            assert_price_frame_preserved(
                capture_price_frame_invariants(
                    group,
                    include_price_values=False,
                    error_cls=ValueError,
                ),
                features,
                source="build_panel_feature_sources",
                allow_price_projection=True,
                error_cls=ValueError,
            )
            feature_cols = [
                column
                for column in features.columns
                if column not in {"trade_date", "stock_code"}
                and column not in group.columns
            ]
            if feature_cols:
                enriched = group.merge(
                    features.loc[:, ["trade_date", "stock_code", *feature_cols]],
                    on=["trade_date", "stock_code"],
                    how="left",
                    sort=False,
                    validate="one_to_one",
                )
            else:
                enriched = group.copy()
            frames.append(enriched)
        out = pd.concat(frames, ignore_index=True) if frames else source.iloc[0:0].copy()
        assert_price_frame_preserved(expected, out, source="build_panel_features", error_cls=ValueError)
        return mark_panel_sorted(out)

    def build_panel_signals(self, panel: pd.DataFrame) -> pd.DataFrame:
        source = self._prepare_panel(panel)
        expected = capture_price_frame_invariants(source, error_cls=ValueError)
        frames: list[pd.DataFrame] = []
        for _, group in source.groupby("stock_code", sort=False):
            buy_cond, sell_cond, out = self.build_signal_frame_hook(group.copy())
            if not isinstance(out, pd.DataFrame):
                raise ValueError("build_signal_frame_hook() must return a DataFrame as its third value")
            assert_price_frame_preserved(
                capture_price_frame_invariants(group, error_cls=ValueError),
                out,
                source="build_signal_frame_hook",
                error_cls=ValueError,
            )
            out = apply_guardrails(out, buy_cond, sell_cond, self.strategy_meta["sort_spec"])
            frames.append(out)
        result = pd.concat(frames, ignore_index=True) if frames else source.iloc[0:0].copy()
        assert_price_frame_preserved(expected, result, source="build_panel_signals", error_cls=ValueError)
        return mark_panel_sorted(result)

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
        return None

    def create_strategy_class(
        self,
        *,
        strategy_semantics: dict[str, Any] | None = None,
        strategy_description: dict[str, Any] | None = None,
        strategy_limits: dict[str, Any] | None = None,
        build_panel_features: Callable[[pd.DataFrame], pd.DataFrame] | None = None,
        build_panel_signals: Callable[[pd.DataFrame], pd.DataFrame] | None = None,
        build_single_signals: Callable[[pd.DataFrame], pd.DataFrame] | None = None,
        build_target_weights: Callable[..., Any] | None = None,
        build_time_ok: Callable[[str], pd.DataFrame] | None = None,
        build_board_time_ok: Callable[[str], pd.DataFrame] | None = None,
        class_name: str = "Strategy",
    ):
        return _create_strategy_class(
            strategy_meta=self.strategy_meta,
            strategy_semantics=strategy_semantics,
            strategy_description=strategy_description,
            strategy_limits=strategy_limits,
            build_panel_features=build_panel_features or self.build_panel_features,
            build_panel_signals=build_panel_signals or self.build_panel_signals,
            build_single_signals=build_single_signals,
            build_target_weights=build_target_weights,
            build_time_ok=build_time_ok or self.build_time_ok,
            build_board_time_ok=build_board_time_ok or self.build_board_time_ok,
            reset_runtime_state=self.reset_runtime_state,
            class_name=class_name,
        )


@dataclass(slots=True)
class _LegacyTemplateRuntime:
    """Compatibility wrapper for generated modules authored before panel cutover."""

    strategy_meta: dict[str, Any]
    build_strategy_signals_hook: StrategySignalHook
    build_market_features_hook: MarketFeaturesHook
    build_index_timing_signal: TimingSignalHook
    build_board_timing_signal: TimingSignalHook

    def _prepare_price_frame(self, df: pd.DataFrame) -> pd.DataFrame:
        return preprocess_ohlcv(df.copy())

    def _prepare_panel(self, panel: pd.DataFrame) -> pd.DataFrame:
        return _normalize_panel_frame(panel.copy())

    def trade_function(self, df: pd.DataFrame) -> pd.DataFrame:
        out = self._prepare_price_frame(df)
        expected = capture_price_frame_invariants(out, error_cls=ValueError)
        buy_cond, sell_cond, out = self.build_strategy_signals_hook(out)
        if out is None:
            raise ValueError(
                "build_strategy_signals() must return the working DataFrame as the third value."
            )
        assert_price_frame_preserved(
            expected,
            out,
            source="build_strategy_signals()",
            error_cls=ValueError,
        )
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
            raise ValueError(
                f"build_market_features_hook() missing columns: {sorted(missing)}"
            )
        return features.copy()

    def build_panel_features(self, panel: pd.DataFrame) -> pd.DataFrame:
        source = self._prepare_panel(panel)
        expected = capture_price_frame_invariants(
            source,
            include_price_values=False,
            error_cls=ValueError,
        )
        frames: list[pd.DataFrame] = []
        for _, group in source.groupby("stock_code", sort=False):
            features = self.build_market_features_hook(group.copy())
            if not isinstance(features, pd.DataFrame):
                raise ValueError("build_market_features_hook() must return a DataFrame")
            assert_price_frame_preserved(
                capture_price_frame_invariants(
                    group,
                    include_price_values=False,
                    error_cls=ValueError,
                ),
                features,
                source="build_market_features_hook()",
                allow_price_projection=True,
                error_cls=ValueError,
            )
            feature_cols = [
                column
                for column in features.columns
                if column not in {"trade_date", "stock_code"}
                and column not in group.columns
            ]
            if feature_cols:
                enriched = group.merge(
                    features.loc[:, ["trade_date", "stock_code", *feature_cols]],
                    on=["trade_date", "stock_code"],
                    how="left",
                    sort=False,
                    validate="one_to_one",
                )
            else:
                enriched = group.copy()
            frames.append(enriched)
        result = pd.concat(frames, ignore_index=True) if frames else source.iloc[0:0].copy()
        assert_price_frame_preserved(
            expected,
            result,
            source="build_panel_features",
            error_cls=ValueError,
        )
        return mark_panel_sorted(result)

    def build_panel_signals(self, panel: pd.DataFrame) -> pd.DataFrame:
        source = self._prepare_panel(panel)
        expected = capture_price_frame_invariants(source, error_cls=ValueError)
        frames: list[pd.DataFrame] = []
        for _, group in source.groupby("stock_code", sort=False):
            buy_cond, sell_cond, out = self.build_strategy_signals_hook(group.copy())
            if not isinstance(out, pd.DataFrame):
                raise ValueError(
                    "build_strategy_signals() must return a DataFrame as the third value"
                )
            assert_price_frame_preserved(
                capture_price_frame_invariants(group, error_cls=ValueError),
                out,
                source="build_strategy_signals()",
                error_cls=ValueError,
            )
            frames.append(
                apply_guardrails(
                    out,
                    buy_cond,
                    sell_cond,
                    self.strategy_meta["sort_spec"],
                )
            )
        result = pd.concat(frames, ignore_index=True) if frames else source.iloc[0:0].copy()
        assert_price_frame_preserved(
            expected,
            result,
            source="build_panel_signals",
            error_cls=ValueError,
        )
        return mark_panel_sorted(result)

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
        return None

    def create_strategy_class(
        self,
        *,
        trade_function: Callable[[pd.DataFrame], pd.DataFrame] | None = None,
        strategy_semantics: dict[str, Any] | None = None,
        strategy_description: dict[str, Any] | None = None,
        strategy_limits: dict[str, Any] | None = None,
        build_market_features: Callable[[pd.DataFrame], pd.DataFrame] | None = None,
        build_panel_features: Callable[[pd.DataFrame], pd.DataFrame] | None = None,
        build_panel_signals: Callable[[pd.DataFrame], pd.DataFrame] | None = None,
        build_single_signals: Callable[[pd.DataFrame], pd.DataFrame] | None = None,
        build_target_weights: Callable[..., Any] | None = None,
        build_time_ok: Callable[[str], pd.DataFrame] | None = None,
        build_board_time_ok: Callable[[str], pd.DataFrame] | None = None,
        class_name: str = "Strategy",
    ):
        trade_hook = trade_function or self.trade_function
        market_features_hook = build_market_features or self.build_market_features
        strategy_class = _create_strategy_class(
            strategy_meta=self.strategy_meta,
            strategy_semantics=strategy_semantics,
            strategy_description=strategy_description,
            strategy_limits=strategy_limits,
            build_panel_features=build_panel_features or self.build_panel_features,
            build_panel_signals=build_panel_signals or self.build_panel_signals,
            build_single_signals=build_single_signals,
            build_target_weights=build_target_weights,
            build_time_ok=build_time_ok or self.build_time_ok,
            build_board_time_ok=build_board_time_ok or self.build_board_time_ok,
            reset_runtime_state=self.reset_runtime_state,
            class_name=class_name,
        )
        strategy_class.__module__ = str(getattr(trade_hook, "__module__", "") or strategy_class.__module__)
        strategy_class.trade_function = staticmethod(trade_hook)
        strategy_class.build_market_features = staticmethod(market_features_hook)
        return strategy_class


def create_template_runtime(
    *,
    strategy_meta: dict[str, Any],
    build_signal_frame: PanelSignalAuthorHook | None = None,
    build_panel_feature_sources: PanelFeatureSourceHook | None = None,
    build_index_timing_signal: TimingSignalHook,
    build_board_timing_signal: TimingSignalHook,
    build_strategy_signals: StrategySignalHook | None = None,
    build_market_features_hook: MarketFeaturesHook | None = None,
) -> TemplateRuntime | _LegacyTemplateRuntime:
    if not isinstance(strategy_meta, dict):
        raise TypeError("strategy_meta must be a dict")
    legacy_requested = (
        build_strategy_signals is not None or build_market_features_hook is not None
    )
    if legacy_requested:
        if build_signal_frame is not None or build_panel_feature_sources is not None:
            raise TypeError("legacy and panel runtime hooks cannot be mixed")
        if build_strategy_signals is None or build_market_features_hook is None:
            raise TypeError(
                "legacy runtime requires build_strategy_signals and build_market_features_hook"
            )
        return _LegacyTemplateRuntime(
            strategy_meta=strategy_meta,
            build_strategy_signals_hook=build_strategy_signals,
            build_market_features_hook=build_market_features_hook,
            build_index_timing_signal=build_index_timing_signal,
            build_board_timing_signal=build_board_timing_signal,
        )
    if build_signal_frame is None or build_panel_feature_sources is None:
        raise TypeError(
            "panel runtime requires build_signal_frame and build_panel_feature_sources"
        )
    return TemplateRuntime(
        strategy_meta=strategy_meta,
        build_signal_frame_hook=build_signal_frame,
        build_panel_feature_sources_hook=build_panel_feature_sources,
        build_index_timing_signal=build_index_timing_signal,
        build_board_timing_signal=build_board_timing_signal,
    )


__all__ = [
    "MarketFeaturesHook",
    "PanelFeatureSourceHook",
    "PanelSignalAuthorHook",
    "StrategySignalHook",
    "TemplateRuntime",
    "create_template_runtime",
]
