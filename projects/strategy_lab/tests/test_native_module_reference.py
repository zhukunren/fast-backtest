"""Verify the proposal with native compilation and independent financial oracles."""

from __future__ import annotations

import copy
import itertools
import json
import logging
from pathlib import Path
from types import ModuleType, SimpleNamespace

import numpy as np
import pandas as pd
import pytest
from strategies.api import (
    BaseStrategy,
    FeatureBatch,
    LoadedStrategyDescriptor,
    RuntimeEnvironment,
    SignalBatch,
    preflight_strategy_requirements,
)

PROPOSAL = Path(__file__).resolve().parents[1] / "proposals" / "native_module"


def load_module(name):
    path = PROPOSAL / f"{name}.py"
    module = ModuleType(f"native_proposal_{name}")
    module.__file__ = str(path)
    exec(compile(path.read_text(encoding="utf-8"), str(path), "exec"), module.__dict__)
    return module


def descriptor(module, strategy):
    return LoadedStrategyDescriptor.build(module_path=str(module.__file__), strategy=strategy, module=module)


def preflight(loaded, engine="legacy"):
    from backtest.engines.contracts import resolve_execution

    return preflight_strategy_requirements(
        spec=loaded.spec,
        strategy=loaded.strategy,
        advanced_spec=loaded.advanced,
        runtime=RuntimeEnvironment.standard_v1(
            panel_source="parquet",
            portfolio_engine=engine,
            run_mode="curve",
            execution=resolve_execution(engine, "curve"),
        ),
    )


def sample_frame():
    rows = []
    for stock, base in (("000001.SZ", 10.0), ("000002.SZ", 100.0)):
        for day, date in enumerate(pd.bdate_range("2025-01-02", periods=12)):
            close = base + day * (0.5 if day < 7 else -0.2)
            rows.append(
                {
                    "stock_code": stock,
                    "trade_date": date,
                    "open": close - 0.1,
                    "high": close + 0.3,
                    "low": close - 0.3,
                    "close": close,
                    "volume": 100 + day * 10,
                }
            )
    return pd.DataFrame(rows).sample(frac=1, random_state=31).reset_index(drop=True)


def readonly_view(frame):
    columns = {name: frame[name].to_numpy(copy=True) for name in frame.columns}
    for values in columns.values():
        values.setflags(write=False)
    ids = pd.factorize(frame["stock_code"], sort=True)[0]
    return SimpleNamespace(row_count=len(frame), stock_id_by_row=ids, column=columns.__getitem__)


def independent_features(frame, *, window, periods):
    """Scalar window oracle, independent of the reference's grouped pandas helpers."""
    outputs = {
        name: np.full(len(frame), np.nan)
        for name in ("momentum", "trend_deviation", "volume_relative", "range_position")
    }
    for stock in sorted(frame["stock_code"].unique(), key=str.casefold):
        positions = frame.index[frame["stock_code"].eq(stock)]
        positions = sorted(positions, key=lambda pos: frame.loc[pos, "trade_date"])
        for offset, pos in enumerate(positions):
            if offset >= periods:
                previous = frame.loc[positions[offset - periods], "close"]
                if np.isfinite(previous) and previous != 0:
                    outputs["momentum"][pos] = frame.loc[pos, "close"] / previous - 1.0
            if offset + 1 < window:
                continue
            history = frame.loc[positions[offset + 1 - window : offset + 1]]
            for field, output in (("close", "trend_deviation"), ("volume", "volume_relative")):
                values = history[field].to_numpy(dtype=float)
                if np.isfinite(values).all() and values.mean() != 0:
                    outputs[output][pos] = frame.loc[pos, field] / values.mean() - (field == "close")
            lows, highs = history["low"].to_numpy(), history["high"].to_numpy()
            if np.isfinite(lows).all() and np.isfinite(highs).all() and highs.max() != lows.min():
                outputs["range_position"][pos] = (frame.loc[pos, "close"] - lows.min()) / (highs.max() - lows.min())
    return outputs


def test_neutral_module_rejects_unfinished_authoring():
    module = load_module("module_template")
    with pytest.raises(ValueError, match="Finish and verify"):
        module.Strategy()
    with pytest.raises(ValueError, match="unfinished"):
        module.build_strategy({}, {})


def test_every_reference_selection_compiles_or_rejects_missing_dependencies():
    from strategies.code_security import validate_strategy_code_security
    from strategies.static_check import check_strategy_source

    module = load_module("reference_module")
    source = Path(module.__file__).read_text(encoding="utf-8")
    validate_strategy_code_security(source)
    report = check_strategy_source(source, path=str(module.__file__))
    assert report["ok"], report["issues"]
    names = list(module.MODULE_SPEC["choices"])
    accepted, rejected = 0, 0
    for values in itertools.product(*(module.MODULE_SPEC["choices"][name] for name in names)):
        selection = dict(zip(names, values, strict=True))
        if selection["entry"] not in selection["features"]:
            with pytest.raises(ValueError, match="dependencies"):
                module.build_strategy(selection, {})
            rejected += 1
            continue
        loaded = descriptor(module, module.build_strategy(selection, {}))
        assert preflight(loaded).ready
        assert bool(loaded.advanced.cross_section_specs) == (selection["ranking"] == "percentile")
        assert loaded.risk_control.enable_dd == (selection["risk"] == "drawdown")
        accepted += 1
    assert (accepted, rejected) == (24, 24)
    # The statically readable default class has the same effective native metadata.
    default = descriptor(module, module.Strategy())
    assembled = descriptor(module, module.build_strategy(module.DEFAULT_SELECTION, {}))
    assert default.advanced.cross_section_specs == assembled.advanced.cross_section_specs
    assert default.risk_control == assembled.risk_control


def test_factory_validates_parameters_and_copies_caller_state():
    module = load_module("reference_module")
    selection = copy.deepcopy(module.DEFAULT_SELECTION)
    first = module.build_strategy(selection, {"window": 4})
    selection["features"].append("range")
    assert first.selection["features"] == ("momentum", "trend")
    with pytest.raises(TypeError):
        first.parameters["window"] = 99
    with pytest.raises(ValueError, match="dimensions"):
        module.build_strategy({}, {})
    with pytest.raises(ValueError, match="unknown composition"):
        module.build_strategy({**module.DEFAULT_SELECTION, "entry": "missing"}, {})
    for parameters in ({"unknown": 1}, {"window": True}, {"window": 0}, {"momentum_exit": float("nan")}):
        with pytest.raises(ValueError):
            module.build_strategy(module.DEFAULT_SELECTION, parameters)
    second = module.build_strategy(module.DEFAULT_SELECTION, {"window": 5})
    assert descriptor(module, first).plan.plan_hash != descriptor(module, second).plan.plan_hash
    alternative = module.build_strategy({**module.DEFAULT_SELECTION, "ranking": "momentum"}, {"window": 4})
    assert descriptor(module, first).plan.plan_hash != descriptor(module, alternative).plan.plan_hash
    description = module.describe_selection(module.DEFAULT_SELECTION, dict(first.parameters))
    assert "entry_trend" in description["effective_functions"]
    module.MODULE_SPEC["authoring_status"] = "draft"
    with pytest.raises(ValueError, match="unfinished"):
        module.build_strategy(module.DEFAULT_SELECTION, {})
    with pytest.raises(ValueError, match="Finish and verify"):
        module.Strategy()


@pytest.mark.parametrize("entry", ["trend", "liquidity", "range"])
def test_features_match_scalar_oracle_and_preserve_prefix_and_input(entry):
    module = load_module("reference_module")
    selection = {"features": ["momentum", entry], "entry": entry, "ranking": "momentum", "risk": "none"}
    strategy = module.build_strategy(selection, {"window": 4, "return_period": 2})
    frame = sample_frame()
    # Exercise undefined denominators and missing history without inventing valid zero features.
    frame.loc[frame["stock_code"].eq("000001.SZ") & frame["trade_date"].le(pd.Timestamp("2025-01-07")), "volume"] = 0
    frame.loc[frame["stock_code"].eq("000002.SZ") & frame["trade_date"].eq(pd.Timestamp("2025-01-03")), "close"] = (
        np.nan
    )
    original = frame.copy(deep=True)
    view = readonly_view(frame)
    batch = strategy.compute_features(view)
    expected = independent_features(frame, window=4, periods=2)
    for name, values in batch.columns.items():
        np.testing.assert_allclose(values, expected[name], rtol=1e-14, atol=0, equal_nan=True)
        assert not any(np.shares_memory(values, view.column(field)) for field in frame.columns)
    pd.testing.assert_frame_equal(frame, original)
    mask = frame["trade_date"].le(pd.Timestamp("2025-01-10"))
    prefix = strategy.compute_features(readonly_view(frame.loc[mask].reset_index(drop=True)))
    for name in batch.columns:
        np.testing.assert_array_equal(prefix.columns[name], batch.columns[name][mask])
    prepared_columns = {**{name: view.column(name) for name in frame.columns}, **batch.columns}
    signals = strategy.compute_signals(SimpleNamespace(column=prepared_columns.__getitem__))
    assert signals.buy_raw.dtype == signals.sell_raw.dtype == np.dtype(bool)
    assert np.isfinite(signals.columns["score"]).all()
    for values in signals.columns.values():
        assert not any(np.shares_memory(values, feature) for feature in prepared_columns.values())
    assert not signals.buy_raw[~np.isfinite(batch.columns["momentum"])].any()


@pytest.mark.parametrize("engine", ["legacy", "slot", "slot_broker", "broker"])
def test_assembled_native_strategy_matches_independent_full_backtest(tmp_path, monkeypatch, engine):
    from backtest.context import RunControl, prepare_backtest
    from backtest.orchestration import run_prepared_backtest
    from config.app_config import config_cache_scope
    from core.contracts.execution import get_execution_policy
    from tools._support.performance.rewrite_acceptance_projection import financial_digest_from_result

    from strategy_lab.cli import fixture
    from strategy_lab.engine import load_profile

    monkeypatch.setenv("LOCAL_DATA_DIR", str(tmp_path))
    monkeypatch.delenv("SAMPLE_DATA_DIR", raising=False)
    module = load_module("reference_module")
    strategy = module.build_strategy(
        {**module.DEFAULT_SELECTION, "risk": "drawdown"}, {"window": 4, "return_period": 2}
    )
    profile_path = Path(fixture(tmp_path / "data")["profile"])
    profile = json.loads(profile_path.read_text(encoding="utf-8"))
    profile["config_overrides"]["portfolio.engine"] = engine
    profile_path.write_text(json.dumps(profile), encoding="utf-8")
    cfg, _ = load_profile(profile_path, output_root=tmp_path / "runtime")

    class Oracle(BaseStrategy):
        STRATEGY_META = copy.deepcopy(strategy.STRATEGY_META)

        def compute_features(self, panel):
            frame = pd.DataFrame({name: panel.column(name) for name in module.BASE_META["required_fields"]})
            values = independent_features(frame, window=4, periods=2)
            return FeatureBatch(columns={name: values[name] for name in ("momentum", "trend_deviation")})

        def compute_signals(self, panel):
            momentum, trend, score = (panel.column(name) for name in ("momentum", "trend_deviation", "momentum_pct"))
            return SignalBatch(
                buy_raw=np.isfinite(trend) & np.isfinite(momentum) & np.isfinite(score) & (trend > 0) & (momentum > 0),
                sell_raw=np.isfinite(momentum) & (momentum < -0.02),
                columns={"score": np.where(np.isfinite(score), score, 0.0)},
            )

    results = []
    for instance in (strategy, Oracle()):
        loaded = descriptor(module, instance)
        requirements = preflight(loaded, engine)
        with config_cache_scope(cfg):
            prepared = prepare_backtest(
                cfg=cfg,
                spec=loaded.spec,
                risk_cfg=loaded.risk_control,
                execution_policy=get_execution_policy(cfg),
                artifact_policy="none",
                strategy=instance,
                strategy_descriptor=loaded,
                requirements=requirements,
            )
            results.append(
                run_prepared_backtest(
                    prepared, control=RunControl(), logger=logging.getLogger(__name__), run_id="native_reference"
                )
            )
    assert results[0].payload.metrics is not None
    assert financial_digest_from_result(results[0])[0] == financial_digest_from_result(results[1])[0]
