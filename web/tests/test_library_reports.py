from __future__ import annotations

import pytest

from web import library_reports as reports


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
    monkeypatch.setattr(
        reports,
        "get_library_catalog",
        lambda: {
            "items": [
                {
                    "name": "demo",
                    "title": "示例策略",
                    "start_time": "20250101",
                    "end_time": "20260922",
                    "cum_return": 0.0,
                }
            ]
        },
    )
    monkeypatch.setattr(
        reports, "get_library_detail", lambda name: {"strategy_meta": {"validation": validation}, "result": {}}
    )
    monkeypatch.setattr(reports, "compute_derived_metrics", lambda name: {})
    monkeypatch.setattr(reports, "compute_library_strategy_analysis", lambda name: None)
    report = reports.build_strategy_markdown_report("demo")
    assert f"| 训练样本区间 | {expected} |" in report
    assert "| 回测区间 | 20250101 至 20260922 |" in report
    assert "| 累计收益 | 0.00% |" in report
    assert "不代表单独的样本外测试结果" in report
    assert "## 数据来源与可追溯信息" in report


def test_unknown_strategy_has_no_report(monkeypatch):
    monkeypatch.setattr(reports, "get_library_catalog", lambda: {"items": []})
    monkeypatch.setattr(reports, "get_library_detail", lambda name: None)
    assert reports.build_strategy_markdown_report("missing") is None
