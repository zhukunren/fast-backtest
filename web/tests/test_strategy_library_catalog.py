from __future__ import annotations

import json
import sys
from pathlib import Path

import web.library as library
from web.server import app


ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def _write_strategy_module(module_path: Path, body: str) -> None:
    module_path.parent.mkdir(parents=True, exist_ok=True)
    module_path.write_text(body, encoding="utf-8")


def _write_library_strategy(
    root: Path,
    *,
    name: str,
    module: str,
    title: str,
    summary: str,
    cached_meta: dict | None = None,
) -> None:
    strategy_dir = root / name
    strategy_dir.mkdir(parents=True, exist_ok=True)
    config_text = f"""# 策略: {title}
#
# 说明: {summary}

[strategy]
module = {module}

[backtest]
start_time = 20240101
end_time = 20241231
offset_days = 120
universe_prefixes = 300,301
exclude_bj = 1
exclude_st = 1
"""
    (strategy_dir / "config.ini").write_text(config_text, encoding="utf-8")

    if cached_meta is not None:
        cache_dir = strategy_dir / "cache"
        cache_dir.mkdir(parents=True, exist_ok=True)
        (cache_dir / "meta.json").write_text(
            json.dumps(cached_meta, ensure_ascii=False),
            encoding="utf-8",
        )


def test_library_catalog_and_api_return_structured_catalog(tmp_path, monkeypatch):
    project_root = tmp_path / "project"
    library_root = project_root / "web" / "strategy_library"

    _write_strategy_module(
        project_root / "strategies" / "builtin" / "demo_alpha.py",
        """
class Strategy:
    STRATEGY_META = {
        "top_n": 8,
        "sort_spec": ["-score"],
        "portfolio_num_j": 4,
        "portfolio_num_i": 2,
    }
""".strip(),
    )
    _write_strategy_module(
        project_root / "strategies" / "qualified" / "demo_beta.py",
        """
STRATEGY_META = {
    "top_n": 12,
    "sort_spec": ["-score"],
    "use_index_timing": True,
    "portfolio_num_j": 6,
    "portfolio_num_i": 2,
}
""".strip(),
    )

    _write_library_strategy(
        library_root,
        name="demo_alpha",
        module="strategies.builtin.demo_alpha",
        title="demo_alpha",
        summary="内置候选，已有缓存",
        cached_meta={
            "run_id": "20260314_220000_00001",
            "timestamp": "2026-03-14T22:00:00",
            "duration_sec": 6.5,
            "extra": {"status": "completed"},
            "strategy_meta": {
                "top_n": 8,
                "sort_spec": [["score", False]],
                "portfolio_num_j": 4,
                "portfolio_num_i": 2,
            },
            "result": {
                "cum_return": 0.32,
                "max_drawdown": 0.11,
                "final_net_value": 1.32,
                "actual_segment_trade_count": 42,
                "actual_segment_avg_trade_return": 0.013,
                "actual_segment_win_rate": 0.57,
            },
            "sparkline": [1.0, 1.08, 1.18, 1.32],
        },
    )
    _write_library_strategy(
        library_root,
        name="demo_beta",
        module="strategies.qualified.demo_beta",
        title="Demo Beta",
        summary="候选函数，等待回测",
        cached_meta=None,
    )

    monkeypatch.setattr(library, "_project_root", project_root)
    monkeypatch.setattr(library, "LIBRARY_ROOT", library_root)

    catalog = library.get_library_catalog()
    assert sorted(catalog.keys()) == ["filters", "items", "overview"]
    assert catalog["overview"]["total"] == 2
    assert catalog["overview"]["cached"] == 1
    assert catalog["overview"]["completed"] == 1
    assert catalog["overview"]["positive"] == 1

    items = catalog["items"]
    assert [item["name"] for item in items] == ["demo_alpha", "demo_beta"]
    assert items[0]["family"] == "builtin"
    assert items[0]["status"] == "completed"
    assert items[0]["portfolio_label"] == "4x2"
    assert items[0]["local_source_file"] == "strategy.py"
    assert items[0]["rank"] == 1
    assert items[1]["family"] == "qualified"
    assert items[1]["status"] == "idle"
    assert items[1]["title"] == "Demo Beta"
    assert items[1]["local_source_file"] == "strategy.py"

    assert (library_root / "demo_alpha" / "strategy.py").read_text(encoding="utf-8").strip().startswith("class Strategy:")
    assert (library_root / "demo_beta" / "strategy.py").read_text(encoding="utf-8").strip().startswith("STRATEGY_META = {")

    families = {item["value"] for item in catalog["filters"]["families"]}
    statuses = {item["value"] for item in catalog["filters"]["statuses"]}
    assert {"all", "builtin", "qualified"} <= families
    assert {"all", "completed", "idle"} <= statuses

    with app.test_client() as client:
        response = client.get("/api/library")
        assert response.status_code == 200
        payload = response.get_json()

    assert payload["overview"]["total"] == 2
    assert payload["items"][0]["name"] == "demo_alpha"
