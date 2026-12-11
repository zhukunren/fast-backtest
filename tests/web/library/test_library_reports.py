from __future__ import annotations

import json
from collections import Counter
from unittest.mock import Mock

import pytest

from tests.support.library_owners import patch_library
from tests.support.web_cache import publish_web_cache_fixture
from web.cache.management import prune_web_cache_generations
from web.domains.library import reports, results
from web.insights import metrics
from web.server import app


@pytest.mark.parametrize(
    ("validation", "expected"),
    [
        ({"train_period": ["20210101", "2024-12-31"]}, "2021-01-01 至 2024-12-31"),
        ({"in_sample_period": ["20210101", "20241231"]}, "2021-01-01 至 2024-12-31"),
        ({}, "未披露"),
        ({"train_period": "2021-2024"}, "声明格式无效"),
        ({"train_period": ["20240230", "20241231"]}, "声明格式无效"),
        ({"train_period": ["20250101", "20241231"]}, "声明格式无效（起始日期晚于结束日期）"),
    ],
)
def test_report_uses_recorded_module_training_period(monkeypatch, validation, expected):
    detail = {
        "catalog_entry": {"title": "示例策略", "evaluation_window": {"start_time": "20250101", "end_time": "20260922"}},
        "strategy_meta": {"validation": validation},
        "result": {"cum_return": 0.0},
    }
    monkeypatch.setattr(reports, "read_library_detail_with_curve", lambda name, **kwargs: (detail, None, None))
    report = reports.build_strategy_markdown_report("demo")
    assert f"| 训练样本区间 | {expected} |" in report
    assert "| 回测区间 | 20250101 至 20260922 |" in report
    assert "| 累计收益 | 0.00% |" in report
    assert "不代表单独的样本外测试结果" in report
    assert "## 数据来源与可追溯信息" in report


def test_unknown_strategy_has_no_report(monkeypatch):
    monkeypatch.setattr(reports, "read_library_detail_with_curve", lambda name, **kwargs: (None, None, None))
    assert reports.build_strategy_markdown_report("missing") is None


def test_single_point_report_keeps_return_without_research_ratios(tmp_path, monkeypatch):
    directory = tmp_path / "single"
    source = directory / "cache"
    source.mkdir(parents=True)
    (directory / "config.ini").write_text("[strategy]\nmodule = strategy.py\n", encoding="utf-8")
    (directory / "strategy.py").write_text("STRATEGY_META = {}\n", encoding="utf-8")
    (source / "meta.json").write_text("{}", encoding="utf-8")
    (source / "net_value.json").write_text('{"dates":["2025-01-02"],"net_value":[0.8]}', encoding="utf-8")
    publish_web_cache_fixture(directory, with_cache_config=False)
    patch_library(monkeypatch, "LIBRARY_ROOT", tmp_path)

    report = reports.build_strategy_markdown_report("single")
    assert report is not None
    assert "| 累计收益 | -20.00% |" in report
    assert "| 年化收益 | - |" in report
    assert "| 夏普比率 | - |" in report
    assert "无法生成研究诊断" in report


def test_detail_resources_and_report_follow_the_opened_generation(tmp_path, monkeypatch):
    directory = tmp_path / "demo"
    source = directory / "cache"
    source.mkdir(parents=True)
    (directory / "config.ini").write_text("[strategy]\nmodule = strategy.py\n", encoding="utf-8")
    (directory / "strategy.py").write_text("STRATEGY_META = {}\n", encoding="utf-8")
    patch_library(monkeypatch, "LIBRARY_ROOT", tmp_path)

    def publish(version, symbol, dates, nav):
        payloads = {
            "meta.json": {
                "run_id": "run-" + symbol,
                "extra": {"status": "completed"},
                "effective_window": {"start_time": dates[0], "end_time": dates[-1]},
            },
            "net_value.json": {"dates": dates, "net_value": [1, nav]},
            "trades.json": {"columns": ["code"], "records": [{"code": symbol}]},
            "daily_holdings.json": {
                "dates": dates,
                "holdings_by_date": {dates[-1]: [{"code": symbol}]},
                "summary_by_date": {},
            },
            "market_state.json": {"states": {}, "observations": [], "sample": symbol},
        }
        for filename in sorted(payloads, key=str.casefold):
            (source / filename).write_text(json.dumps(payloads[filename]), encoding="utf-8")
        publish_web_cache_fixture(directory, generation_id=version, with_cache_config=False)

    publish("version-A", "A", ["2025-01-02", "2025-01-03"], 1.01)
    base = "/api/strategies/demo/"
    resources = (
        "net_value",
        "metrics",
        "analysis",
        "trades/records",
        "trades/summary",
        "holdings/history",
        "holdings/summary",
        "review",
        "market_states",
    )
    with app.test_client() as client:
        opened = client.get(base + "detail").get_json()
        assert (opened["cache_generation_id"], opened["run_id"]) == ("version-A", "run-A")
        before = {}
        for resource in resources:
            response = client.get(base + resource)
            assert response.status_code == 200, resource
            before[resource] = response.get_json()

        read_detail = reports.read_library_detail_with_curve

        def publish_after_detail(name, **kwargs):
            selected = read_detail(name, **kwargs)
            publish("version-B", "B", ["2025-02-03", "2025-02-04"], 0.99)
            return selected

        reads = Counter()
        read_artifact = results._read_snapshot_artifact
        return_metrics = Mock(wraps=metrics.compute_return_metrics)

        def count_reads(snapshot, filename):
            if filename in {"net_value.json", "trades.json"}:
                reads[snapshot.generation_id, filename] += 1
            return read_artifact(snapshot, filename)

        with monkeypatch.context() as publication:
            publication.setattr(reports, "read_library_detail_with_curve", publish_after_detail)
            publication.setattr(results, "_read_snapshot_artifact", count_reads)
            publication.setattr(metrics, "compute_return_metrics", return_metrics)
            interleaved = client.get(base + "report").get_data(as_text=True)
        assert reads == {("version-A", "net_value.json"): 1, ("version-A", "trades.json"): 1}
        return_metrics.assert_called_once()
        pinned = {"generation": opened["cache_generation_id"]}
        for resource in resources:
            assert client.get(base + resource, query_string=pinned).get_json() == before[resource], resource
        refreshed = client.get(base + "detail").get_json()
        assert (refreshed["cache_generation_id"], refreshed["run_id"]) == ("version-B", "run-B")
        assert client.get(base + "net_value").get_json()["net_value"] == [1.0, 0.99]
        for report in (
            interleaved,
            client.get(base + "report", query_string=pinned).get_data(as_text=True),
            client.get(base + "report", query_string={**pinned, "format": "json"}).get_json()["content"],
        ):
            assert "version-A" in report and "run-A" in report
            assert "| 回测区间 | 20250102 至 20250103 |" in report
            assert "| 累计收益 | 1.00% |" in report
            assert f"| 年化收益 | {before['metrics']['ann_return']:.2%} |" in report
            assert "run-B" not in report
        assert "run-B" in client.get(base + "report").get_data(as_text=True)
        prune_web_cache_generations(directory, keep_last=0, apply=True)
        for resource in (*resources, "report", "detail"):
            assert client.get(base + resource, query_string=pinned).status_code == 409, resource
