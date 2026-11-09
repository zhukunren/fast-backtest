from __future__ import annotations

import re
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from strategies.api import FeatureBatch, PanelView, compute_feature_batch
from strategies.spec import get_strategy_spec
from strategies.templates import capability_showcase, factor_template, iterative_template, template
from strategies.templates.examples import mean_reversion_example, minimal_momentum, moneyflow_example
from tests_support.panel_native_fixtures import run_panel_strategy

pytestmark = pytest.mark.unit

KEY_AND_OHLCV = ("trade_date", "stock_code", "open", "high", "low", "close", "volume")


def _same_date_test_formula(panel, rows):
    values = panel.column("close")[rows]
    weights = panel.column("volume")[rows]
    return values - np.average(values, weights=weights)


def _custom_cross_section_strategy(entry):
    class CustomCrossSectionStrategy(iterative_template.Strategy):
        STRATEGY_META = {**iterative_template.STRATEGY_META, "feature_scope": "cross_section"}

        def compute_features(self, panel):
            eligible = panel.universe_eligible

            def build(frame):
                out = frame.loc[:, ["trade_date", "stock_code"]].copy()
                sample = pd.Series(True if eligible is None else eligible, index=frame.index)
                weights = frame["volume"].where(sample)
                weighted = (frame["close"] * weights).groupby(frame["trade_date"], sort=False).transform("sum")
                total = weights.groupby(frame["trade_date"], sort=False).transform("sum")
                out["custom_feature"] = (frame["close"] - weighted / total.where(total > 0)).where(sample)
                return out

            return compute_feature_batch(panel, build, strategy_meta=self.STRATEGY_META)

    if entry == "array":
        # Execute the published wiring shape with a test-only formula, so the
        # documentation's API, masking and row placement are exercised directly.
        guide = (Path(__file__).resolve().parents[1] / "strategies/templates/reference/cross_section.md").read_text(
            encoding="utf-8"
        )
        snippets = re.findall(r"```python\n(.*?)```", guide, flags=re.DOTALL)
        source = next(code for code in snippets if code.startswith("def compute_features("))
        namespace = {
            "np": np,
            "PanelView": PanelView,
            "FeatureBatch": FeatureBatch,
            "custom_same_date_formula": _same_date_test_formula,
        }
        exec(compile(source, "documented_custom_cross_section.py", "exec"), namespace)
        CustomCrossSectionStrategy.compute_features = namespace["compute_features"]
    return CustomCrossSectionStrategy()


def _panel(*, rows: int = 140) -> pd.DataFrame:
    frames: list[pd.DataFrame] = []
    for stock_code, scale in (("300001.SZ", 1.0), ("600001.SH", 1.4)):
        step = np.arange(rows, dtype="float64")
        close = scale * (10.0 + step * 0.06 + np.sin(step / 5.0) * 0.1)
        open_ = close * (1.0 - 0.003 * np.cos(step / 4.0))
        frames.append(
            pd.DataFrame(
                {
                    "trade_date": pd.bdate_range("2024-01-02", periods=rows),
                    "stock_code": stock_code,
                    "open": open_,
                    "high": np.maximum(open_, close) * 1.02,
                    "low": np.minimum(open_, close) * 0.98,
                    "close": close,
                    "volume": 1_000_000.0 + (step % 13) * 10_000.0,
                }
            )
        )
    return pd.concat(frames, ignore_index=True)


def _canonical(frame: pd.DataFrame) -> pd.DataFrame:
    return frame.sort_values(["stock_code", "trade_date"], kind="mergesort").reset_index(drop=True)


@pytest.mark.parametrize("module", [template, iterative_template, factor_template])
def test_templates_expose_panel_only_strategy_contract(module) -> None:
    strategy = module.Strategy()

    assert module.STRATEGY_META["execution_mode"] == "panel"
    assert module.STRATEGY_META["strategy_contract_version"] == "2.0"
    assert callable(strategy.compute_features)
    assert callable(strategy.compute_signals)
    assert not hasattr(strategy, "trade_function")
    assert not hasattr(strategy, "build_market_features")


@pytest.mark.parametrize("module", [template, iterative_template])
def test_standard_templates_preserve_panel_and_emit_standard_signals(module) -> None:
    source = _panel().sample(frac=1.0, random_state=20260805).reset_index(drop=True)
    expected = _canonical(source)

    run = run_panel_strategy(module.Strategy(), source, spec=get_strategy_spec(module=module))
    features = run.feature_frame()
    signals = run.signal_frame()

    pd.testing.assert_frame_equal(features.loc[:, KEY_AND_OHLCV], expected.loc[:, KEY_AND_OHLCV], check_exact=True)
    pd.testing.assert_frame_equal(signals.loc[:, KEY_AND_OHLCV], expected.loc[:, KEY_AND_OHLCV], check_exact=True)
    assert {"buy_signal_raw", "sell_signal_raw", "direction"} <= set(signals)
    assert signals["buy_signal_raw"].dtype == bool
    assert signals["sell_signal_raw"].dtype == bool


@pytest.mark.parametrize("reverse_history", [False, True])
def test_default_template_does_not_choose_a_formula_or_market_gate(reverse_history) -> None:
    source = _panel()
    if reverse_history:
        columns = ["open", "high", "low", "close", "volume"]
        source[columns] = source.groupby("stock_code", sort=False)[columns].transform(
            lambda values: values.iloc[::-1].to_numpy()
        )
    run = run_panel_strategy(iterative_template.Strategy(), source, spec=get_strategy_spec(module=iterative_template))
    signals = run.signal_frame()
    assert not run.buy_raw.any()
    assert not run.sell_raw.any()
    assert (signals["candidate_priority"] == 0.0).all()
    assert set(signals) - set(source) == {"candidate_priority", "buy_signal_raw", "sell_signal_raw", "direction"}


def test_factor_template_features_are_group_isolated_and_prefix_causal() -> None:
    panel = _panel(rows=300)
    spec = get_strategy_spec(module=factor_template)
    full = run_panel_strategy(factor_template.Strategy(), panel, spec=spec).feature_frame()

    first_rows = full.groupby("stock_code", sort=False).head(1)
    assert first_rows["factor_value"].isna().all()

    prefix_dates = sorted(panel["trade_date"].unique())[:200]
    prefix_panel = panel.loc[panel["trade_date"].isin(prefix_dates)].copy()
    prefix = run_panel_strategy(factor_template.Strategy(), prefix_panel, spec=spec).feature_frame()
    full_prefix = full.loc[full["trade_date"].isin(prefix_dates)].reset_index(drop=True)

    pd.testing.assert_frame_equal(
        prefix.loc[:, ["trade_date", "stock_code", "factor_value"]],
        full_prefix.loc[:, ["trade_date", "stock_code", "factor_value"]],
    )


@pytest.mark.parametrize("entry", ["dataframe", "array"])
@pytest.mark.parametrize("masked", [False, True])
def test_custom_cross_section_without_builtin_specs_preserves_causal_panel(entry, masked) -> None:
    strategy = _custom_cross_section_strategy(entry)
    spec = get_strategy_spec(module=strategy)
    assert spec.feature_scope == "cross_section"
    assert not strategy.STRATEGY_META.get("cross_section_specs")
    source = _panel(rows=6)
    source.loc[source["stock_code"].eq("600001.SH"), "volume"] *= 3
    dates = sorted(source["trade_date"].unique())
    if masked:
        source["__universe_eligible"] = ~(
            (source["trade_date"].eq(dates[1]) & source["stock_code"].eq("600001.SH"))
            | source["trade_date"].eq(dates[2])
        )
    original = source.copy(deep=True)
    full = run_panel_strategy(strategy, source, spec=spec).signal_frame()
    pd.testing.assert_frame_equal(source, original, check_exact=True)
    pd.testing.assert_frame_equal(full.loc[:, source.columns], _canonical(source), check_exact=True)
    np.testing.assert_allclose(full.loc[full["trade_date"].eq(dates[0]), "custom_feature"], [-3.0, 1.0])
    if masked:
        assert full.loc[~full["__universe_eligible"], "custom_feature"].isna().all()
        only_first = full["trade_date"].eq(dates[1]) & full["__universe_eligible"]
        np.testing.assert_allclose(full.loc[only_first, "custom_feature"], 0.0, atol=1e-12)
    prefix = source.loc[source["trade_date"].isin(dates[:3])].copy()
    expected_prefix = full.loc[full["trade_date"].isin(dates[:3])].reset_index(drop=True)
    pd.testing.assert_frame_equal(run_panel_strategy(strategy, prefix, spec=spec).signal_frame(), expected_prefix)
    shuffled = source.sample(frac=1, random_state=20261028).reset_index(drop=True)
    pd.testing.assert_frame_equal(run_panel_strategy(strategy, shuffled, spec=spec).signal_frame(), full)


@pytest.mark.parametrize(
    ("module", "prepared"),
    [
        (minimal_momentum, {"ma20": 11.0, "ma60": 10.0, "mom_20": 0.1, "vol_ratio": 2.0}),
        (mean_reversion_example, {"ma20": 10.0, "ma60": 10.0, "ret_5": -0.04, "discount_to_ma20": -0.08}),
        (moneyflow_example, {"ma20": 1.0, "ret_5": 0.05, "net_mf_rate_ma5": 1.0, "net_mf_amount_ma5": 50.0}),
    ],
)
def test_reference_signals_consume_prepared_features_without_recomputing(module, prepared) -> None:
    source = _canonical(_panel(rows=80)).assign(amount=10_000.0, net_mf_amount=50.0)
    source.index = pd.RangeIndex(100, 100 + len(source))
    original = source.copy(deep=True)
    features = module._compute_panel_features(source)
    pd.testing.assert_frame_equal(features.loc[:, source.columns], original, check_exact=True)
    assert "score" not in features
    for name, value in prepared.items():
        features[name] = value
    feature_snapshot = features.copy(deep=True)
    buy, sell, result = module._compute_panel_signals(features)
    assert buy.all()
    assert buy.index.equals(source.index)
    assert sell.index.equals(source.index)
    pd.testing.assert_frame_equal(features, feature_snapshot, check_exact=True)
    pd.testing.assert_frame_equal(result.loc[:, features.columns], feature_snapshot, check_exact=True)
    pd.testing.assert_frame_equal(source, original, check_exact=True)
    assert np.isfinite(result["score"]).all()


@pytest.mark.parametrize("column", ["amount", "net_mf_amount"])
@pytest.mark.parametrize("missing", [np.nan, np.inf, pd.NA])
def test_moneyflow_preserves_optional_inputs_and_excludes_incomplete_windows(column, missing) -> None:
    source = _canonical(_panel(rows=80)).assign(amount=10_000.0, net_mf_amount=50.0)
    if missing is pd.NA:
        source[column] = source[column].astype("Float64")
    source.loc[40, column] = missing
    original = source.copy(deep=True)
    direct_features = moneyflow_example._compute_panel_features(source)
    pd.testing.assert_frame_equal(direct_features.loc[:, source.columns], original, check_exact=True)
    run = run_panel_strategy(moneyflow_example.Strategy(), source, spec=get_strategy_spec(module=moneyflow_example))
    features = run.feature_frame()
    signals = run.signal_frame()
    pd.testing.assert_frame_equal(source, original, check_exact=True)
    # The framework normalizes nullable numeric dtypes before invoking the hooks.
    sealed_source = run.panel.quote_store().to_frame(columns=tuple(source.columns))
    pd.testing.assert_frame_equal(features.loc[:, source.columns], sealed_source, check_exact=True)
    assert features.loc[40:44, "net_mf_rate_ma5"].isna().all()
    assert not signals.loc[40:44, "buy_signal_raw"].any()
    assert signals.loc[39, "buy_signal_raw"]
    assert signals.loc[45, "buy_signal_raw"]
    assert signals.loc[120:124, "buy_signal_raw"].all()


def test_default_template_requires_no_optional_timing_hooks_or_empty_limits() -> None:
    from strategies.descriptor import LoadedStrategyDescriptor

    strategy = iterative_template.Strategy()
    descriptor = LoadedStrategyDescriptor.build(
        module_path=iterative_template.__name__, strategy=strategy, module=iterative_template
    )
    assert descriptor.requirements.ready
    assert not hasattr(strategy, "build_time_ok")
    assert not hasattr(strategy, "build_board_time_ok")
    assert "STRATEGY_LIMITS" not in iterative_template.__dict__
    assert strategy.STRATEGY_LIMITS == {}


@pytest.mark.parametrize("module", [iterative_template, capability_showcase])
@pytest.mark.parametrize("copy_on_write", [False, True])
def test_authoring_hooks_share_readonly_inputs_without_copying_wide_panel(module, copy_on_write):
    from strategies.api import PANEL_SORTED_ATTR

    frame = _canonical(_panel())
    frame["amount"] = frame["close"] * frame["volume"]
    frame["pct_chg"] = frame.groupby("stock_code", sort=False)["close"].pct_change().fillna(0) * 100
    # Extra loaded columns must not be replicated by every author hook.
    frame = pd.concat([frame, pd.DataFrame({f"unused_{i}": frame["close"] for i in range(32)})], axis=1)
    frame.index = pd.RangeIndex(100, 100 + len(frame))
    frame.attrs[PANEL_SORTED_ATTR] = True
    original = frame.copy(deep=True)
    with pd.option_context("mode.copy_on_write", copy_on_write):
        features = module._compute_panel_features(frame)
        assert not (set(KEY_AND_OHLCV[2:]) & set(features))
        pd.testing.assert_index_equal(features.index, frame.index)
        if module is capability_showcase:
            # Obtain framework-injected ranks and aggregates through the real adapter.
            source = (
                run_panel_strategy(module.Strategy(), frame, spec=get_strategy_spec(module=module))
                .signal_frame()
                .drop(columns=["showcase_score", "buy_signal_raw", "sell_signal_raw", "direction"])
            )
        else:
            source = frame
        source.index = pd.RangeIndex(100, 100 + len(source))
        before = source.copy(deep=True)
        buy, sell, output = module._compute_panel_signals(source)
        pd.testing.assert_index_equal(buy.index, source.index)
        pd.testing.assert_index_equal(sell.index, source.index)
        for name in KEY_AND_OHLCV[2:]:
            assert np.shares_memory(output[name].to_numpy(copy=False), source[name].to_numpy(copy=False))
        pd.testing.assert_frame_equal(source, before, check_exact=True)
    pd.testing.assert_frame_equal(frame, original, check_exact=True)
