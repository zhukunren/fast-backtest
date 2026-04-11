from __future__ import annotations

import pytest

from engine_v3.compiler import TemplateCompilerPlaceholder
from engine_v3.template import InvalidTemplateSpecError, TemplateSpec


def test_template_spec_requires_non_empty_template_id() -> None:
    with pytest.raises(InvalidTemplateSpecError):
        TemplateSpec(
            template_id="",
            template_version="2026-04-12.v1",
            strategy_id="demo",
            universe_id="ashare_growth_pool",
            feature_fields=("ret_5",),
            score_expression="ret_5",
        )


def test_compile_mapping_builds_strategy_ir() -> None:
    compiler = TemplateCompilerPlaceholder()

    ir = compiler.compile_mapping(
        {
            "template_id": "topn_basic",
            "template_version": "2026-04-12.v1",
            "strategy_id": "demo_topn_001",
            "universe_id": "ashare_growth_pool",
            "feature_fields": ["ret_5", "volume_ratio"],
            "filter_expressions": ["ret_5 > 0"],
            "score_expression": "0.7 * ret_5 + 0.3 * volume_ratio",
            "top_k": 8,
            "rebalance_calendar": "daily",
            "metadata": {"author": "test"},
        }
    )

    assert ir.strategy_id == "demo_topn_001"
    assert ir.template_id == "topn_basic"
    assert ir.top_k == 8
    assert ir.metadata["author"] == "test"
    assert ir.metadata["compiler"] == "TemplateCompilerPlaceholder"


def test_compile_mapping_rejects_missing_required_fields() -> None:
    compiler = TemplateCompilerPlaceholder()

    with pytest.raises(InvalidTemplateSpecError):
        compiler.compile_mapping(
            {
                "template_id": "topn_basic",
                "template_version": "2026-04-12.v1",
                "strategy_id": "demo_topn_001",
                "universe_id": "ashare_growth_pool",
                "feature_fields": ["ret_5"],
                "score_expression": "",
                "top_k": 8,
            }
        )


def test_dry_run_returns_json_friendly_payload() -> None:
    compiler = TemplateCompilerPlaceholder()

    payload = compiler.dry_run(
        {
            "template_id": "topn_basic",
            "template_version": "2026-04-12.v1",
            "strategy_id": "demo_topn_001",
            "universe_id": "ashare_growth_pool",
            "feature_fields": ["ret_5"],
            "filter_expressions": ["ret_5 > 0"],
            "score_expression": "ret_5",
            "top_k": 3,
            "metadata": {"source": "unit_test"},
        }
    )

    assert payload["compiler"] == "TemplateCompilerPlaceholder"
    assert payload["strategy_ir"]["strategy_id"] == "demo_topn_001"
    assert payload["strategy_ir"]["metadata"]["source"] == "unit_test"
