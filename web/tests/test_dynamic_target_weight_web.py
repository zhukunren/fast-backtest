from __future__ import annotations

import json
import hashlib
from pathlib import Path
from types import SimpleNamespace

import pandas as pd
import pytest

from config import apply_config_overrides, get_config
from tests_support.run_result_factory import curve_result, target_weight_execution
from strategies.strategy_loader import load_strategy_descriptor
from web.cache_payload_contracts import validate_payload
from web.exporter import build_daily_holdings_payload
from web.library_cache_identity import _cache_static_signature
from web.library_cache_publication import _enrich_meta_with_run_result
from web.library_catalog_entry import build_library_entry
from web.library_metadata import _parse_strategy_config
from web import library_runtime
from web.run_config import build_library_run_overrides
from web.tools import check_strategy_library_health as health_tool


def _dynamic_execution(
    *,
    positions: list[dict[str, object]],
    cash: float,
    orders: pd.DataFrame | None = None,
):
    curve = pd.DataFrame(
        {
            "trade_date": pd.to_datetime(["2025-01-02"]),
            "sum_net_value": [1.0],
            "equity": [1000.0],
            "cash": [cash],
            "position_value": [1000.0 - cash],
        }
    )
    targets = pd.DataFrame(
        [
            {
                "decision_id": "decision_1",
                "target_id": "target_1",
                "decision_date": "2025-01-01",
                "execution_date": "2025-01-02",
                "action": "replace",
                "execution_status": "scheduled",
                "stock_code": "AAA.SZ",
                "target_weight": 0.3,
                "target_cash_weight": 0.5,
            },
            {
                "decision_id": "decision_1",
                "target_id": "target_1",
                "decision_date": "2025-01-01",
                "execution_date": "2025-01-02",
                "action": "replace",
                "execution_status": "scheduled",
                "stock_code": "BBB.SZ",
                "target_weight": 0.2,
                "target_cash_weight": 0.5,
            },
        ]
    )
    execution = target_weight_execution(
        targets_df=targets,
        intents_df=pd.DataFrame(),
        positions_df=pd.DataFrame(),
        equity_curve=curve,
        orders_df=orders if isinstance(orders, pd.DataFrame) else pd.DataFrame(),
        daily_position_snapshots=(
            {
                "trade_date": "2025-01-02",
                "equity": 1000.0,
                "cash": cash,
                "positions": positions,
            },
        ),
    )
    return curve_result(
        engine_id="target_weight",
        equity_curve=curve,
        execution=execution,
        run_id="dynamic-web-fixture",
    )


def test_dynamic_holdings_payload_keeps_targets_actuals_cash_and_rejections() -> None:
    orders = pd.DataFrame(
        [
            {
                "trade_date": "2025-01-02",
                "target_id": "target_1",
                "intent_id": "target_1:BBB.SZ:buy",
                "stock_code": "BBB.SZ",
                "side": "buy",
                "status": "skipped",
                "reason": "limit_locked",
                "intent_remaining_qty": 100,
            }
        ]
    )
    result = _dynamic_execution(
        cash=650.0,
        orders=orders,
        positions=[
            {
                "stock_code": "AAA.SZ",
                "qty": 20,
                "close": 10.0,
                "actual_weight": 0.2,
                "target_weight": 0.3,
            },
            {
                "stock_code": "CCC.SZ",
                "qty": 10,
                "close": 10.0,
                "actual_weight": 0.1,
                "target_weight": 0.0,
            },
        ],
    )

    payload = build_daily_holdings_payload(result)

    assert payload is not None
    assert payload["portfolio_mode"] == "target_weight"
    dynamic = payload["dynamic_portfolio"]
    assert dynamic["schema_version"] == 1
    snapshot = dynamic["snapshots_by_date"]["2025-01-02"]
    assert snapshot["target_id"] == "target_1"
    assert [row["stock_code"] for row in snapshot["rows"]] == [
        "AAA.SZ",
        "BBB.SZ",
        "CCC.SZ",
    ]
    assert snapshot["rows"] == [
        {
            "stock_code": "AAA.SZ",
            "target_weight": 0.3,
            "actual_weight": 0.2,
            "weight_deviation": -0.1,
            "actual_qty": 20,
            "actual_value": 200.0,
            "close": 10.0,
        },
        {
            "stock_code": "BBB.SZ",
            "target_weight": 0.2,
            "actual_weight": 0.0,
            "weight_deviation": -0.2,
            "actual_qty": 0,
            "actual_value": None,
            "close": None,
        },
        {
            "stock_code": "CCC.SZ",
            "target_weight": 0.0,
            "actual_weight": 0.1,
            "weight_deviation": 0.1,
            "actual_qty": 10,
            "actual_value": 100.0,
            "close": 10.0,
        },
    ]
    assert snapshot["cash"] == {
        "target_weight": 0.5,
        "actual_weight": 0.65,
        "weight_deviation": 0.15,
        "actual_value": 650.0,
    }
    assert snapshot["deviation"]["absolute_weight"] == pytest.approx(0.4)
    assert snapshot["deviation"]["reasons"] == [
        {
            "stock_code": "BBB.SZ",
            "side": "buy",
            "status": "skipped",
            "reason": "limit_locked",
            "target_id": "target_1",
            "intent_id": "target_1:BBB.SZ:buy",
            "remaining_qty": 100,
        }
    ]
    assert [row["code"] for row in payload["holdings_by_date"]["2025-01-02"]] == [
        "AAA.SZ",
        "CCC.SZ",
    ]


def test_dynamic_holdings_payload_keeps_all_cash_snapshots_visible() -> None:
    result = _dynamic_execution(cash=1000.0, positions=[])

    payload = build_daily_holdings_payload(result)

    assert payload is not None
    assert payload["dates"] == ["2025-01-02"]
    assert payload["holdings_by_date"] == {}
    snapshot = payload["dynamic_portfolio"]["snapshots_by_date"]["2025-01-02"]
    assert snapshot["rows"][0]["stock_code"] == "AAA.SZ"
    assert snapshot["cash"]["actual_weight"] == 1.0
    assert payload["summary_by_date"]["2025-01-02"]["cash"] == 1000.0


def test_dynamic_holdings_cache_contract_and_result_metadata_are_explicit(tmp_path: Path) -> None:
    result = _dynamic_execution(cash=1000.0, positions=[])
    payload = build_daily_holdings_payload(result)
    assert payload is not None
    path = tmp_path / "daily_holdings.json"
    path.write_text(json.dumps(payload), encoding="utf-8")

    spec = SimpleNamespace(
        filename="daily_holdings.json",
        artifact_type="daily_holdings",
    )
    assert validate_payload(path, spec)["dynamic_portfolio"]["mode"] == "target_weight"

    malformed = json.loads(path.read_text(encoding="utf-8"))
    malformed["dynamic_portfolio"]["snapshots_by_date"]["2025-01-02"]["cash"][
        "actual_weight"
    ] = "NaN"
    path.write_text(json.dumps(malformed), encoding="utf-8")
    with pytest.raises(Exception, match="must be finite"):
        validate_payload(path, spec)

    meta = _enrich_meta_with_run_result({}, result, status="completed")
    assert meta["portfolio_result"] == {
        "schema_version": 1,
        "mode": "target_weight",
        "engine": "target_weight",
        "target_row_count": 2,
        "intent_count": 0,
        "actual_position_count": 0,
        "daily_snapshot_count": 1,
        "holdings_projection": "dynamic_portfolio",
    }
    assert meta["result"]["portfolio_mode"] == "target_weight"


def test_dynamic_web_config_is_forwarded_and_fingerprinted(tmp_path: Path) -> None:
    config = {
        "strategy.module": "strategy.py",
        "portfolio.engine": "target_weight",
        "portfolio.max_positions": "3",
        "portfolio.max_single_position_pct": "0.2",
        "portfolio.max_gross_exposure": "0.6",
        "portfolio.cash_buffer_pct": "0.1",
        "portfolio.allow_partial_fill": "1",
        "portfolio.lot_size": "100",
        "portfolio.force_close_mode": "mark_to_market",
        "portfolio.position_size_method": "equal",
        "portfolio.enable_group_diversify": "0",
        "run.signal_available_at": "after_close",
        "run.exec_buy_timing": "next_open",
        "run.exec_sell_timing": "next_open",
        "run.exec_shift_t1": "1",
        "run.exec_allow_intraday": "0",
        "run.exec_allow_after_hours_fixed_price_sell": "0",
        "trade_constraints.enable_no_trade_day": "1",
        "trade_constraints.enable_limit": "1",
        "trade_constraints.limit_up_pct": "0.098",
        "trade_constraints.limit_down_pct": "0.098",
        "trade_constraints.enable_volume_limit": "0",
        "trade_constraints.max_participation_rate": "0.05",
        "trade_constraints.require_next_bar": "1",
    }

    overrides = build_library_run_overrides(config, output_root=tmp_path)

    for key, value in config.items():
        assert overrides[key] == value
    assert overrides["run.run_mode"] == "curve"
    signature = _cache_static_signature(config)
    assert signature["target_weight"]["execution"] == {
        "signal_available_at": "after_close",
        "exec_buy_timing": "next_open",
        "exec_sell_timing": "next_open",
        "exec_shift_t1": True,
        "exec_allow_intraday": False,
        "exec_allow_after_hours_fixed_price_sell": False,
    }
    assert signature["target_weight"]["trade_constraints"] == {
        "enable_no_trade_day": "1",
        "enable_limit": "1",
        "limit_up_pct": "0.098",
        "limit_down_pct": "0.098",
        "enable_volume_limit": "0",
        "max_participation_rate": "0.05",
        "require_next_bar": "1",
    }
    assert signature != _cache_static_signature(
        {**config, "portfolio.max_gross_exposure": "0.5"}
    )
    assert signature != _cache_static_signature(
        {**config, "trade_constraints.enable_volume_limit": "1"}
    )


def test_dynamic_reference_is_a_local_web_catalog_entry_without_slots() -> None:
    root = Path(__file__).resolve().parents[1]
    directory = root / "strategy_library" / "target_weight_reference"
    config = _parse_strategy_config(directory / "config.ini")

    entry = build_library_entry(directory)

    assert config["portfolio.engine"] == "target_weight"
    assert config["strategy.canonical_source"] == (
        "strategy_library.generated.target_weight_reference"
    )
    assert entry["portfolio_engine"] == "target_weight"
    assert entry["portfolio_mode"] == "target_weight"
    assert entry["is_dynamic_target_weight"] is True
    assert entry["portfolio_label"] == "动态目标仓位"
    assert entry["top_n"] is None
    assert entry["portfolio_num_j"] is None
    assert entry["portfolio_num_i"] is None
    canonical_path = (
        Path(__file__).resolve().parents[2]
        / "strategy_library"
        / "generated"
        / "target_weight_reference.py"
    )
    signature = _cache_static_signature(config)
    assert signature["canonical_strategy_source"] == {
        "module": "strategy_library.generated.target_weight_reference",
        "source": {
            "file": "strategy_library/generated/target_weight_reference.py",
            "sha256": hashlib.sha256(canonical_path.read_bytes()).hexdigest(),
            "size": canonical_path.stat().st_size,
        },
    }

    health_entry = next(
        item
        for item in health_tool.check_strategy_library_health()
        if item.name == "target_weight_reference"
    )
    assert "strategy_import:strategy_library.generated.target_weight_reference" not in health_entry.issues


def test_dynamic_reference_overrides_isolate_the_required_portfolio_contract(
    tmp_path: Path,
) -> None:
    root = Path(__file__).resolve().parents[1]
    config = _parse_strategy_config(
        root / "strategy_library" / "target_weight_reference" / "config.ini"
    )
    inherited = apply_config_overrides(
        get_config(reload=True),
        {
            "portfolio.position_size_method": "volatility",
            "portfolio.enable_group_diversify": True,
        },
    )

    resolved = apply_config_overrides(
        inherited,
        build_library_run_overrides(config, output_root=tmp_path),
    )

    assert resolved.portfolio.position_size_method == "equal"
    assert resolved.portfolio.enable_group_diversify is False


def test_dynamic_reference_loads_through_the_local_web_strategy_contract() -> None:
    root = Path(__file__).resolve().parents[1]
    source = root / "strategy_library" / "target_weight_reference" / "strategy.py"

    descriptor = load_strategy_descriptor(str(source))

    assert descriptor.plan.uses_target_weights is True
    assert descriptor.plan.execution_mode == "panel"


def test_dynamic_reference_runtime_forwards_its_full_execution_contract(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured: dict[str, object] = {}
    monkeypatch.setattr(library_runtime, "get_config", lambda reload=True: object())
    monkeypatch.setattr(
        library_runtime.library_evaluation_identity,
        "_resolved_execution_config",
        lambda *args, **kwargs: {},
    )
    monkeypatch.setattr(
        library_runtime.library_cache_publication,
        "_write_failure_cache",
        lambda *args, **kwargs: None,
    )

    def execute(*, base_cfg, overrides):
        captured.update(overrides)
        return SimpleNamespace(status="config_failed", error="fixture stop", meta={})

    monkeypatch.setattr(library_runtime, "execute_web_backtest", execute)

    result = library_runtime._run_single(
        "target_weight_reference",
        preflight_window={"start_time": "20250102", "end_time": "20250331"},
    )

    assert result["status"] == "config_failed"
    assert str(captured["strategy.module"]).endswith(
        "web\\strategy_library\\target_weight_reference\\strategy.py"
    )
    assert captured["portfolio.engine"] == "target_weight"
    assert captured["portfolio.force_close_mode"] == "mark_to_market"
    assert captured["portfolio.position_size_method"] == "equal"
    assert captured["portfolio.enable_group_diversify"] == "0"
    assert captured["run.signal_available_at"] == "after_close"
    assert captured["run.exec_buy_timing"] == "next_open"
    assert captured["run.exec_sell_timing"] == "next_open"
    assert captured["trade_constraints.enable_volume_limit"] == "0"
    assert captured["trade_constraints.enable_no_trade_day"] == "1"
