from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from web import data_reader


pytestmark = pytest.mark.unit


def _write_completed_run_meta(
    meta_dir: Path,
    *,
    run_id: str,
    strategy_module: str,
    cum_return: float,
) -> dict:
    payload = {
        "run_id": run_id,
        "timestamp": run_id,
        "strategy_module": strategy_module,
        "extra": {"status": "completed"},
        "backtest": {
            "start_time": "20240101",
            "end_time": "20240131",
        },
        "result": {
            "cum_return": cum_return,
            "max_drawdown": -0.1,
            "final_net_value": 1.0 + cum_return,
            "actual_segment_trade_count": 3,
            "actual_segment_avg_trade_return": 0.01,
            "actual_segment_win_rate": 0.6,
        },
    }
    (meta_dir / f"{run_id}.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return payload


def _prepare_strategy_root(tmp_path: Path) -> Path:
    for group in ("builtin", "generated", "custom", "validated"):
        (tmp_path / "strategy_library" / group).mkdir(parents=True, exist_ok=True)
    strategy_path = tmp_path / "strategy_library" / "custom" / "demo.py"
    strategy_path.write_text(
        "STRATEGY_META = {'top_n': 5}\n"
        "STRATEGY_SEMANTICS = {'strategy_type': 'trend_following', 'holding_period': 'medium', 'market': 'A_share', 'timeframe': 'daily'}\n"
        "STRATEGY_DESCRIPTION = {'entry': 'trend entry', 'exit': 'trend exit', 'ranking': 'rank by score'}\n"
        "STRATEGY_LIMITS = {'max_indicators': 30, 'max_conditions': 10, 'max_rolling_window': 250}\n",
        encoding="utf-8",
    )
    return strategy_path


def test_list_strategies_prefers_latest_completed_stem_fallback(monkeypatch, tmp_path: Path) -> None:
    _prepare_strategy_root(tmp_path)
    meta_dir = tmp_path / "output" / "run_meta"
    meta_dir.mkdir(parents=True, exist_ok=True)

    _write_completed_run_meta(
        meta_dir,
        run_id="20240101010101",
        strategy_module="legacy.alpha.demo",
        cum_return=0.11,
    )
    latest = _write_completed_run_meta(
        meta_dir,
        run_id="20250101010101",
        strategy_module="legacy.beta.demo",
        cum_return=0.27,
    )

    monkeypatch.setattr(data_reader, "_project_root", lambda: tmp_path)

    strategies = data_reader.list_strategies()

    assert len(strategies) == 1
    entry = strategies[0]
    assert entry["strategy_module"] == "strategy_library.custom.demo"
    assert entry["run_id"] == latest["run_id"]
    assert entry["cum_return"] == latest["result"]["cum_return"]
    assert entry["max_drawdown"] == 0.1
    assert entry["strategy_semantics"]["strategy_type"] == "trend_following"
    assert entry["holding_period"] == "medium"
    assert entry["strategy_description"]["ranking"] == "rank by score"
    assert entry["entry"] == "trend entry"
    assert entry["strategy_limits"]["max_rolling_window"] == 250


def test_get_strategy_detail_uses_same_latest_stem_fallback(monkeypatch, tmp_path: Path) -> None:
    _prepare_strategy_root(tmp_path)
    meta_dir = tmp_path / "output" / "run_meta"
    meta_dir.mkdir(parents=True, exist_ok=True)

    _write_completed_run_meta(
        meta_dir,
        run_id="20240101010101",
        strategy_module="legacy.alpha.demo",
        cum_return=0.11,
    )
    latest = _write_completed_run_meta(
        meta_dir,
        run_id="20250101010101",
        strategy_module="legacy.beta.demo",
        cum_return=0.27,
    )

    monkeypatch.setattr(data_reader, "_project_root", lambda: tmp_path)

    detail = data_reader.get_strategy_detail("strategy_library.custom.demo")

    assert detail is not None
    assert detail["run_id"] == latest["run_id"]
    assert detail["strategy_module"] == latest["strategy_module"]
    assert detail["result"]["max_drawdown"] == 0.1


def test_parse_legacy_net_value_csv_keeps_initial_capital_as_drawdown_peak(tmp_path: Path) -> None:
    csv_path = tmp_path / "merged_net_value_with_sum.csv"
    csv_path.write_text(
        "trade_date,sum_net_value\n"
        "2024-01-02,0.99\n"
        "2024-01-03,1.01\n"
        "2024-01-04,0.98\n",
        encoding="utf-8",
    )

    payload = data_reader._parse_net_value_csv(csv_path)

    assert payload is not None
    assert payload["net_value"] == [0.99, 1.01, 0.98]
    assert payload["drawdown"] == [-0.01, 0.0, -0.029703]


def test_compare_net_values_aligns_curves_to_union_dates(monkeypatch) -> None:
    payloads = {
        "strategy_library.custom.early": {
            "dates": ["2026-01-02"],
            "net_value": [1.0],
        },
        "strategy_library.custom.late": {
            "dates": ["20260103"],
            "net_value": [1.1],
        },
    }
    monkeypatch.setattr(
        data_reader,
        "get_strategy_net_value",
        lambda module, output_root=None: payloads.get(module),
    )

    assert data_reader.get_compare_net_values(
        list(payloads), output_root=Path("unused")
    ) == {
        "dates": ["2026-01-02", "2026-01-03"],
        "curves": {
            "early": [1.0, None],
            "late": [None, 1.1],
        },
    }


def test_get_strategy_daily_holdings_reads_web_export(monkeypatch, tmp_path: Path) -> None:
    _prepare_strategy_root(tmp_path)
    meta_dir = tmp_path / "output" / "run_meta"
    meta_dir.mkdir(parents=True, exist_ok=True)
    latest = _write_completed_run_meta(
        meta_dir,
        run_id="20250101010101",
        strategy_module="legacy.beta.demo",
        cum_return=0.27,
    )

    web_data_dir = tmp_path / "web" / "data" / latest["run_id"]
    web_data_dir.mkdir(parents=True, exist_ok=True)
    expected = {
        "dates": ["2024-01-02"],
        "holdings_by_date": {
            "2024-01-02": [
                {
                    "slot": "组合",
                    "code": "AAA.SZ",
                    "name": "Alpha",
                    "dir": "",
                    "close": 10.0,
                    "shares": 100,
                    "original_shares": 100,
                    "shares_scaled": False,
                    "holding_value": 1000.0,
                    "cost_price": 9.5,
                    "cost_value": 950.0,
                    "unrealized_pnl": 50.0,
                    "unrealized_pnl_pct": 0.052632,
                    "nv": 1.0,
                    "utilization_rate": 1.0,
                    "effective_position_ratio": 1.0,
                }
            ]
        },
        "summary_by_date": {
            "2024-01-02": {
                "net_value": 1.0,
                "asset": 1000.0,
                "cash": 0.0,
                "position_value": 1000.0,
                "cum_pnl": 0.0,
                "daily_pnl": 0.0,
                "realized_pnl": 0.0,
                "unrealized_pnl": 50.0,
                "daily_return": 0.0,
                "holding_count": 1,
            }
        },
    }
    (web_data_dir / "daily_holdings.json").write_text(
        json.dumps(expected, ensure_ascii=False),
        encoding="utf-8",
    )

    monkeypatch.setattr(data_reader, "_project_root", lambda: tmp_path)
    monkeypatch.setattr(data_reader, "_web_data_root", lambda: tmp_path / "web" / "data")

    payload = data_reader.get_strategy_daily_holdings("strategy_library.custom.demo")

    assert payload == expected


def test_get_strategy_daily_holdings_rejects_legacy_payload(monkeypatch, tmp_path: Path) -> None:
    _prepare_strategy_root(tmp_path)
    meta_dir = tmp_path / "output" / "run_meta"
    meta_dir.mkdir(parents=True, exist_ok=True)
    latest = _write_completed_run_meta(
        meta_dir,
        run_id="20250101010101",
        strategy_module="legacy.beta.demo",
        cum_return=0.27,
    )

    web_data_dir = tmp_path / "web" / "data" / latest["run_id"]
    web_data_dir.mkdir(parents=True, exist_ok=True)
    (web_data_dir / "daily_holdings.json").write_text(
        json.dumps(
            {
                "2024-01-02": [
                    {"slot": "组合", "code": "AAA.SZ", "close": 10.0},
                ],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    monkeypatch.setattr(data_reader, "_project_root", lambda: tmp_path)
    monkeypatch.setattr(data_reader, "_web_data_root", lambda: tmp_path / "web" / "data")

    assert data_reader.get_strategy_daily_holdings("strategy_library.custom.demo") is None
