"""Explicit real consumers for single, fixed and daily target-weight isolation."""

from contextlib import ExitStack
from pathlib import Path

import pandas as pd
import pytest

from strategies.isolation.adapter import isolated_descriptor
from strategies.isolation.client import DockerStrategySession

pytestmark = pytest.mark.external_evidence


@pytest.fixture
def image(pytestconfig):
    value = pytestconfig.getoption("--strategy-sandbox-image")
    if not value:
        pytest.skip("requires a built immutable strategy sandbox image")
    return value


def _sample(directory):
    from app.offline_smoke_service import materialize_offline_smoke_data

    materialize_offline_smoke_data(directory)
    path = directory / "prices/300001.SZ.csv"
    prices = pd.read_csv(path).sort_values("trade_date", kind="mergesort")
    prices["amount"] = prices["close"] * prices["volume"]
    prices["net_mf_amount"] = 0.0
    prices["pre_close"] = prices["close"].shift(1).fillna(prices["open"])
    prices["pct_chg"] = (prices["close"] / prices["pre_close"] - 1) * 100
    prices.to_csv(path, index=False)


@pytest.mark.parametrize("mode", ["single", "target_weight_curve", "target_weight_assess"])
def test_real_advanced_mode_uses_the_existing_canonical_runner(image, tmp_path, mode):
    from app.offline_smoke_service import offline_smoke_environment
    from tools.agent_strategy_backtest import run_agent_strategy_backtest
    from web.domains.codex.requests.contract import (
        execution_overrides,
        normalize_request,
        single_template,
        valid_backtest,
    )

    root = Path(__file__).resolve().parents[2]
    values = {"requirement": "Engineering fixture", "start_date": "20250102", "end_date": "20250331"}
    if mode == "single":
        values.update(run_mode="single", single_stock_code="300001.SZ")
        source = (
            single_template()
            .replace("out = df.copy()", 'out = df.sort_values("trade_date", kind="mergesort").copy()')
            .replace("pd.Series(False, index=out.index, dtype=bool)", 'out["close"].gt(out["close"].shift(1))', 1)
            .replace("pd.Series(False, index=out.index, dtype=bool)", 'out["close"].lt(out["close"].shift(1))', 1)
        )
    else:
        values.update(
            portfolio_engine="target_weight", run_mode=mode.rsplit("_", 1)[1], target_exposure=0.3, max_positions=1
        )
        values.update(min_return=0) if mode.endswith("curve") else values.update(min_win_rate=0)
        source = (root / "strategy_library/builtin/target_weight_smoke.py").read_text(encoding="utf-8")
    request = normalize_request(values)
    sample = tmp_path / "sample"
    _sample(sample)
    candidate = tmp_path / "candidate.py"
    candidate.write_text(source, encoding="utf-8", newline="\n")
    with ExitStack() as stack:
        session = stack.enter_context(DockerStrategySession(image=image))
        descriptor = isolated_descriptor(
            source=source, session=session, owner="strategy_library.generated.advanced_fixture", source_path=candidate
        )
        stack.enter_context(offline_smoke_environment(sample))
        result = run_agent_strategy_backtest(
            module_or_path=descriptor.module_path,
            start_time=request["start_date"],
            end_time=request["end_date"],
            output_dir=tmp_path / "result",
            prepared_strategy_descriptor=descriptor,
            extra_overrides=execution_overrides(request),
            min_return=request["min_return"],
            min_win_rate=request["min_win_rate"],
            stock_code_list=["300001.SZ"] if mode == "single" else None,
        )
    assert result["ok"] is True, result.get("reason", result)
    assert valid_backtest(result, request), result


def test_fixed_configuration_never_loads_or_executes_source(tmp_path, monkeypatch):
    from app.offline_smoke_service import offline_smoke_environment
    from web.domains.codex.execution.backtest_worker import run_fixed_configuration
    from web.domains.codex.requests.contract import fixed_candidate, normalize_request, request_execution
    from web.strategies.execution_plan import StrategyExecutionPlan

    request = normalize_request(
        {
            "start_date": "20250102",
            "end_date": "20250331",
            "portfolio_engine": "fixed_rebalance",
            "target_weights": {"300001.SZ": 1.0},
            "min_return": 0,
        }
    )
    sample = tmp_path / "sample"
    _sample(sample)
    candidate = tmp_path / "candidate.py"
    candidate.write_text(fixed_candidate(request)["source"], encoding="utf-8", newline="\n")
    with offline_smoke_environment(sample):
        assert (
            run_fixed_configuration(
                {"request": request, "source_path": str(candidate), "output": str(tmp_path / "result")},
                execution_plan=StrategyExecutionPlan(request_execution(request), isolated=True).to_dict(),
            )
            == 0
        )
    candidate.write_text(
        candidate.read_text(encoding="utf-8") + "\nraise RuntimeError('must never run')\n", encoding="utf-8"
    )
    with pytest.raises(ValueError, match="source_changed"):
        run_fixed_configuration(
            {"request": request, "source_path": str(candidate), "output": str(tmp_path / "tampered")},
            execution_plan=StrategyExecutionPlan(request_execution(request), isolated=True).to_dict(),
        )


def test_custom_daily_decision_cannot_read_feature_worker_history(image, tmp_path):
    from app.offline_smoke_service import offline_smoke_environment
    from tools.agent_strategy_backtest import run_agent_strategy_backtest, target_weight_curve_overrides

    root = Path(__file__).resolve().parents[2]
    source = (root / "strategy_library/builtin/target_weight_smoke.py").read_text(encoding="utf-8")
    source = source.replace('"allocation_method": "equal_weight"', '"allocation_method": "custom"')
    source = source.replace(
        "return FeatureBatch(columns=",
        "self.cached_future_close = float(close[-1])\n        return FeatureBatch(columns=",
    )
    source += """
def build_target_weights(self, context):
    assert not hasattr(self, "cached_future_close")
    frame = context.market_slice
    assert not (frame["trade_date"] > context.trade_date).any()
    assert not hasattr(context, "broker") and not hasattr(context, "quote_store")
    self.decisions = getattr(self, "decisions", 0) + 1
    if self.decisions == 1:
        assert not context.positions and context.cash == context.equity
        return {"300001.SZ": min(0.3, context.policy.max_single_weight)}
    if self.decisions == 2:
        assert context.positions["300001.SZ"] > 0
        assert context.sellable_quantities["300001.SZ"] == 0
        return None
    if self.decisions == 3:
        assert context.sellable_quantities["300001.SZ"] > 0
        return {}
    return None
Strategy.build_target_weights = build_target_weights
"""
    sample = tmp_path / "sample"
    _sample(sample)
    candidate = tmp_path / "candidate.py"
    candidate.write_text(source, encoding="utf-8", newline="\n")
    with (
        DockerStrategySession(image=image) as features,
        DockerStrategySession(image=image) as decisions,
        offline_smoke_environment(sample),
    ):
        descriptor = isolated_descriptor(
            source=source,
            session=features,
            decision_session=decisions,
            owner="strategy_library.generated.daily_account_fixture",
            source_path=candidate,
        )
        result = run_agent_strategy_backtest(
            module_or_path=descriptor.module_path,
            start_time="20250102",
            end_time="20250331",
            output_dir=tmp_path / "result",
            prepared_strategy_descriptor=descriptor,
            extra_overrides=target_weight_curve_overrides(),
            min_return=0,
        )
        assert decisions.transport_metrics["calls"] > 3
    assert result["ok"] is True, result.get("reason", result)
