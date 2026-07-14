from __future__ import annotations

import configparser
import json
import sys
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import pandas as pd
import pytest

pytestmark = pytest.mark.integration

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import web.library as library
from backtest.results import PortfolioArtifacts, PortfolioStageResult


def _snapshot_progress() -> dict:
    return library.get_progress()

def test_run_single_writes_result_metrics_into_cached_meta(tmp_path, monkeypatch):
    library_root = tmp_path / "strategy_library"
    strategy_dir = library_root / "demo"
    strategy_dir.mkdir(parents=True, exist_ok=True)
    (strategy_dir / "strategy.py").write_text("STRATEGY_META = {}\n", encoding="utf-8")
    (strategy_dir / "config.ini").write_text(
        "[strategy]\nmodule = strategy.py\n",
        encoding="utf-8",
    )

    captured: dict[str, object] = {}
    fake_artifacts = object()
    fake_result = SimpleNamespace(
        final_net_value=1.23,
        max_drawdown=0.12,
        actual_segment_trade_count=7,
        actual_segment_avg_trade_return=0.015,
        actual_segment_win_rate=0.571,
        duration_sec=8.5,
    )

    monkeypatch.setattr(library, "LIBRARY_ROOT", library_root)
    monkeypatch.setattr(library, "get_config", lambda reload=True: object())
    monkeypatch.setattr(library, "build_library_run_overrides", lambda strat_cfg, output_root, date_overrides=None: {})
    monkeypatch.setattr(
        library,
        "execute_web_backtest",
        lambda **kwargs: SimpleNamespace(
            status="completed",
            error=None,
            meta={"run_id": "demo_run", "extra": {"status": "running"}},
            run_result=fake_result,
            artifacts=fake_artifacts,
        ),
    )
    monkeypatch.setattr(
        library,
        "_export_cache",
        lambda artifacts, meta, cache_dir: captured.update({
            "artifacts": artifacts,
            "meta": meta,
            "cache_dir": cache_dir,
        }),
    )

    result = library._run_single("demo")

    assert result["status"] == "completed"
    assert captured["artifacts"] is fake_artifacts
    meta = captured["meta"]
    assert meta["extra"]["status"] == "completed"
    assert meta["result"]["final_net_value"] == 1.23
    assert round(meta["result"]["cum_return"], 6) == 0.23
    assert meta["result"]["max_drawdown"] == 0.12
    assert meta["result"]["actual_segment_trade_count"] == 7
    assert meta["result"]["actual_segment_avg_trade_return"] == 0.015
    assert meta["result"]["actual_segment_win_rate"] == 0.571


def test_run_single_persists_failure_status_and_hides_stale_outputs(tmp_path, monkeypatch):
    library_root = tmp_path / "strategy_library"
    strategy_dir = library_root / "demo"
    cache_dir = strategy_dir / "cache"
    cache_dir.mkdir(parents=True, exist_ok=True)
    (strategy_dir / "strategy.py").write_text("STRATEGY_META = {}\n", encoding="utf-8")
    (strategy_dir / "config.ini").write_text(
        "[strategy]\nmodule = strategy.py\n",
        encoding="utf-8",
    )
    (cache_dir / "net_value.json").write_text(
        json.dumps({"dates": ["2024-01-02"], "net_value": [1.23]}, ensure_ascii=False),
        encoding="utf-8",
    )

    monkeypatch.setattr(library, "LIBRARY_ROOT", library_root)
    monkeypatch.setattr(library, "get_config", lambda reload=True: object())
    monkeypatch.setattr(library, "build_library_run_overrides", lambda strat_cfg, output_root, date_overrides=None: {})
    monkeypatch.setattr(
        library,
        "execute_web_backtest",
        lambda **kwargs: SimpleNamespace(
            status="failed",
            error="database unavailable",
            meta={"run_id": "demo_failed", "extra": {"status": "running"}},
            run_result=None,
            artifacts=None,
        ),
    )

    result = library._run_single("demo")

    assert result["status"] == "failed"
    assert result["error"] == "database unavailable"
    failure_meta = json.loads((cache_dir / "meta.json").read_text(encoding="utf-8"))
    assert failure_meta["strategy_module"] == "strategy.py"
    assert failure_meta["extra"]["status"] == "failed"
    assert failure_meta["extra"]["error"] == "database unavailable"
    entry = library.get_library_catalog()["items"][0]
    assert entry["status"] == "failed"
    assert entry["status_label"] == "回测失败"
    assert entry["error"] == "database unavailable"
    assert library.get_library_net_value("demo") is None


def test_export_cache_removes_stale_payload_files_when_new_run_has_no_payloads(tmp_path, monkeypatch):
    cache_dir = tmp_path / "cache"
    cache_dir.mkdir()
    for filename in (
        "net_value.json",
        "trades.json",
        "daily_holdings.json",
        "positions.json",
        "position_changes.json",
    ):
        (cache_dir / filename).write_text('{"stale": true}', encoding="utf-8")

    artifacts = PortfolioArtifacts.empty()

    monkeypatch.setattr(library, "build_net_value_payload", lambda artifacts_arg: None)
    monkeypatch.setattr(library, "build_trades_payload", lambda artifacts_arg: {})
    monkeypatch.setattr(library, "build_daily_holdings_payload", lambda artifacts_arg: None)
    monkeypatch.setattr(library, "build_positions_payload", lambda artifacts_arg: [])
    monkeypatch.setattr(library, "_collect_position_changes_payload", lambda artifacts_arg: [])

    library._export_cache(artifacts, {"strategy_module": "strategy_library.builtin.demo"}, cache_dir)

    assert (cache_dir / "meta.json").is_file()
    assert not (cache_dir / "net_value.json").exists()
    assert not (cache_dir / "trades.json").exists()
    assert not (cache_dir / "daily_holdings.json").exists()
    assert not (cache_dir / "positions.json").exists()
    assert not (cache_dir / "position_changes.json").exists()


def test_run_single_persists_library_outputs_when_artifacts_exist(tmp_path, monkeypatch):
    library_root = tmp_path / "strategy_library"
    strategy_dir = library_root / "demo"
    strategy_dir.mkdir(parents=True, exist_ok=True)
    (strategy_dir / "strategy.py").write_text("STRATEGY_META = {}\n", encoding="utf-8")
    (strategy_dir / "config.ini").write_text(
        "[strategy]\nmodule = strategy.py\n",
        encoding="utf-8",
    )

    cfg = SimpleNamespace(run=SimpleNamespace(fast_pipeline=True))
    fake_artifacts = PortfolioArtifacts.empty()
    captured: dict[str, object] = {}

    monkeypatch.setattr(library, "LIBRARY_ROOT", library_root)
    monkeypatch.setattr(library, "get_config", lambda reload=True: object())
    monkeypatch.setattr(library, "build_library_run_overrides", lambda strat_cfg, output_root, date_overrides=None: {})
    monkeypatch.setattr(
        library,
        "execute_web_backtest",
        lambda **kwargs: SimpleNamespace(
            status="completed",
            error=None,
            meta={"extra": {"status": "running"}},
            run_result=SimpleNamespace(
                final_net_value=1.0,
                max_drawdown=0.0,
                actual_segment_trade_count=0,
                actual_segment_avg_trade_return=0.0,
                actual_segment_win_rate=0.0,
                duration_sec=1.0,
            ),
            artifacts=fake_artifacts,
            outcome=SimpleNamespace(ctx=SimpleNamespace(cfg=cfg)),
        ),
    )
    monkeypatch.setattr(library, "_export_cache", lambda artifacts, meta, cache_dir: None)
    monkeypatch.setattr(
        library,
        "_persist_library_outputs",
        lambda artifacts, cfg_arg: captured.update({"artifacts": artifacts, "cfg": cfg_arg}),
    )

    result = library._run_single("demo")

    assert result["status"] == "completed"
    assert captured["artifacts"] is fake_artifacts
    assert captured["cfg"] is cfg


def test_persist_library_outputs_writes_broker_fill_files(tmp_path):
    fills_df = pd.DataFrame([
        {
            "order_id": "order_2",
            "trade_date": "2024-01-03",
            "stock_code": "AAA.SZ",
            "side": "buy",
            "qty": 100,
            "source": "strategy",
        }
    ])
    fills_df.attrs["risk_fills_df"] = pd.DataFrame([
        {
            "order_id": "risk_1",
            "trade_date": "2024-01-04",
            "stock_code": "AAA.SZ",
            "side": "sell",
            "qty": 20,
            "source": "risk",
        }
    ])
    artifacts = PortfolioArtifacts(
        merged_df=pd.DataFrame({"trade_date": pd.to_datetime(["2024-01-02"]), "sum_net_value": [1.0]}),
        stage=PortfolioStageResult(
            merged_df=pd.DataFrame({"trade_date": pd.to_datetime(["2024-01-02"]), "sum_net_value": [1.0]}),
            portfolio_orders_df=pd.DataFrame(),
            portfolio_fills_df=fills_df,
        ),
    )
    cfg = SimpleNamespace(
        run=SimpleNamespace(fast_pipeline=True, topn_candidate_factor=1.0),
        portfolio=SimpleNamespace(engine="broker"),
        paths=SimpleNamespace(
            signal_data=tmp_path / "signal_data",
            return_date=tmp_path / "return_date",
            return_date_with_returns=tmp_path / "return_date_with_returns",
            net_value_unique_date=tmp_path / "net_value_unique_date",
        ),
    )

    library._persist_library_outputs(artifacts, cfg)

    fills_path = tmp_path / "net_value_unique_date" / "portfolio_fills.csv"
    assert fills_path.exists()
    out_df = pd.read_csv(fills_path)
    assert out_df["order_id"].tolist() == ["order_2", "risk_1"]
    assert out_df["source"].tolist() == ["strategy", "risk"]


def test_run_single_clips_end_time_before_building_run_overrides(tmp_path, monkeypatch):
    library_root = tmp_path / "strategy_library"
    strategy_dir = library_root / "demo"
    strategy_dir.mkdir(parents=True, exist_ok=True)
    (strategy_dir / "strategy.py").write_text("STRATEGY_META = {}\n", encoding="utf-8")
    (strategy_dir / "config.ini").write_text(
        "[strategy]\nmodule = strategy.py\n",
        encoding="utf-8",
    )

    captured: dict[str, object] = {}
    monkeypatch.setattr(library, "LIBRARY_ROOT", library_root)
    monkeypatch.setattr(library, "get_config", lambda reload=True: object())
    monkeypatch.setattr(library, "_resolve_latest_backtest_end_time", lambda start_time: "20240228")
    monkeypatch.setattr(
        library,
        "build_library_run_overrides",
        lambda strat_cfg, output_root, date_overrides=None: captured.setdefault("date_overrides", date_overrides) or {},
    )
    monkeypatch.setattr(
        library,
        "execute_web_backtest",
        lambda **kwargs: SimpleNamespace(
            status="completed",
            error=None,
            meta={},
            run_result=None,
            artifacts=None,
        ),
    )

    result = library._run_single(
        "demo",
        date_overrides={"start_time": "20240201", "end_time": "20240315"},
    )

    assert result["status"] == "completed"
    assert captured["date_overrides"] == {"start_time": "20240201", "end_time": "20240228"}


def test_start_library_backtest_passes_per_strategy_date_overrides(monkeypatch):
    release = threading.Event()
    original_progress = _snapshot_progress()
    captured: list[tuple[str, object]] = []

    def fake_run_single(name: str, date_overrides=None) -> dict[str, object]:
        captured.append((name, date_overrides))
        release.wait(timeout=2)
        return {"name": name, "status": "completed", "duration_sec": 0.0}

    monkeypatch.setattr(library, "_run_single", fake_run_single)
    monkeypatch.setattr(library, "list_library", lambda: [{"name": "demo"}])
    library.reset_progress_state()

    try:
        started = library.start_library_backtest(
            ["demo"],
            date_overrides={"demo": {"start_time": "20240201", "end_time": "20240229"}},
        )
        assert started is True

        deadline = time.time() + 2
        while not captured and time.time() < deadline:
            time.sleep(0.01)

        assert captured == [("demo", {"start_time": "20240201", "end_time": "20240229"})]
    finally:
        release.set()
        deadline = time.time() + 2
        while library.is_running() and time.time() < deadline:
            time.sleep(0.01)
        library._progress_state.replace(original_progress)


def test_codex_focus_medium_frontier_ge2_is_registered_in_web_library():
    strategy_dir = library.LIBRARY_ROOT / "codex_focus_medium_frontier_ge2"
    cfg_path = strategy_dir / "config.ini"
    strategy_path = strategy_dir / "strategy.py"

    assert cfg_path.is_file()
    assert strategy_path.is_file()

    parser = configparser.ConfigParser(interpolation=None, inline_comment_prefixes=("#", ";"))
    parser.read(str(cfg_path), encoding="utf-8")
    assert parser.get("strategy", "module") == "strategy.py"
    assert parser.get("backtest", "end_time") == "20261231"

    catalog = library.get_library_catalog()
    entry = next(item for item in catalog["items"] if item["name"] == "codex_focus_medium_frontier_ge2")
    assert entry["module"] == "strategy.py"
    assert entry["family"] == "library"
    assert entry["local_source_file"] == "strategy.py"


@pytest.mark.parametrize(
    ("name", "expected_end", "expected_title", "buy_logic_snippet"),
    [
        (
            "codex_2024_2026_qualified_reclaim_chase",
            "20260602",
            "双段追击修复",
            "突破追击",
        ),
        (
            "codex_2024_now_ret400_win55_2x2",
            "20261231",
            "广度脉冲区间扩张",
            "成长板块全市场上涨广度",
        ),
        (
            "codex_chase_dd_control_breakout",
            "20260506",
            "回撤受控追涨突破",
            "强趋势回撤修复",
        ),
        (
            "codex_chase_momentum_breakout",
            "20261231",
            "动量追涨突破",
            "创 20 日新高",
        ),
        (
            "codex_fresh_accel_chase_breakout",
            "20261231",
            "新高加速追涨",
            "20 日高点突破",
        ),
        (
            "codex_net_mf_amount_pulse",
            "20261231",
            "主力净流入脉冲",
            "净流入金额",
        ),
        (
            "codex_post_burst_quiet_reclaim",
            "20261231",
            "爆发后静默修复",
            "近期爆发 K",
        ),
    ],
)
def test_unique_generated_strategies_are_registered_in_web_library(
    name: str,
    expected_end: str,
    expected_title: str,
    buy_logic_snippet: str,
):
    strategy_dir = library.LIBRARY_ROOT / name
    cfg_path = strategy_dir / "config.ini"
    strategy_path = strategy_dir / "strategy.py"
    generated_path = ROOT / "strategy_library" / "generated" / f"{name}.py"

    assert cfg_path.is_file()
    assert strategy_path.is_file()
    assert generated_path.is_file()
    assert strategy_path.read_bytes() == generated_path.read_bytes()

    parser = configparser.ConfigParser(interpolation=None, inline_comment_prefixes=("#", ";"))
    parser.read(str(cfg_path), encoding="utf-8")
    assert parser.get("strategy", "module") == "strategy.py"
    assert parser.get("backtest", "start_time") == "20240101"
    assert parser.get("backtest", "end_time") == expected_end

    catalog = library.get_library_catalog()
    entry = next(item for item in catalog["items"] if item["name"] == name)
    assert entry["module"] == "strategy.py"
    assert entry["family"] == "library"
    assert entry["local_source_file"] == "strategy.py"
    assert entry["title"] == expected_title
    assert buy_logic_snippet in entry["buy_logic"]


def test_codex_net_mf_amount_pulse_uses_mysql_amount_fields_in_web_library():
    name = "codex_net_mf_amount_pulse"
    strategy_dir = library.LIBRARY_ROOT / name
    cfg_path = strategy_dir / "config.ini"
    strategy_path = strategy_dir / "strategy.py"

    parser = configparser.ConfigParser(interpolation=None, inline_comment_prefixes=("#", ";"))
    parser.read(str(cfg_path), encoding="utf-8")

    assert parser.get("panel", "source") == "off"
    assert parser.get("mysql", "daily_fields") == "amount,net_mf_amount,pre_close,pct_chg"

    strategy_meta = library._extract_strategy_meta(strategy_path)
    assert strategy_meta["price_columns"] == [
        "trade_date",
        "stock_code",
        "open",
        "high",
        "low",
        "close",
        "volume",
        "amount",
        "net_mf_amount",
        "pre_close",
        "pct_chg",
    ]


def test_duplicate_generated_strategy_wrapper_is_cleaned_from_library():
    duplicate_name = "codex_v1_dd25_win53_2026_boost"

    assert not (ROOT / "strategy_library" / "generated" / f"{duplicate_name}.py").exists()
    assert not (library.LIBRARY_ROOT / duplicate_name).exists()

    from strategy_library import generated

    assert duplicate_name not in generated.__all__
    catalog = library.get_library_catalog()
    assert duplicate_name not in {item["name"] for item in catalog["items"]}


def test_bulk_0215_rsi_reclaim_is_registered_as_generated_strategy():
    strategy_dir = library.LIBRARY_ROOT / "bulk_0215_rsi_reclaim"
    cfg_path = strategy_dir / "config.ini"

    assert cfg_path.is_file()

    parser = configparser.ConfigParser(interpolation=None, inline_comment_prefixes=("#", ";"))
    parser.read(str(cfg_path), encoding="utf-8")
    assert parser.get("strategy", "module") == "strategy.py"
    assert parser.get("backtest", "end_time") == "20261231"

    catalog = library.get_library_catalog()
    entry = next(item for item in catalog["items"] if item["name"] == "bulk_0215_rsi_reclaim")
    assert entry["module"] == "strategy.py"
    assert entry["family"] == "library"
    assert entry["local_source_file"] == "strategy.py"
    assert entry["title"] == "RSI回踩修复"
    assert entry["style_label"] == "超跌修复型"
    assert "短周期 RSI 自低位上穿 32" in entry["buy_logic"]


def test_bulk_0212_rsi_reclaim_is_registered_as_generated_strategy():
    strategy_dir = library.LIBRARY_ROOT / "bulk_0212_rsi_reclaim"
    cfg_path = strategy_dir / "config.ini"

    assert cfg_path.is_file()

    parser = configparser.ConfigParser(interpolation=None, inline_comment_prefixes=("#", ";"))
    parser.read(str(cfg_path), encoding="utf-8")
    assert parser.get("strategy", "module") == "strategy.py"
    assert parser.get("backtest", "end_time") == "20261231"

    catalog = library.get_library_catalog()
    entry = next(item for item in catalog["items"] if item["name"] == "bulk_0212_rsi_reclaim")
    assert entry["module"] == "strategy.py"
    assert entry["family"] == "library"
    assert entry["local_source_file"] == "strategy.py"
    assert entry["title"] == "RSI回踩修复-短持版"
    assert entry["style_label"] == "超跌修复型"
    assert "成交量不弱于近 14 日均量" in entry["buy_logic"]
    assert "持有满 4 天" in entry["sell_logic"]


def test_bulk_0312_rsi_reclaim_is_registered_as_generated_strategy():
    strategy_dir = library.LIBRARY_ROOT / "bulk_0312_rsi_reclaim"
    cfg_path = strategy_dir / "config.ini"

    assert cfg_path.is_file()

    parser = configparser.ConfigParser(interpolation=None, inline_comment_prefixes=("#", ";"))
    parser.read(str(cfg_path), encoding="utf-8")
    assert parser.get("strategy", "module") == "strategy.py"
    assert parser.get("backtest", "end_time") == "20261231"

    catalog = library.get_library_catalog()
    entry = next(item for item in catalog["items"] if item["name"] == "bulk_0312_rsi_reclaim")
    assert entry["module"] == "strategy.py"
    assert entry["family"] == "library"
    assert entry["local_source_file"] == "strategy.py"
    assert entry["title"] == "RSI回踩修复-沪指突破择时"
    assert entry["style_label"] == "指数择时修复型"
    assert "上证指数突破近 28 日高点" in entry["buy_logic"]
    assert "持有满 4 天" in entry["sell_logic"]


def test_bulk_0315_rsi_reclaim_is_registered_as_generated_strategy():
    strategy_dir = library.LIBRARY_ROOT / "bulk_0315_rsi_reclaim"
    cfg_path = strategy_dir / "config.ini"

    assert cfg_path.is_file()

    parser = configparser.ConfigParser(interpolation=None, inline_comment_prefixes=("#", ";"))
    parser.read(str(cfg_path), encoding="utf-8")
    assert parser.get("strategy", "module") == "strategy.py"
    assert parser.get("backtest", "end_time") == "20261231"

    catalog = library.get_library_catalog()
    entry = next(item for item in catalog["items"] if item["name"] == "bulk_0315_rsi_reclaim")
    assert entry["module"] == "strategy.py"
    assert entry["family"] == "library"
    assert entry["local_source_file"] == "strategy.py"
    assert entry["title"] == "RSI回踩修复-创业板择时"
    assert entry["style_label"] == "指数择时修复型"
    assert "创业板指数 7 日均线站上 52 日均线" in entry["buy_logic"]
    assert "持有满 7 天" in entry["sell_logic"]


def test_bulk_0316_rsi_reclaim_is_registered_as_generated_strategy():
    strategy_dir = library.LIBRARY_ROOT / "bulk_0316_rsi_reclaim"
    cfg_path = strategy_dir / "config.ini"

    assert cfg_path.is_file()

    parser = configparser.ConfigParser(interpolation=None, inline_comment_prefixes=("#", ";"))
    parser.read(str(cfg_path), encoding="utf-8")
    assert parser.get("strategy", "module") == "strategy.py"
    assert parser.get("backtest", "end_time") == "20261231"
    assert parser.get("portfolio", "engine") == "legacy"

    catalog = library.get_library_catalog()
    entry = next(item for item in catalog["items"] if item["name"] == "bulk_0316_rsi_reclaim")
    assert entry["module"] == "strategy.py"
    assert entry["family"] == "library"
    assert entry["local_source_file"] == "strategy.py"
    assert entry["title"] == "RSI回踩修复-双持仓快切"
    assert entry["style_label"] == "超跌修复型"
    assert "3x2 组合分散持仓" in entry["buy_logic"]
    assert "持有满 3 天" in entry["sell_logic"]
