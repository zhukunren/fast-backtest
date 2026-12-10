from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pandas as pd
import pytest
from flask import Flask

from core.contracts.artifacts import ARTIFACT_SCHEMA_VERSION, artifact_schema_fields
from web.cache.generation import publish_web_cache_generation, web_cache_current_pointer_path
from web.research import history as research_history
from web.research.routes import create_research_blueprint

pytestmark = pytest.mark.unit


def publish(root: Path, owner: Path, generation: str, timestamp: str, *, failed: bool = False):
    staging = root / generation
    staging.mkdir()
    meta = {
        **artifact_schema_fields("run_metadata", ARTIFACT_SCHEMA_VERSION),
        "run_id": generation,
        "timestamp": timestamp,
        "extra": {"status": "failed" if failed else "completed"},
        "evaluation_identity": {
            "resolved_config": {
                "portfolio": {"engine": "slot", "max_positions": 3},
                "mysql": {"password": "never-public"},
            },
            "strategy": {"source": {"sha256": "a" * 64}},
        },
    }
    (staging / "meta.json").write_text(json.dumps(meta), encoding="utf-8")
    if not failed:
        curve = {
            **artifact_schema_fields("net_value", ARTIFACT_SCHEMA_VERSION),
            "dates": ["2024-01-02", "2024-01-03", "2024-01-04"],
            "net_value": [1.0, 1.1, 1.02],
        }
        trades = {
            **artifact_schema_fields("trades", ARTIFACT_SCHEMA_VERSION),
            "execution_columns": ["日期", "股票代码", "方向", "股数", "成交价"],
            "execution_records": [
                {"日期": "2024-01-04", "股票代码": "300001.SZ", "方向": "卖出", "股数": 100, "成交价": 11.0},
                {"日期": "2024-01-02", "股票代码": "300001.SZ", "方向": "买入", "股数": 200, "成交价": 10.0},
                {"日期": "2024-01-02", "股票代码": "300002.SZ", "方向": "买入", "股数": 100, "成交价": 20.0},
            ],
            "order_records": [{"日期": "2024-01-03", "股票代码": "300001.SZ", "方向": "买入", "状态": "已拒绝"}],
        }
        for filename, payload in (("net_value.json", curve), ("trades.json", trades)):
            (staging / filename).write_text(json.dumps(payload), encoding="utf-8")
    return publish_web_cache_generation(owner, generation, staging)


@pytest.fixture
def history_client(tmp_path, monkeypatch):
    owner = tmp_path / "library" / "alpha"
    owner.mkdir(parents=True)
    (owner / "config.ini").write_text("[strategy]\nmodule = strategy.py\n", encoding="utf-8")
    publish(tmp_path, owner, "z-old", "2024-01-01T10:00:00")
    publish(tmp_path, owner, "a-new", "2024-02-01T10:00:00")
    publish(tmp_path, owner, "failed-current", "2024-03-01T10:00:00", failed=True)
    app = Flask(__name__)
    app.register_blueprint(create_research_blueprint(lambda: owner.parent, lambda name: name == "alpha"))
    monkeypatch.setattr(
        research_history,
        "load_stock_prices",
        lambda *args: {"bars": [], "price_adjustment": "source_native", "data_as_of": "2024-01-04"},
    )
    return app.test_client(), owner


def test_history_sorts_by_time_excludes_failed_and_preserves_current(history_client):
    client, owner = history_client
    before = web_cache_current_pointer_path(owner).read_bytes()
    response = client.get("/api/strategies/alpha/generations")
    payload = response.get_json()
    assert [item["generation_id"] for item in payload["items"]] == ["failed-current", "a-new", "z-old"]
    assert payload["items"][0]["status"] == "unavailable"
    assert payload["items"][1]["data_hash"] == ""
    assert b"never-public" not in response.data and b"mysql" not in response.data
    detail = client.get("/api/strategies/alpha/generations/z-old").get_json()
    assert detail["curve"]["net_value"] == [1.0, 1.1, 1.02]
    assert web_cache_current_pointer_path(owner).read_bytes() == before


def test_corrupt_generation_fails_closed(history_client):
    client, owner = history_client
    files = sorted(owner.glob("web_cache/artifact_generations/*/generations/z-old/cache/net_value.json"))
    files[0].write_text("{}", encoding="utf-8")
    assert client.get("/api/strategies/alpha/generations/z-old").status_code == 404
    assert client.get("/api/strategies/alpha/generations").get_json()["invalid_count"] == 1
    assert client.get("/api/strategies/missing/generations").status_code == 404


def test_stock_markers_are_pinned_sorted_actual_fills_and_bounded(history_client):
    client, owner = history_client
    before = web_cache_current_pointer_path(owner).read_bytes()
    url = "/api/strategies/alpha/generations/z-old/stocks/300001.SZ"
    response = client.get(url + "?start=2024-01-02&end=2024-01-04")
    assert response.status_code == 200
    payload = response.get_json()
    assert payload["generation_id"] == "z-old"
    assert [(row["date"], row["side"]) for row in payload["executions"]] == [
        ("2024-01-02", "buy"),
        ("2024-01-04", "sell"),
    ]
    assert payload["executions"][0]["shares"] == 200
    assert web_cache_current_pointer_path(owner).read_bytes() == before
    assert client.get(url + "?start=2024-01-04&end=2024-01-02").status_code == 400
    assert client.get(url + "?start=2000-01-01&end=2024-01-02").status_code == 400
    assert client.get(url).status_code == 400


def test_stock_missing_panel_is_explicit_and_missing_generation_does_not_fallback(history_client, monkeypatch):
    client, _ = history_client

    def fail(*args):
        raise RuntimeError("private filesystem detail")

    monkeypatch.setattr(research_history, "load_stock_prices", fail)
    url = "/api/strategies/alpha/generations/z-old/stocks/300001.SZ?start=2024-01-02&end=2024-01-04"
    response = client.get(url)
    assert response.status_code == 503 and b"private filesystem" not in response.data
    assert client.get(url.replace("z-old", "nonexistent")).status_code == 404


def test_stock_prices_read_the_panel_resolved_for_metadata(tmp_path, monkeypatch):
    from data.panel_contract import PanelContract

    initial_panel = tmp_path / "initial.parquet"
    next_panel = tmp_path / "next.parquet"
    manifest_hash = "a" * 64
    cfg = SimpleNamespace(panel=SimpleNamespace(path=initial_panel, price_adjustment="none"), repo_root=tmp_path)
    monkeypatch.setattr("config.get_config", lambda: cfg)
    prices = pd.DataFrame(
        [
            {
                "stock_code": "300001.SZ",
                "trade_date": pd.Timestamp("2024-01-04"),
                "open": 10,
                "close": 11,
                "low": 9,
                "high": 12,
                "volume": 100,
            }
        ]
    )
    prices.to_parquet(initial_panel, index=False)
    prices.assign(close=12).to_parquet(next_panel, index=False)
    manifest_reads = []

    def load_manifest(self, path):
        manifest_reads.append(path)
        assert path == initial_panel
        cfg.panel.path = next_panel
        return {
            "stocks": 1,
            "rows": 1,
            "columns": list(prices),
            "min_trade_date": "2024-01-02",
            "price_adjustment": "source_native",
            "max_trade_date": "2024-01-04",
            "canonical_manifest_sha256": manifest_hash,
        }

    monkeypatch.setattr(PanelContract, "load_manifest", load_manifest)

    assert research_history.load_stock_prices("300001.SZ", "2024-01-02", "2024-01-04") == {
        "bars": [{"date": "2024-01-04", "ohlc": [10.0, 11.0, 9.0, 12.0], "volume": 100.0}],
        "price_adjustment": "source_native",
        "data_as_of": "2024-01-04",
        "data_hash": manifest_hash,
    }
    assert manifest_reads == [initial_panel]
