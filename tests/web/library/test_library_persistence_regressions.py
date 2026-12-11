from __future__ import annotations

import configparser
import hashlib
import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pandas as pd
import pytest

pytestmark = pytest.mark.integration

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backtest.result import CurveMetrics
from tests.support.library_owners import library, patch_library
from tests.support.run_result_factory import curve_result, ledger_execution
from tests.support.strategy_inventory import active_web_strategy_names
from web.cache.generation import resolve_current_web_cache
from web.domains.library.catalog_entry import build_library_entry
from web.library import cache_publication as library_cache_publication
from web.library import metadata as library_metadata
from web.library import runtime as library_runtime


def _assert_llm_description_is_source_bound(strategy_dir: Path, entry: dict) -> None:
    manifest_path = strategy_dir / "strategy_description.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    config = library_metadata._parse_strategy_config(strategy_dir / "config.ini")
    source_path = library_metadata._resolve_library_strategy_file(strategy_dir, config.get("strategy.module", ""))

    assert source_path is not None
    assert entry["description_status"] == "verified"
    assert entry["strategy_description"] == manifest
    assert manifest["authoring"]["method"] == "llm_source_review"
    assert manifest["source"]["sha256"] == hashlib.sha256(source_path.read_bytes()).hexdigest()
    assert entry["buy_logic"] == manifest["profile"]["buy_logic"]
    assert entry["sell_logic"] == manifest["profile"]["sell_logic"]


def test_run_single_writes_result_metrics_into_cached_meta(tmp_path, monkeypatch):
    library_root = tmp_path / "strategy_library"
    strategy_dir = library_root / "demo"
    strategy_dir.mkdir(parents=True, exist_ok=True)
    (strategy_dir / "strategy.py").write_text("STRATEGY_META = {}\n", encoding="utf-8")
    (strategy_dir / "config.ini").write_text("[strategy]\nmodule = strategy.py\n", encoding="utf-8")

    captured: dict[str, object] = {}
    fake_result = curve_result(
        equity_curve=pd.DataFrame({"sum_net_value": [1.23]}),
        metrics=CurveMetrics(
            final_net_value=1.23,
            max_drawdown=0.12,
            actual_segment_trade_count=7,
            actual_segment_avg_trade_return=0.015,
            actual_segment_win_rate=0.571,
        ),
        duration_sec=8.5,
    )

    patch_library(monkeypatch, "LIBRARY_ROOT", library_root)
    patch_library(monkeypatch, "get_config", lambda reload=True: object())
    patch_library(monkeypatch, "_resolve_latest_backtest_end_time", lambda start_time: "20240131")
    patch_library(monkeypatch, "build_library_run_overrides", lambda strat_cfg, output_root, date_overrides=None: {})
    patch_library(
        monkeypatch,
        "execute_web_backtest",
        lambda **kwargs: SimpleNamespace(
            status="completed",
            error=None,
            meta={"run_id": "demo_run", "extra": {"status": "running"}},
            run_result=fake_result,
        ),
    )
    patch_library(
        monkeypatch,
        "_publish_cache",
        lambda run_result, meta, strategy_dir, **kwargs: captured.update(
            {"run_result": run_result, "meta": meta, "strategy_dir": strategy_dir}
        ),
    )

    result = library._run_single("demo")

    assert captured["run_result"] is fake_result
    meta = captured["meta"]
    assert (result["status"], meta["extra"]["status"]) == ("completed", "completed")
    assert meta["result"]["final_net_value"] == 1.23
    assert round(meta["result"]["cum_return"], 6) == 0.23
    assert meta["result"]["max_drawdown"] == 0.12
    assert meta["result"]["actual_segment_trade_count"] == 7
    assert meta["result"]["actual_segment_avg_trade_return"] == 0.015
    assert meta["result"]["actual_segment_win_rate"] == 0.571


def test_run_single_records_duration_for_missing_strategy_module(tmp_path, monkeypatch):
    library_root = tmp_path / "strategy_library"
    strategy_dir = library_root / "missing_module"
    strategy_dir.mkdir(parents=True)
    (strategy_dir / "config.ini").write_text("[strategy]\n", encoding="utf-8")

    first_time = True

    def fake_time() -> float:
        nonlocal first_time
        if first_time:
            first_time = False
            return 100.0
        return 101.234

    monkeypatch.setattr(library_runtime.time, "time", fake_time)
    monkeypatch.setattr(library_cache_publication, "_write_failure_cache", lambda *args, **kwargs: None)
    patch_library(monkeypatch, "LIBRARY_ROOT", library_root)

    result = library._run_single("missing_module")

    assert result["status"] == "failed"
    assert result["error"] == "config.ini missing strategy.module"
    assert result["duration_sec"] == 1.23


def test_export_cache_skips_malformed_curve_without_sum_net_value(tmp_path):
    result = curve_result(equity_curve=pd.DataFrame({"trade_date": ["2024-01-02"], "utilization_rate": [0.0]}))
    cache_dir = tmp_path / "cache"

    library_cache_publication._export_cache(result, {"extra": {"status": "completed"}}, cache_dir)

    assert (cache_dir / "meta.json").is_file()
    assert not (cache_dir / "net_value.json").exists()


def test_export_cache_does_not_materialize_nonfinite_sparkline(tmp_path):
    result = curve_result(equity_curve=pd.DataFrame({"trade_date": ["2024-01-02"], "sum_net_value": [float("nan")]}))
    cache_dir = tmp_path / "cache"

    library_cache_publication._export_cache(result, {"extra": {"status": "no_signal"}}, cache_dir)

    meta_text = (cache_dir / "meta.json").read_text(encoding="utf-8")
    assert "NaN" not in meta_text
    assert "Infinity" not in meta_text
    assert json.loads(meta_text)["sparkline"] is None
    assert not (cache_dir / "net_value.json").exists()


# Failure cache/current lifecycle coverage lives in
# test_library_failure_cache_lifecycle.py.
#
# Keep this legacy persistence file focused on successful publication paths.


def test_rerun_publishes_its_own_results_and_keeps_the_previous_generation(tmp_path, monkeypatch):
    from web.server import app

    strategy_dir = tmp_path / "demo"
    strategy_dir.mkdir()
    (strategy_dir / "strategy.py").write_text("STRATEGY_META = {}\n", encoding="utf-8")
    (strategy_dir / "config.ini").write_text(
        "[strategy]\nmodule = strategy.py\n[backtest]\nstart_time = 20240101\nend_time = 20240103\n", encoding="utf-8"
    )
    patch_library(monkeypatch, "LIBRARY_ROOT", tmp_path)
    dates = pd.to_datetime(["2024-01-02", "2024-01-03"])
    benchmark = pd.DataFrame({"trade_date": dates, "close": [10.0, 10.0]})
    patch_library(monkeypatch, "_read_benchmark_daily", lambda *args, **kwargs: benchmark)
    window = {"start_time": "20240101", "end_time": "20240103"}

    def publish(run_id, nav, stock_code):
        curve = pd.DataFrame({"trade_date": dates, "sum_net_value": [1.0, nav]})
        fills = pd.DataFrame(
            [{"trade_date": dates[0], "stock_code": stock_code, "side": "buy", "qty": 100, "price": 10}]
        )
        execution = SimpleNamespace(
            status="completed",
            error=None,
            meta={"run_id": run_id, "data_identity": {"manifest_hash": "same-panel"}},
            run_result=curve_result(
                run_id=run_id,
                engine_id="broker",
                equity_curve=curve,
                execution=ledger_execution(equity_curve=curve, fills_df=fills),
            ),
            outcome=None,
        )
        monkeypatch.setattr(library_runtime, "execute_web_backtest", lambda **kwargs: execution)
        outcome = library_runtime.run_library_strategy("demo", preflight_window=window)
        assert outcome["status"] == "completed", outcome["error"]

    publish("run-a", 1.1, "000001.SZ")
    publish("run-b", 0.9, "000002.SZ")
    snapshot = resolve_current_web_cache(strategy_dir)
    catalog_entry = library.get_library_catalog()["items"][0]
    assert snapshot.generation_id == "run-b"
    assert snapshot.manifest["summary"]["artifact_count"] >= 2
    stored_meta = json.loads(snapshot.artifact_path("meta.json").read_text(encoding="utf-8"))
    assert stored_meta["result"]["final_net_value"] == 0.9
    assert catalog_entry["cache_status"] == "valid"
    assert catalog_entry["cache_generation_id"] == "run-b"
    base = "/api/strategies/demo/"
    with app.test_client() as client:
        history = client.get(base + "generations").get_json()
        assert history["current"] == "run-b"
        assert {item["generation_id"] for item in history["items"]} == {"run-a", "run-b"}
        evaluation_ids = []
        for query, run_id, nav, code in (
            ({}, "run-b", 0.9, "000002.SZ"),
            ({"generation": "run-a"}, "run-a", 1.1, "000001.SZ"),
        ):
            curve = client.get(base + "net_value", query_string=query).get_json()
            assert curve["net_value"] == [1.0, nav]
            assert curve["excess_net_value"] == [1.0, nav]
            assert curve["schema_version"] == 2
            detail = client.get(base + "detail", query_string=query).get_json()
            assert (detail["run_id"], detail["result"]["final_net_value"]) == (run_id, nav)
            assert "cache_projection" not in detail
            evaluation_ids.append(detail["evaluation_id"])
            trades = client.get(base + "trades/records", query_string=query).get_json()
            assert trades["generation_id"] == run_id
            assert [fill["股票代码"] for fill in trades["execution_records"]] == [code]
            historical = client.get(base + f"generations/{run_id}").get_json()
            assert historical["curve"]["net_value"] == [1.0, nav]
        assert evaluation_ids[0] and evaluation_ids[0] == evaluation_ids[1]


def test_run_single_treats_config_equivalent_date_overrides_as_default_generation(tmp_path, monkeypatch):
    """A dialog-filled configured window must activate the new current cache."""
    library_root = tmp_path / "strategy_library"
    strategy_dir = library_root / "demo"
    strategy_dir.mkdir(parents=True)
    (strategy_dir / "strategy.py").write_text("STRATEGY_META = {}\n", encoding="utf-8")
    (strategy_dir / "config.ini").write_text(
        "[strategy]\nmodule = strategy.py\n[backtest]\nstart_time = 20240101\nend_time = 20240131\n", encoding="utf-8"
    )
    equity_curve = pd.DataFrame(
        {"trade_date": pd.to_datetime(["2024-01-30", "2024-01-31"]), "sum_net_value": [1.0, 1.1]}
    )
    fake_result = curve_result(
        run_id="configured-window-run", equity_curve=equity_curve, execution=ledger_execution(equity_curve=equity_curve)
    )

    patch_library(monkeypatch, "LIBRARY_ROOT", library_root)
    patch_library(monkeypatch, "get_config", lambda reload=True: object())
    patch_library(monkeypatch, "_resolve_latest_backtest_end_time", lambda start_time: "20240131")
    patch_library(monkeypatch, "_persist_library_outputs", lambda *args, **kwargs: None)
    patch_library(monkeypatch, "_read_benchmark_daily", lambda *args, **kwargs: None)
    patch_library(
        monkeypatch,
        "execute_web_backtest",
        lambda **kwargs: SimpleNamespace(
            status="completed",
            error=None,
            meta={"run_id": "configured-window-run", "extra": {"status": "running"}},
            run_result=fake_result,
            outcome=None,
        ),
    )

    result = library._run_single("demo", date_overrides={"start_time": "20240101", "end_time": "20240131"})

    assert result["status"] == "completed"
    snapshot = resolve_current_web_cache(strategy_dir)
    assert snapshot.generation_id == "configured-window-run"
    entry = library.get_library_catalog()["items"][0]
    assert entry["cache_status"] == "valid"
    assert entry["status"] == "completed"


def test_run_single_publishes_custom_date_success_as_current_generation(tmp_path, monkeypatch):
    library_root = tmp_path / "strategy_library"
    strategy_dir = library_root / "demo"
    strategy_dir.mkdir(parents=True)
    (strategy_dir / "strategy.py").write_text("STRATEGY_META = {}\n", encoding="utf-8")
    (strategy_dir / "config.ini").write_text(
        "[strategy]\nmodule = strategy.py\n[backtest]\nstart_time = 20240101\nend_time = 20241231\n", encoding="utf-8"
    )
    equity_curve = pd.DataFrame(
        {"trade_date": pd.to_datetime(["2024-02-28", "2024-02-29"]), "sum_net_value": [1.0, 1.1]}
    )
    fake_result = curve_result(
        run_id="custom-window-run", equity_curve=equity_curve, execution=ledger_execution(equity_curve=equity_curve)
    )

    patch_library(monkeypatch, "LIBRARY_ROOT", library_root)
    patch_library(monkeypatch, "get_config", lambda reload=True: object())
    patch_library(monkeypatch, "_resolve_latest_backtest_end_time", lambda start_time: "20241231")
    patch_library(monkeypatch, "_persist_library_outputs", lambda *args, **kwargs: None)
    patch_library(monkeypatch, "_read_benchmark_daily", lambda *args, **kwargs: None)
    patch_library(
        monkeypatch,
        "execute_web_backtest",
        lambda **kwargs: SimpleNamespace(
            status="completed",
            error=None,
            meta={"run_id": "custom-window-run", "extra": {"status": "running"}},
            run_result=fake_result,
            outcome=None,
        ),
    )

    result = library._run_single("demo", date_overrides={"start_time": "20240201", "end_time": "20240229"})

    assert result["status"] == "completed"
    snapshot = resolve_current_web_cache(strategy_dir)
    assert snapshot.generation_id == "custom-window-run"
    entry = library.get_library_catalog()["items"][0]
    assert entry["cache_status"] == "valid"
    assert entry["status"] == "completed"
    assert entry["cache_generation_id"] == "custom-window-run"
    assert entry["cache_date_source"] == "override"
    assert entry["evaluation_identity"]["run_kind"] == "ad_hoc"
    assert entry["evaluation_identity"]["default_eligible"] is False
    assert entry["latest_attempt_activated"] is True
    assert entry["latest_attempt_generation_id"] == "custom-window-run"


def test_export_cache_removes_stale_payload_files_when_new_run_has_no_payloads(tmp_path, monkeypatch):
    cache_dir = tmp_path / "cache"
    cache_dir.mkdir()
    for filename in ("net_value.json", "trades.json", "daily_holdings.json", "positions.json", "position_changes.json"):
        (cache_dir / filename).write_text('{"stale": true}', encoding="utf-8")

    run_result = curve_result()

    patch_library(monkeypatch, "build_net_value_payload", lambda artifacts_arg: None)
    patch_library(monkeypatch, "build_trades_payload", lambda artifacts_arg: {})
    patch_library(monkeypatch, "build_daily_holdings_payload", lambda run_result_arg, *, initial_asset_hint=None: None)
    patch_library(monkeypatch, "build_positions_cache_payload", lambda artifacts_arg: None)
    patch_library(monkeypatch, "build_position_changes_payload", lambda artifacts_arg: None)
    library._export_cache(run_result, {"strategy_module": "strategy_library.builtin.demo"}, cache_dir)

    assert (cache_dir / "meta.json").is_file()
    assert not (cache_dir / "net_value.json").exists()
    assert not (cache_dir / "trades.json").exists()
    assert not (cache_dir / "daily_holdings.json").exists()
    assert not (cache_dir / "positions.json").exists()
    assert not (cache_dir / "position_changes.json").exists()


def test_run_single_passes_resolved_output_config_to_publication(tmp_path, monkeypatch):
    library_root = tmp_path / "strategy_library"
    strategy_dir = library_root / "demo"
    strategy_dir.mkdir(parents=True, exist_ok=True)
    (strategy_dir / "strategy.py").write_text("STRATEGY_META = {}\n", encoding="utf-8")
    (strategy_dir / "config.ini").write_text("[strategy]\nmodule = strategy.py\n", encoding="utf-8")

    cfg = SimpleNamespace(run=SimpleNamespace())
    fake_result = curve_result(equity_curve=pd.DataFrame({"sum_net_value": [1.0]}), duration_sec=1.0)
    captured: dict[str, object] = {}

    patch_library(monkeypatch, "LIBRARY_ROOT", library_root)
    patch_library(monkeypatch, "get_config", lambda reload=True: object())
    patch_library(monkeypatch, "_resolve_latest_backtest_end_time", lambda start_time: "20240131")
    patch_library(monkeypatch, "build_library_run_overrides", lambda strat_cfg, output_root, date_overrides=None: {})
    patch_library(
        monkeypatch,
        "execute_web_backtest",
        lambda **kwargs: SimpleNamespace(
            status="completed",
            error=None,
            meta={"extra": {"status": "running"}},
            run_result=fake_result,
            outcome=SimpleNamespace(ctx=SimpleNamespace(cfg=cfg)),
        ),
    )
    patch_library(
        monkeypatch,
        "_publish_cache",
        lambda run_result, meta, strategy_dir, *, output_cfg: captured.update(
            {"run_result": run_result, "cfg": output_cfg}
        ),
    )

    result = library._run_single("demo")

    assert result["status"] == "completed"
    assert captured["run_result"] is fake_result
    assert captured["cfg"] is cfg


def test_run_single_does_not_publish_success_cache_when_output_persistence_fails(tmp_path, monkeypatch):
    library_root = tmp_path / "strategy_library"
    strategy_dir = library_root / "demo"
    strategy_dir.mkdir(parents=True, exist_ok=True)
    (strategy_dir / "strategy.py").write_text("STRATEGY_META = {}\n", encoding="utf-8")
    (strategy_dir / "config.ini").write_text("[strategy]\nmodule = strategy.py\n", encoding="utf-8")
    fake_result = curve_result(equity_curve=pd.DataFrame({"sum_net_value": [1.0]}), duration_sec=1.0)
    cfg = SimpleNamespace(
        paths=SimpleNamespace(
            **{name: tmp_path / "output" / name for name in library_cache_publication._OUTPUT_PATH_NAMES}
        )
    )
    published: list[object] = []
    failures: list[str] = []

    patch_library(monkeypatch, "LIBRARY_ROOT", library_root)
    patch_library(monkeypatch, "get_config", lambda reload=True: object())
    patch_library(monkeypatch, "_resolve_latest_backtest_end_time", lambda start_time: "20240131")
    patch_library(monkeypatch, "build_library_run_overrides", lambda *args, **kwargs: {})
    patch_library(
        monkeypatch,
        "execute_web_backtest",
        lambda **kwargs: SimpleNamespace(
            status="completed",
            error=None,
            meta={},
            run_result=fake_result,
            outcome=SimpleNamespace(ctx=SimpleNamespace(cfg=cfg)),
        ),
    )
    patch_library(
        monkeypatch,
        "_persist_library_outputs",
        lambda *args, **kwargs: (_ for _ in ()).throw(OSError("disk unavailable")),
    )
    monkeypatch.setattr(
        library_cache_publication, "install_prepared_web_cache", lambda prepared: published.append(prepared)
    )
    monkeypatch.setattr(
        library_cache_publication, "_write_failure_cache", lambda _name, **kwargs: failures.append(str(kwargs["error"]))
    )

    result = library._run_single("demo")

    assert result["status"] == "failed"
    assert "disk unavailable" in str(result["error"])
    assert published == []
    assert failures == ["disk unavailable"]


def test_persist_library_outputs_writes_broker_fill_files(tmp_path):
    fills_df = pd.DataFrame(
        [
            {
                "order_id": "order_2",
                "trade_date": "2024-01-03",
                "stock_code": "AAA.SZ",
                "side": "buy",
                "qty": 100,
                "source": "strategy",
            }
        ]
    )
    risk_fills_df = pd.DataFrame(
        [
            {
                "order_id": "risk_1",
                "trade_date": "2024-01-04",
                "stock_code": "AAA.SZ",
                "side": "sell",
                "qty": 20,
                "source": "risk",
            }
        ]
    )
    equity_curve = pd.DataFrame({"trade_date": pd.to_datetime(["2024-01-02"]), "sum_net_value": [1.0]})
    run_result = curve_result(
        engine_id="broker",
        equity_curve=equity_curve,
        execution=ledger_execution(equity_curve=equity_curve, fills_df=fills_df, risk_fills_df=risk_fills_df),
    )
    cfg = SimpleNamespace(
        run=SimpleNamespace(topn_candidate_factor=1.0),
        portfolio=SimpleNamespace(engine="broker"),
        paths=SimpleNamespace(
            signal_data=tmp_path / "signal_data",
            stock_data=tmp_path / "stock_data",
            trade_data=tmp_path / "trade_data",
            return_date=tmp_path / "return_date",
            return_date_with_returns=tmp_path / "return_date_with_returns",
            net_value_unique_date=tmp_path / "net_value_unique_date",
        ),
    )

    library._persist_library_outputs(run_result, cfg)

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
    (strategy_dir / "config.ini").write_text("[strategy]\nmodule = strategy.py\n", encoding="utf-8")

    captured: dict[str, object] = {}
    patch_library(monkeypatch, "LIBRARY_ROOT", library_root)
    patch_library(monkeypatch, "get_config", lambda reload=True: object())
    patch_library(monkeypatch, "_resolve_latest_backtest_end_time", lambda start_time: "20240228")
    patch_library(
        monkeypatch,
        "build_library_run_overrides",
        lambda strat_cfg, output_root, date_overrides=None: captured.setdefault("date_overrides", date_overrides) or {},
    )
    patch_library(
        monkeypatch,
        "execute_web_backtest",
        lambda **kwargs: SimpleNamespace(status="completed", error=None, meta={}, run_result=None, artifacts=None),
    )

    result = library._run_single("demo", date_overrides={"start_time": "20240201", "end_time": "20240315"})

    assert result["status"] == "completed"
    assert captured["date_overrides"] == {"start_time": "20240201", "end_time": "20240228"}


@pytest.mark.parametrize("name", sorted(active_web_strategy_names(ROOT), key=str.casefold))
def test_current_strategies_are_registered_with_owned_source_and_metadata(name: str):
    strategy_dir = library.LIBRARY_ROOT / name
    cfg_path = strategy_dir / "config.ini"
    parser = configparser.ConfigParser(interpolation=None, inline_comment_prefixes=("#", ";"))
    parser.read(cfg_path, encoding="utf-8")
    module = parser.get("strategy", "module")
    source = library_metadata._resolve_library_strategy_file(strategy_dir, module)
    assert source is not None and source.is_relative_to(ROOT / "strategy_library"), name
    entry = build_library_entry(strategy_dir)
    assert entry["module"] == module
    assert entry["family"] == library_metadata._family_info(module)[0]
    assert entry["source_file"] == source.relative_to(ROOT).as_posix()
    assert entry["start_time"] == parser.get("backtest", "start_time").replace("-", "")
    assert entry["end_time"] == parser.get("backtest", "end_time").replace("-", "")
    _assert_llm_description_is_source_bound(strategy_dir, entry)
