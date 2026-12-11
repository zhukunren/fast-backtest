from __future__ import annotations

import json
import sys
from collections import Counter
from pathlib import Path

import pytest

pytestmark = pytest.mark.integration

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tests_support.library_owners import library, patch_library
from tests_support.web_cache import publish_web_cache_fixture
from web.cache.management import prune_web_cache_generations
from web.domains.library import results
from web.insights import strategy_analysis
from web.server import app


def test_market_state_score_review_and_enhanced_compare_api(tmp_path, monkeypatch):
    library_root = tmp_path / "strategy_library"

    def write_strategy(name: str, net_values: list[float]) -> None:
        strategy_dir = library_root / name
        cache_dir = strategy_dir / "cache"
        cache_dir.mkdir(parents=True, exist_ok=True)
        (strategy_dir / "strategy.py").write_text("STRATEGY_META = {'top_n': 2}\n", encoding="utf-8")
        (strategy_dir / "config.ini").write_text(
            "[strategy]\nmodule = strategy.py\n[backtest]\nstart_time = 20240101\nend_time = 20240108\n",
            encoding="utf-8",
        )
        (cache_dir / "meta.json").write_text(
            json.dumps(
                {
                    "strategy_module": "strategy.py",
                    "backtest": {"start_time": "20240101", "end_time": "20240108"},
                    "extra": {"status": "completed"},
                    "result": {"cum_return": net_values[-1] / net_values[0] - 1.0},
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        dates = ["2024-01-02", "2024-01-03", "2024-01-04", "2024-01-05", "2024-01-08"]
        (cache_dir / "net_value.json").write_text(
            json.dumps(
                {
                    "dates": dates,
                    "net_value": net_values,
                    "benchmark_net_value": [1.0, 1.04, 1.02, 1.08, 1.01],
                    "benchmark_label": "Demo Benchmark",
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        (cache_dir / "trades.json").write_text(
            json.dumps(
                {
                    "records": [
                        {"trade_date": "2024-01-03", "stock_code": "AAA.SZ", "pnl": 0.04, "side": "sell"},
                        {"trade_date": "2024-01-05", "stock_code": "BBB.SZ", "pnl": -0.02, "side": "sell"},
                    ],
                    "execution_records": [
                        {"日期": "2024-01-03", "股票代码": "AAA.SZ", "方向": "卖出", "来源": "策略"},
                        {"日期": "2024-01-05", "股票代码": "BBB.SZ", "方向": "卖出", "来源": "风控"},
                    ],
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        (cache_dir / "daily_holdings.json").write_text(
            json.dumps(
                {
                    "dates": dates,
                    "holdings_by_date": {
                        "2024-01-03": [
                            {
                                "code": "AAA.SZ",
                                "name": "Alpha",
                                "holding_value": 2000.0,
                                "unrealized_pnl": 120.0,
                                "effective_position_ratio": 0.2,
                            }
                        ],
                        "2024-01-05": [
                            {
                                "code": "BBB.SZ",
                                "name": "Beta",
                                "holding_value": 1500.0,
                                "unrealized_pnl": -80.0,
                                "effective_position_ratio": 0.15,
                            }
                        ],
                    },
                    "summary_by_date": {
                        "2024-01-03": {"asset": 10000.0, "position_value": 2000.0},
                        "2024-01-05": {"asset": 10000.0, "position_value": 1500.0},
                    },
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        (cache_dir / "position_changes.json").write_text(
            json.dumps([{"trade_date": "2024-01-05", "reason": "risk"}], ensure_ascii=False), encoding="utf-8"
        )
        publish_web_cache_fixture(strategy_dir, flat_cache_dir=cache_dir, generation_id=f"fixture-{name}")

    write_strategy("demo_a", [1.0, 1.03, 1.01, 1.06, 1.04])
    write_strategy("demo_b", [1.0, 0.99, 1.0, 1.01, 1.02])
    patch_library(monkeypatch, "LIBRARY_ROOT", library_root)
    patch_library(monkeypatch, "_read_benchmark_daily", lambda *args, **kwargs: None)

    market_state = library.compute_library_market_state_analysis("demo_a")
    assert market_state is not None
    assert market_state["states"]["trend"]
    analysis = library.compute_library_strategy_analysis("demo_a")
    assert analysis is not None
    assert analysis["score"]["components"]["regime_robustness"] >= 0
    assert analysis["market_state"]["benchmark_label"] == "Demo Benchmark"
    review = library.compute_library_holding_trade_review("demo_a")
    assert review is not None
    assert review["overview"]["unique_stock_count"] == 2
    assert review["overview"]["risk_event_count"] == 1
    alpha_review = next(item for item in review["stocks"] if item["code"] == "AAA.SZ")
    assert alpha_review["latest_holding_value"] is None
    assert alpha_review["latest_unrealized_pnl"] is None
    assert alpha_review["realized_pnl"] is None
    assert alpha_review["realized_return_sum"] == 0.04
    assert alpha_review["total_pnl"] is None
    assert review["overview"]["position_change_count"] == 1
    assert "top_trades" not in review
    assert "daily_trades" not in review
    assert "position_changes" not in review
    compare = library.compute_enhanced_compare(["demo_a", "missing", "demo_b"])
    assert compare is not None
    assert compare["requested_names"] == ["demo_a", "missing", "demo_b"]
    assert compare["names"] == ["demo_a", "demo_b"]
    assert compare["omitted"] == ["missing"]
    assert compare["errors"] == [
        {"name": "missing", "code": "cache_unavailable", "message": "no current cache generation is available"}
    ]
    assert compare["evaluation_window"] == {
        "basis": "shared_daily_returns",
        "start_date": "2024-01-03",
        "end_date": "2024-01-08",
        "date_count": 4,
    }
    assert compare["correlation_matrix"]["names"] == ["demo_a", "demo_b"]
    assert len(compare["rankings"]) == 2

    with app.test_client() as client:
        response = client.get("/api/strategies/demo_a/review")
        assert response.status_code == 200
        payload = response.get_json()
        assert payload["overview"]["unique_stock_count"] == 2

        compare_response = client.get("/api/strategies/compare/enhanced?names=demo_a,missing,demo_b")
        assert compare_response.status_code == 200
        compare_payload = compare_response.get_json()
        assert compare_payload["omitted"] == ["missing"]
        assert compare_payload["errors"][0]["code"] == "cache_unavailable"
        assert compare_payload["correlation_matrix"]["names"] == ["demo_a", "demo_b"]
        assert len(compare_payload["rankings"]) == 2
        page = client.get("/api/strategies/compare/enhanced?names=demo_a,missing,demo_b&view=page").get_json()
        assert set(page["curves"]) == {"demo_a", "demo_b"}
        assert page["comparison"] == compare_payload


def test_enhanced_compare_keeps_zero_return_and_drawdown_as_real_values(tmp_path, monkeypatch):
    library_root = tmp_path / "strategy_library"
    for name, values in (("zero", [1.0, 1.0]), ("loss", [1.0, 0.9])):
        strategy_dir = library_root / name
        cache_dir = strategy_dir / "cache"
        cache_dir.mkdir(parents=True)
        (strategy_dir / "strategy.py").write_text("STRATEGY_META = {}\n", encoding="utf-8")
        (strategy_dir / "config.ini").write_text(
            "[strategy]\nmodule = strategy.py\n[backtest]\nstart_time = 20240101\nend_time = 20240103\n",
            encoding="utf-8",
        )
        (cache_dir / "meta.json").write_text(
            json.dumps(
                {
                    "strategy_module": "strategy.py",
                    "backtest": {"start_time": "20240101", "end_time": "20240103"},
                    "extra": {"status": "completed"},
                    "result": {"cum_return": values[-1] - 1.0, "max_drawdown": min(0.0, values[-1] - 1.0)},
                }
            ),
            encoding="utf-8",
        )
        (cache_dir / "net_value.json").write_text(
            json.dumps({"dates": ["2024-01-02", "2024-01-03"], "net_value": values}), encoding="utf-8"
        )
        publish_web_cache_fixture(strategy_dir, flat_cache_dir=cache_dir, generation_id=f"run-{name}")

    patch_library(monkeypatch, "LIBRARY_ROOT", library_root)
    patch_library(monkeypatch, "_read_benchmark_daily", lambda *args, **kwargs: None)

    result = library.compute_enhanced_compare(["zero", "loss"])

    assert result is not None
    assert result["best"]["return"]["name"] == "zero"
    assert result["best"]["drawdown"]["name"] == "zero"


@pytest.fixture
def staggered_curves(tmp_path, monkeypatch):
    library_root = tmp_path / "strategy_library"
    cases = {
        "early": (["2024-01-02", "2024-01-03", "2024-01-04"], [1.0, 1.0, 2.0]),
        "late": (["2024-01-03", "2024-01-04", "2024-01-05"], [2.0, 2.0, 2.0]),
    }
    for name, (dates, values) in cases.items():
        strategy_dir = library_root / name
        cache_dir = strategy_dir / "cache"
        cache_dir.mkdir(parents=True)
        (strategy_dir / "strategy.py").write_text("STRATEGY_META = {}\n", encoding="utf-8")
        (strategy_dir / "config.ini").write_text(
            "[strategy]\nmodule = strategy.py\n[backtest]\nstart_time = 20240101\nend_time = 20240105\n",
            encoding="utf-8",
        )
        (cache_dir / "meta.json").write_text(
            json.dumps(
                {
                    "strategy_module": "strategy.py",
                    "backtest": {"start_time": "20240101", "end_time": "20240105"},
                    "extra": {"status": "completed"},
                }
            ),
            encoding="utf-8",
        )
        (cache_dir / "net_value.json").write_text(json.dumps({"dates": dates, "net_value": values}), encoding="utf-8")
        publish_web_cache_fixture(strategy_dir, flat_cache_dir=cache_dir, generation_id=f"run-{name}")

    patch_library(monkeypatch, "LIBRARY_ROOT", library_root)
    patch_library(monkeypatch, "_read_benchmark_daily", lambda *args, **kwargs: None)
    return library_root


@pytest.fixture
def nav_reads(monkeypatch):
    reads = Counter()
    original = results._read_snapshot_artifact

    def read(snapshot, filename):
        if filename == "net_value.json":
            reads[snapshot.generation_id] += 1
        return original(snapshot, filename)

    monkeypatch.setattr(results, "_read_snapshot_artifact", read)
    return reads


def test_enhanced_compare_excludes_unpaired_first_observation_from_daily_returns(staggered_curves, nav_reads):
    result = library.compute_enhanced_compare(["early", "late"])

    assert result is not None
    assert nav_reads == {"run-early": 1, "run-late": 1}
    assert result["equal_weight"]["dates"] == ["2024-01-04"]
    assert result["equal_weight"]["net_value"] == [1.5]
    assert result["evaluation_window"] == {
        "basis": "shared_daily_returns",
        "start_date": "2024-01-04",
        "end_date": "2024-01-04",
        "date_count": 1,
    }
    assert result["correlation_matrix"]["values"][0][1] is None


def test_compare_page_returns_curves_when_scoring_fails(staggered_curves, monkeypatch, nav_reads):
    def failed(*args, **kwargs):
        raise RuntimeError("scoring test diagnostic")

    monkeypatch.setattr(strategy_analysis, "analyze_strategy_curve", failed)
    with app.test_client() as client:
        response = client.get("/api/strategies/compare/enhanced?names=early,late&view=page")
    assert response.status_code == 200
    page = response.get_json()
    assert page["curves"]["early"]["net_value"] == [1.0, 1.0, 2.0]
    assert page["curves"]["late"]["net_value"] == [2.0, 2.0, 2.0]
    assert page["generations"] == {"early": "run-early", "late": "run-late"}
    assert page["comparison"] is None and page["score_error"]
    assert "scoring test diagnostic" not in page["score_error"]
    assert nav_reads == {"run-early": 1, "run-late": 1}


def test_comparison_page_and_score_retry_follow_the_selected_generations(staggered_curves, nav_reads, monkeypatch):
    endpoint = "/api/strategies/compare/enhanced"
    names = {"names": "early,late"}
    pinned = {**names, "generation": ["run-early", "run-late"]}
    with app.test_client() as client:
        before = client.get(endpoint, query_string=names).get_json()
        early = staggered_curves / "early"
        (early / "config.ini").write_text(
            "[strategy]\nmodule = strategy.py\n[backtest]\nstart_time = 20240101\nend_time = 20240106\n",
            encoding="utf-8",
        )
        (early / "cache/net_value.json").write_text(
            '{"dates":["2024-01-02","2024-01-03","2024-01-04"],"net_value":[1.0,1.0,4.0]}', encoding="utf-8"
        )
        publish_web_cache_fixture(early, generation_id="run-new-early")
        refreshed = client.get(endpoint, query_string=names).get_json()
        assert refreshed["equal_weight"] != before["equal_weight"]
        assert (
            client.get(endpoint, query_string={**names, "generation": ["run-new-early", "run-late"]}).get_json()
            == refreshed
        )
        latest = client.get(endpoint, query_string={**names, "view": "page"}).get_json()
        assert latest["curves"]["early"]["net_value"][-1] == 4.0
        assert latest["comparison"] is None and "不一致" in latest["score_error"]

        nav_reads.clear()
        page = client.get(endpoint, query_string={**pinned, "view": "page"}).get_json()
        assert nav_reads == {"run-early": 1, "run-late": 1}
        assert page["generations"] == {"early": "run-early", "late": "run-late"}
        assert page["curves"]["early"]["net_value"][-1] == 2.0
        assert page["comparison"] == before and page["score_error"] is None
        nav_reads.clear()
        assert client.get(endpoint, query_string=pinned).get_json() == before
        assert nav_reads == {"run-early": 1, "run-late": 1}
        assert client.get(endpoint, query_string={**names, "generation": ["run-early"]}).status_code == 400

        analyze = strategy_analysis.analyze_strategy_curve

        def prune_after_analysis(name, snapshot, curve):
            result = analyze(name, snapshot, curve)
            if name == "early":
                prune_web_cache_generations(early, keep_last=0, apply=True)
            return result

        monkeypatch.setattr(strategy_analysis, "analyze_strategy_curve", prune_after_analysis)
        removed = client.get(endpoint, query_string={**pinned, "view": "page"}).get_json()
        assert removed["curves"]["early"] == page["curves"]["early"]
        assert removed["comparison"] is None and "刷新" in removed["score_error"]
        assert client.get(endpoint, query_string=pinned).status_code == 409
