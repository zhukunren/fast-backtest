from __future__ import annotations

import logging
import sys
import time
from pathlib import Path
from types import SimpleNamespace

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.runtime import RuntimeContext
from app.backtest_session_service import run_backtest_session
from app.v2_request_mapper import (
    RootLegacySelectionIntentAdapter,
    build_v2_root_signal_frame_result,
    _resolve_v2_price_read_window,
    build_v2_runtime_request,
    load_v2_price_frame_result,
    prepare_v2_price_frame,
    resolve_v2_trade_dates,
    resolve_v2_runner_mode,
    resolve_v2_universe,
    run_v2_session,
)
from config import apply_config_overrides, get_config
from core.execution_policy import get_execution_policy
from core.exceptions import ConfigurationError, PriceDataError
from core.runtime_cache import RuntimeCache
from core.runtime_reset import reset_runtime_state
from core.strategy_spec import get_strategy_risk_config, get_strategy_spec
from strategies import load_strategy
from tests_support.offline_smoke_support import prepare_sample_data, with_test_env
from tests_support.v2_runtime_smoke import (
    OFFLINE_SMOKE_STOCK_CODE,
    load_offline_runtime_cfg,
    load_offline_runtime_default_cfg,
    offline_runtime_env,
    offline_runtime_default_env,
)


pytestmark = pytest.mark.integration


class _IntentSide:
    def __init__(self, value: str) -> None:
        self.value = value


class _Intent:
    def __init__(self, trade_date: str, stock_code: str, side: str) -> None:
        self.trade_date = trade_date
        self.symbol = stock_code
        self.side = _IntentSide(side)


class _BaseIntentStrategy:
    shift_t1_sell = True

    def generate_intents(self, *, run_spec, market_data):
        return (
            _Intent("2025-04-10", "301156.SZ", "long"),
            _Intent("2025-04-11", "301156.SZ", "exit_long"),
            _Intent("2025-04-12", "300765.SZ", "long"),
            _Intent("2025-04-13", "300765.SZ", "exit_long"),
            _Intent("2025-04-14", "688056.SH", "exit_long"),
        )


class _OrderSide:
    value = "buy"


class _OrderType:
    value = "market"


class _TimeInForce:
    value = "day"


class _ProjectedOrder:
    order_id = "order-1"
    trade_date = "2025-04-23"
    symbol = "688056.SH"
    side = _OrderSide()
    quantity = 28100
    metadata = {
        "price_proxy": 35.52,
        "sizing_cash_date": "2025-04-24",
        "sizing_settled_cash_before": 1_000_000.0,
        "sizing_pending_proceeds_before": 0.0,
        "sizing_margin_headroom_before": 50_000.0,
        "sizing_margin_debt_before": 0.0,
        "sizing_buying_power_before": 1_000_000.0,
        "sizing_settled_cash_after": 590.30,
        "sizing_pending_proceeds_after": 0.0,
        "sizing_margin_headroom_after": 49_000.0,
        "sizing_margin_debt_after": 1_000.0,
        "sizing_buying_power_after": 590.30,
    }
    order_type = _OrderType()
    tif = _TimeInForce()
    reason = "top_n_entry"


class _ProjectedFill:
    order_id = "order-1"
    quantity = 1200


class _ProjectedRichFill:
    fill_id = "fill-1"
    order_id = "order-1"
    trade_date = "2025-04-28"
    symbol = "688179.SH"
    side = _OrderSide()
    quantity = 72300
    price = 13.45
    gross_amount = 972435.0
    fees = 100.0
    taxes = 0.0
    slippage = 50.0
    total_cost = 150.0
    metadata = {
        "requested_quantity": 74200,
        "unfilled_quantity": 1900,
        "partial_fill": True,
        "available_cash_before": 1089.36,
        "settled_cash_before": 1089.36,
        "pending_proceeds_before": 972680.26,
        "buying_power_before": 973769.62,
        "settled_cash_after": 556.53,
        "pending_proceeds_after": 0.0,
        "buying_power_after": 556.53,
        "position_quantity_before": 0.0,
        "position_quantity_after": 72300.0,
    }


class _ProjectedRejection:
    order_id = "order-1"


class _ProjectedRichRejection:
    rejection_id = "rejection-1"
    order_id = "order-1"
    trade_date = "2025-04-25"
    symbol = "688179.SH"
    side = _OrderSide()
    stage = "execution"
    reason_code = "partial_fill_cash_limit"
    requested_quantity = 74200
    message = "cash capped"
    metadata = {
        "filled_quantity": 72300,
        "unfilled_quantity": 1900,
        "next_bar_trade_date": "2025-04-28",
        "max_cash_qty": 72300,
        "max_position_qty": 74200,
        "max_maintenance_qty": 74200,
        "available_cash_before": 123.0,
        "settled_cash_before": 123.0,
        "pending_proceeds_before": 456.0,
        "buying_power_before": 579.0,
        "maintenance_margin_requirement_before": 0.0,
    }


def _build_offline_ctx(cfg) -> RuntimeContext:
    output_root = Path("output")
    return RuntimeContext(
        cfg=cfg,
        start_ts=time.time(),
        run_id="v2_mapper_test",
        runtime_cache=RuntimeCache(),
        output_root=output_root,
        run_meta_dir=output_root / "run_meta",
        tag_log_path=output_root / "logs" / "v2_mapper_test.log",
        logger=logging.getLogger("test_v2_request_mapper"),
        raw_print=lambda *args, **kwargs: None,
        warn_collector=SimpleNamespace(emit_summary=lambda raw_print: None),
    )


def test_root_legacy_selection_adapter_filters_entries_and_keeps_selected_exits() -> None:
    adapter = RootLegacySelectionIntentAdapter(
        base_strategy=_BaseIntentStrategy(),
        selected_entry_keys=frozenset({("2025-04-12", "300765.SZ")}),
    )

    selected = adapter.generate_intents(run_spec=object(), market_data=object())

    assert adapter.shift_t1_sell is True
    assert [(item.trade_date, item.symbol, item.side.value) for item in selected] == [
        ("2025-04-12", "300765.SZ", "long"),
        ("2025-04-13", "300765.SZ", "exit_long"),
    ]


def test_orders_frame_marks_partial_fill_with_rejected_remainder() -> None:
    from app.v2_request_mapper import _orders_to_frame

    frame = _orders_to_frame(
        (_ProjectedOrder(),),
        fills=(_ProjectedFill(),),
        rejections=(_ProjectedRejection(),),
    )

    assert frame.loc[0, "status"] == "partial_filled_rejected"
    assert frame.loc[0, "filled_qty"] == 1200


def test_rejections_frame_projects_cash_position_guard_metadata() -> None:
    from app.v2_request_mapper import _rejections_to_frame

    frame = _rejections_to_frame((_ProjectedRichRejection(),))

    row = frame.iloc[0]
    assert row["reason_code"] == "partial_fill_cash_limit"
    assert row["filled_quantity"] == 72300
    assert row["remaining_quantity"] == 1900
    assert row["max_cash_qty"] == 72300
    assert row["max_position_qty"] == 74200
    assert row["available_cash_before"] == 123.0
    assert row["buying_power_before"] == 579.0


def test_fills_frame_projects_cashflow_transition_metadata() -> None:
    from app.v2_request_mapper import _fills_to_frame

    frame = _fills_to_frame((_ProjectedRichFill(),))

    row = frame.iloc[0]
    assert row["requested_quantity"] == 74200
    assert row["unfilled_quantity"] == 1900
    assert bool(row["partial_fill"]) is True
    assert row["settled_cash_before"] == 1089.36
    assert row["pending_proceeds_before"] == 972680.26
    assert row["buying_power_before"] == 973769.62
    assert row["settled_cash_after"] == 556.53
    assert row["position_quantity_after"] == 72300.0


def test_daily_state_frame_carries_positions_across_no_fill_days() -> None:
    from app.v2_request_mapper import _daily_state_to_frame

    def snapshot(trade_date: str, *, cash: float, market_value_long: float, pending: float = 0.0) -> SimpleNamespace:
        equity = cash + market_value_long + pending
        return SimpleNamespace(
            trade_date=trade_date,
            cash=cash,
            available_cash=cash,
            blocked_cash=0.0,
            pending_proceeds=pending,
            buying_power=cash + pending,
            market_value_long=market_value_long,
            market_value_short=0.0,
            position_value=market_value_long,
            gross_exposure=market_value_long,
            net_exposure=market_value_long,
            equity=equity,
        )

    ledger = (
        snapshot("2025-01-02", cash=900.0, market_value_long=100.0),
        snapshot("2025-01-03", cash=900.0, market_value_long=110.0),
        snapshot("2025-01-04", cash=1010.0, market_value_long=0.0),
    )
    fills = (
        SimpleNamespace(
            fill_id="fill-1",
            trade_date="2025-01-02",
            symbol="AAA.SZ",
            side=SimpleNamespace(value="buy"),
            quantity=100,
        ),
        SimpleNamespace(
            fill_id="fill-2",
            trade_date="2025-01-04",
            symbol="AAA.SZ",
            side=SimpleNamespace(value="sell"),
            quantity=100,
        ),
    )

    frame = _daily_state_to_frame(ledger=ledger, fills=fills, initial_cash=1000.0)

    assert frame["active_position_count"].tolist() == [1, 1, 0]
    assert frame["active_symbols"].tolist() == ["AAA.SZ", "AAA.SZ", ""]
    assert frame["buying_power"].tolist() == [900.0, 900.0, 1010.0]


def test_orders_frame_projects_sizing_cash_state_metadata() -> None:
    from app.v2_request_mapper import _orders_to_frame

    frame = _orders_to_frame((_ProjectedOrder(),))

    row = frame.iloc[0]
    assert row["sizing_cash_date"] == "2025-04-24"
    assert row["sizing_settled_cash_before"] == 1_000_000.0
    assert row["sizing_margin_headroom_before"] == 50_000.0
    assert row["sizing_margin_debt_before"] == 0.0
    assert row["sizing_buying_power_before"] == 1_000_000.0
    assert row["sizing_settled_cash_after"] == 590.30
    assert row["sizing_margin_headroom_after"] == 49_000.0
    assert row["sizing_margin_debt_after"] == 1_000.0
    assert row["sizing_buying_power_after"] == 590.30


def _load_offline_runtime(sample_dir: Path):
    with offline_runtime_env(sample_dir, engine="v2"):
        cfg = load_offline_runtime_cfg(sample_dir, engine="v2")
        reset_runtime_state(clear_strategy_cache=True)
        strategy = load_strategy(cfg.strategy.module)
        spec = get_strategy_spec(module=strategy)
        execution_policy = get_execution_policy(cfg)
        risk_cfg = get_strategy_risk_config(module=strategy)
        yield cfg, strategy, spec, execution_policy, risk_cfg


def test_prepare_v2_price_frame_adds_explicit_execution_columns() -> None:
    frame = prepare_v2_price_frame(
        symbol="300001.SZ",
        frame=pd.DataFrame(
            {
                "trade_date": ["20250103", "20250102"],
                "open": [11.0, 10.0],
                "high": [12.0, 11.0],
                "low": [10.5, 9.5],
                "close": [11.5, 10.5],
                "volume": [2000, 1000],
            }
        ),
    )

    assert frame["trade_date"].dt.strftime("%Y%m%d").tolist() == ["20250102", "20250103"]
    assert frame["stock_code"].tolist() == ["300001.SZ", "300001.SZ"]
    assert frame["ask_price"].tolist() == [10.0, 11.0]
    assert frame["bid_price"].tolist() == [10.0, 11.0]
    assert frame["ask_volume"].tolist() == [1000, 2000]
    assert frame["bid_volume"].tolist() == [1000, 2000]
    assert frame["is_suspended"].tolist() == [False, False]


def test_build_v2_runtime_request_from_offline_fixture(tmp_path: Path) -> None:
    for cfg, strategy, spec, execution_policy, risk_cfg in _load_offline_runtime(tmp_path):
        ctx = _build_offline_ctx(cfg)

        request = build_v2_runtime_request(
            ctx,
            strategy,
            spec=spec,
            execution_policy=execution_policy,
        )

        assert risk_cfg.enabled is False
        assert request.run_spec.universe == (OFFLINE_SMOKE_STOCK_CODE,)
        assert request.run_spec.execution_timing.value == "next_open"
        assert request.io_bundle.market_data_snapshot.symbol_count == 1
        assert request.compiled_rules.template_metadata.template_id == "cn_a_share_cash_v1"
        assert request.compiled_rules.broker_rule_profile.volume_limit_enabled is False
        assert request.compiled_rules.execution_policy.volume_limit_enabled is False
        assert request.approval.implementation_approved is True
        assert request.runner_mode == "interleaved"
        assert request.metadata["root_v2_runner_mode"] == "interleaved"
        assert request.metadata["v2_price_frame_loaded_count"] == 1
        assert request.strategy.shift_t1_sell is bool(execution_policy.shift_t1_sell)


def test_build_v2_runtime_request_uses_root_v2_runner_mode_override(tmp_path: Path) -> None:
    for cfg, strategy, spec, execution_policy, _ in _load_offline_runtime(tmp_path):
        cfg = apply_config_overrides(cfg, {"run.v2_runner_mode": "batch"})
        ctx = _build_offline_ctx(cfg)

        request = build_v2_runtime_request(
            ctx,
            strategy,
            spec=spec,
            execution_policy=execution_policy,
        )

        assert request.runner_mode == "batch"
        assert request.metadata["root_v2_runner_mode"] == "batch"


def test_resolve_v2_runner_mode_rejects_invalid_value() -> None:
    cfg = apply_config_overrides(get_config(reload=True), {"run.v2_runner_mode": "unknown"})

    with pytest.raises(ConfigurationError, match="run.v2_runner_mode"):
        resolve_v2_runner_mode(cfg)


def test_run_v2_session_offline_smoke_returns_root_portfolio_result(tmp_path: Path) -> None:
    for cfg, strategy, spec, execution_policy, risk_cfg in _load_offline_runtime(tmp_path):
        ctx = _build_offline_ctx(cfg)

        result = run_v2_session(
            ctx,
            strategy,
            spec=spec,
            execution_policy=execution_policy,
            risk_cfg=risk_cfg,
        )

        assert result.mode == "curve"
        assert result.final_net_value is not None
        assert result.max_drawdown is not None
        assert result.data is not None
        assert "sum_net_value" in result.data.columns
        assert result.signal_stock_count == 1
        assert result.artifacts is not None
        assert result.artifacts.stage is not None
        intents_df = result.portfolio_intents_df_or_none()
        assert intents_df is not None
        assert {"trade_date", "stock_code", "side", "score"}.issubset(intents_df.columns)
        assert result.artifacts.stage.diagnostics["intent_count"] >= 1
        assert result.artifacts.stage.diagnostics["intent_side_counts"]
        assert result.artifacts.stage.diagnostics["intent_head"][0]["stock_code"] == OFFLINE_SMOKE_STOCK_CODE
        rejections_df = result.portfolio_rejections_df_or_none()
        assert rejections_df is not None
        assert {"trade_date", "stock_code", "stage", "reason_code", "requested_quantity"}.issubset(
            rejections_df.columns
        )
        assert isinstance(result.artifacts.stage.diagnostics["rejection_reason_counts"], dict)
        assert result.artifacts.stage.diagnostics["root_v2_runner_mode"] == "interleaved"
        assert result.artifacts.stage.diagnostics["production_runner_mode"] == "interleaved"
        daily_state_df = result.portfolio_daily_state_df_or_none()
        assert daily_state_df is not None
        assert {"active_position_count", "active_symbols", "buying_power", "pending_proceeds"}.issubset(
            daily_state_df.columns
        )
        assert result.artifacts.stage.diagnostics["daily_state_summary"]["available"] is True
        assert "final_buying_power" in result.artifacts.stage.diagnostics["daily_state_summary"]
        assert result.artifacts.stage.diagnostics["rule_volume_limit_enabled"] is False
        assert result.artifacts.stage.diagnostics["rule_max_volume_fraction"] == 0.05
        stage_timings = result.stage_timings_or_empty()
        assert "v2_load_price_frames_sec" in stage_timings
        assert "v2_build_root_signal_frames_sec" in stage_timings
        assert "v2_run_root_signal_pipeline_sec" in stage_timings
        assert "v2_production_runtime_sec" in stage_timings
        assert "v2_root_total_sec" in stage_timings
        diagnostic_timings = result.artifacts.stage.diagnostics["v2_root_stage_timings_sec"]
        assert diagnostic_timings["v2_root_total_sec"] == stage_timings["v2_root_total_sec"]
        assert result.artifacts.stage.diagnostics["v2_root_signal_frame_build_backend"] == "serial"


def test_run_backtest_session_v2_interleaved_offline_smoke(tmp_path: Path) -> None:
    with offline_runtime_env(tmp_path, engine="v2", v2_runner_mode="interleaved"):
        cfg = load_offline_runtime_cfg(tmp_path, engine="v2", v2_runner_mode="interleaved")
        outcome = run_backtest_session(
            cfg,
            raw_print=lambda *args, **kwargs: None,
            print_summary=False,
        )

    assert outcome.result is not None
    assert outcome.result.mode == "curve"
    assert outcome.result.data is not None
    assert "sum_net_value" in outcome.result.data.columns
    assert outcome.ctx.cfg.run.engine == "v2"
    assert outcome.ctx.cfg.run.v2_runner_mode == "interleaved"
    assert outcome.result.artifacts is not None
    assert outcome.result.artifacts.stage is not None
    diagnostics = outcome.result.artifacts.stage.diagnostics
    assert diagnostics["root_v2_runner_mode"] == "interleaved"
    assert diagnostics["production_runner_mode"] == "interleaved"
    assert "interleaved_prefix_evaluation_refresh_count" in diagnostics
    assert "v2_root_stage_timings_sec" in diagnostics
    assert "v2_load_price_frames_sec" in outcome.result.stage_timings_or_empty()


def test_build_v2_root_signal_frames_uses_threading_when_multiple_symbols(monkeypatch, tmp_path: Path) -> None:
    for cfg, strategy, spec, execution_policy, _ in _load_offline_runtime(tmp_path):
        cfg = apply_config_overrides(cfg, {"joblib.n_jobs": 2})
        ctx = _build_offline_ctx(cfg)
        calls: list[tuple[int, str]] = []

        def _fake_apply(frame, **kwargs):
            stock_code = str(kwargs["stock_code"])
            calls.append((len(calls), stock_code))
            processed = pd.DataFrame(
                {
                    "trade_date": pd.to_datetime(["2025-01-03"]),
                    "stock_code": [stock_code],
                    "direction": ["buy"],
                    "score": [1.0],
                    "buy_signal": [True],
                    "sell_signal": [False],
                    "buy_signal_raw": [True],
                    "sell_signal_raw": [False],
                    "open": [10.0],
                    "high": [11.0],
                    "low": [9.0],
                    "close": [10.5],
                }
            )
            return processed, 0.0, 0.0, {}, None

        monkeypatch.setattr("app.v2_request_mapper._apply_trade_func_and_state_machine", _fake_apply)
        prices = {
            "300002.SZ": pd.DataFrame({"trade_date": pd.to_datetime(["2025-01-03"]), "open": [10.0]}),
            "300001.SZ": pd.DataFrame({"trade_date": pd.to_datetime(["2025-01-03"]), "open": [10.0]}),
        }

        result = build_v2_root_signal_frame_result(
            ctx,
            strategy,
            spec=spec,
            execution_policy=execution_policy,
            price_frames=prices,
            universe=("300002.SZ", "300001.SZ"),
        )

        assert tuple(result.frames) == ("300001.SZ", "300002.SZ")
        assert result.diagnostics["v2_root_signal_frame_build_backend"] == "threading"
        assert result.diagnostics["v2_root_signal_frame_build_n_jobs"] == 2
        assert result.diagnostics["v2_root_signal_frame_input_count"] == 2
        assert result.diagnostics["v2_root_signal_frame_non_empty_count"] == 2
        assert result.diagnostics["v2_root_signal_frame_rows"] == 2
        assert sorted(code for _, code in calls) == ["300001.SZ", "300002.SZ"]


def test_run_backtest_session_v2_batch_rollback_offline_smoke(tmp_path: Path) -> None:
    with offline_runtime_env(tmp_path, engine="v2", v2_runner_mode="batch"):
        cfg = load_offline_runtime_cfg(tmp_path, engine="v2", v2_runner_mode="batch")
        outcome = run_backtest_session(
            cfg,
            raw_print=lambda *args, **kwargs: None,
            print_summary=False,
        )

    assert outcome.result is not None
    assert outcome.result.mode == "curve"
    assert outcome.ctx.cfg.run.engine == "v2"
    assert outcome.ctx.cfg.run.v2_runner_mode == "batch"
    assert outcome.result.artifacts is not None
    assert outcome.result.artifacts.stage is not None
    diagnostics = outcome.result.artifacts.stage.diagnostics
    assert diagnostics["root_v2_runner_mode"] == "batch"
    assert diagnostics["production_runner_mode"] == "batch"


def test_run_backtest_session_v2_opt_in_offline_smoke(tmp_path: Path) -> None:
    for cfg, _, _, _, _ in _load_offline_runtime(tmp_path):
        outcome = run_backtest_session(
            cfg,
            raw_print=lambda *args, **kwargs: None,
            print_summary=False,
        )

        assert outcome.result is not None
        assert outcome.result.mode == "curve"
        assert outcome.result.data is not None
        assert "sum_net_value" in outcome.result.data.columns


def test_run_backtest_session_default_entrypoint_uses_v2_offline_smoke(tmp_path: Path) -> None:
    with offline_runtime_default_env(tmp_path):
        cfg = load_offline_runtime_default_cfg(tmp_path)
        outcome = run_backtest_session(
            cfg,
            raw_print=lambda *args, **kwargs: None,
            print_summary=False,
        )

    assert outcome.result is not None
    assert outcome.result.mode == "curve"
    assert outcome.result.data is not None
    assert "sum_net_value" in outcome.result.data.columns
    assert outcome.ctx.cfg.run.engine == "v2"


def test_run_backtest_session_v1_env_rollback_offline_smoke(tmp_path: Path) -> None:
    with offline_runtime_env(tmp_path, engine="v1"):
        cfg = load_offline_runtime_cfg(tmp_path, engine="v1")
        outcome = run_backtest_session(
            cfg,
            raw_print=lambda *args, **kwargs: None,
            print_summary=False,
        )

    assert outcome.result is not None
    assert outcome.result.data is not None
    assert "sum_net_value" in outcome.result.data.columns
    assert outcome.ctx.cfg.run.engine == "v1"


def test_run_backtest_session_can_rollback_from_v2_to_v1_with_same_entrypoint(tmp_path: Path) -> None:
    outcomes = {}
    for engine in ("v2", "v1"):
        with offline_runtime_env(tmp_path / engine, engine=engine):
            cfg = load_offline_runtime_cfg(tmp_path / engine, engine=engine)
            outcome = run_backtest_session(
                cfg,
                raw_print=lambda *args, **kwargs: None,
                print_summary=False,
            )
            outcomes[engine] = outcome

    assert outcomes["v2"].result is not None
    assert outcomes["v1"].result is not None
    assert outcomes["v2"].result.data is not None
    assert outcomes["v1"].result.data is not None
    assert "sum_net_value" in outcomes["v2"].result.data.columns
    assert "sum_net_value" in outcomes["v1"].result.data.columns
    assert outcomes["v2"].ctx.cfg.run.engine == "v2"
    assert outcomes["v1"].ctx.cfg.run.engine == "v1"


def test_resolve_v2_universe_prefers_sorted_local_price_files(tmp_path: Path) -> None:
    prepare_sample_data(tmp_path)
    with with_test_env(tmp_path):
        cfg = get_config(reload=True)

        assert resolve_v2_universe(cfg) == (OFFLINE_SMOKE_STOCK_CODE,)


def test_load_v2_price_frame_result_skips_expected_missing_price(monkeypatch) -> None:
    cfg = apply_config_overrides(
        get_config(reload=True),
        {
            "backtest.start_time": "20250101",
            "backtest.end_time": "20250103",
            "backtest.offset_days": "0",
        },
    )

    def _fake_read(symbol, *args, **kwargs):
        if symbol == "MISS.SZ":
            raise PriceDataError("MySQL 查询结果为空: symbol_code='MISS.SZ'")
        return pd.DataFrame(
            {
                "trade_date": ["20250101", "20250102", "20250103"],
                "open": [10.0, 10.5, 11.0],
                "high": [10.0, 10.5, 11.0],
                "low": [10.0, 10.5, 11.0],
                "close": [10.0, 10.5, 11.0],
                "volume": [1000, 1000, 1000],
            }
        )

    monkeypatch.setattr("app.v2_request_mapper.read_ohlcv_from_mysql", _fake_read)

    result = load_v2_price_frame_result(cfg, ("MISS.SZ", "OK.SZ"))

    assert tuple(result.frames) == ("OK.SZ",)
    assert result.loaded_universe == ("OK.SZ",)
    assert result.requested_count == 2
    assert result.loaded_count == 1
    assert result.skipped_count == 1
    assert result.skipped[0]["symbol"] == "MISS.SZ"
    assert result.skipped[0]["reason"] == "missing_price"


def test_build_v2_runtime_request_uses_loaded_price_universe(monkeypatch) -> None:
    cfg = apply_config_overrides(
        get_config(reload=True),
        {
            "run.engine": "v2",
            "backtest.start_time": "20250101",
            "backtest.end_time": "20250103",
            "backtest.offset_days": "0",
        },
    )
    ctx = _build_offline_ctx(cfg)
    strategy = load_strategy(cfg.strategy.module)
    spec = get_strategy_spec(module=strategy)
    execution_policy = get_execution_policy(cfg)

    monkeypatch.setattr("app.v2_request_mapper.resolve_v2_universe", lambda cfg: ("MISS.SZ", "OK.SZ"))

    def _fake_read(symbol, *args, **kwargs):
        if symbol == "MISS.SZ":
            raise PriceDataError("MySQL 查询结果为空: symbol_code='MISS.SZ'")
        return pd.DataFrame(
            {
                "trade_date": ["20250101", "20250102", "20250103"],
                "open": [10.0, 10.5, 11.0],
                "high": [10.0, 10.5, 11.0],
                "low": [10.0, 10.5, 11.0],
                "close": [10.0, 10.5, 11.0],
                "volume": [1000, 1000, 1000],
            }
        )

    monkeypatch.setattr("app.v2_request_mapper.read_ohlcv_from_mysql", _fake_read)

    request = build_v2_runtime_request(
        ctx,
        strategy,
        spec=spec,
        execution_policy=execution_policy,
    )

    assert request.run_spec.universe == ("OK.SZ",)
    assert request.io_bundle.market_data_snapshot.symbol_count == 1
    assert request.metadata["v2_price_frame_requested_count"] == 2
    assert request.metadata["v2_price_frame_loaded_count"] == 1
    assert request.metadata["v2_price_frame_skipped_count"] == 1
    assert request.metadata["v2_price_frame_skipped"][0]["symbol"] == "MISS.SZ"


def test_v2_root_calendar_and_price_read_window_extend_for_next_open_execution(monkeypatch) -> None:
    cfg = SimpleNamespace(
        backtest=SimpleNamespace(start_time="20250801", end_time="20250831", offset_days=0),
        portfolio=SimpleNamespace(sell_cash_settlement_lag=1),
        tushare=SimpleNamespace(exchange="SSE", trade_cal_start="", trade_cal_end=""),
    )
    offset_calls = []
    trade_day_calls = []

    def _fake_compute_trade_date_offset(start_time, end_time, offset_days, **kwargs):
        offset_calls.append((start_time, end_time, offset_days, kwargs))
        return ("20250829", "20250901")

    def _fake_get_trade_days_cached(start_date, end_date, **kwargs):
        trade_day_calls.append((start_date, end_date, kwargs))
        return [pd.Timestamp("2025-08-29"), pd.Timestamp("2025-09-01")]

    monkeypatch.setattr("app.v2_request_mapper.compute_trade_date_offset", _fake_compute_trade_date_offset)
    monkeypatch.setattr("app.v2_request_mapper.get_trade_days_cached", _fake_get_trade_days_cached)

    assert _resolve_v2_price_read_window(cfg) == ("20250801", "20250901")
    assert resolve_v2_trade_dates(cfg, {}) == ("2025-08-29", "2025-09-01")
    assert [(start, end, offset) for start, end, offset, _ in offset_calls] == [
        ("20250831", "20250831", 1),
        ("20250831", "20250831", 1),
    ]
    assert all(call[3]["allow_clamp"] is True for call in offset_calls)
    assert trade_day_calls[0][1] == "20250901"
