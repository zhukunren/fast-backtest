from __future__ import annotations

from dataclasses import replace

import pandas as pd
import pytest

from engine_v2.adapters import (
    ProductionIOSourceConfig,
    ProductionRuntimeApproval,
    ProductionRuntimeRequest,
    load_production_io_bundle,
    run_production_runtime,
)
from engine_v2.analytics import DefaultAnalyticsPolicy
from engine_v2.api.errors import InvalidEngineRequestError
from engine_v2.api.models import RunSpec
from engine_v2.domain import ExecutionTiming, Frequency
from engine_v2.portfolio import TopNEqualWeightPortfolioPolicy
from engine_v2.rules import (
    build_draft_rule_profile,
    compile_rule_profile,
    get_builtin_rule_template,
    list_builtin_rule_templates_by_status,
)
from engine_v2.rules.validators import validate_rule_profile_schema
from engine_v2.strategy import LegacySignalAdapter


pytestmark = pytest.mark.unit


def _price_frame() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-04"]),
            "stock_code": ["AAA.SZ", "AAA.SZ", "AAA.SZ"],
            "direction": ["buy", "", ""],
            "score": [1.0, 0.0, 0.0],
            "open": [10.0, 10.2, 10.5],
            "close": [10.0, 10.2, 10.5],
            "volume": [1000, 1000, 1000],
        }
    )


def _make_io_bundle():
    return load_production_io_bundle(
        ProductionIOSourceConfig(
            price_frames={"AAA.SZ": _price_frame()},
            trade_dates=["2024-01-02", "2024-01-03", "2024-01-04"],
            metadata={"source": "approval"},
        )
    )


def _make_runtime_request(*, compiled_rules):
    return ProductionRuntimeRequest(
        run_spec=RunSpec(
            start_date="2024-01-02",
            end_date="2024-01-04",
            universe=("AAA.SZ",),
            benchmark=None,
            frequency=Frequency.DAILY,
            execution_timing=ExecutionTiming.NEXT_OPEN,
            initial_cash=10_000.0,
        ),
        strategy=LegacySignalAdapter(legacy_strategy=lambda df: df),
        io_bundle=_make_io_bundle(),
        portfolio_policy=TopNEqualWeightPortfolioPolicy(top_n=1),
        compiled_rules=compiled_rules,
        analytics_policy=DefaultAnalyticsPolicy(),
        approval=ProductionRuntimeApproval(
            implementation_approved=True,
            default_entrypoint_cutover_approved=True,
            approved_by="rollout_gate",
            notes="approval-flow",
        ),
        metadata={"surface": "approval"},
    )


def test_builtin_templates_are_approved_and_listed_by_status() -> None:
    approved = list_builtin_rule_templates_by_status(approval_status="approved")

    assert [template.metadata.template_id for template in approved] == [
        "cn_a_share_cash_v1",
        "cn_a_share_grid_v1",
        "cn_a_share_margin_short_v1",
        "cn_a_share_margin_v1",
    ]


def test_draft_rule_profile_is_forced_to_draft_status() -> None:
    draft = build_draft_rule_profile(
        template_id="cn_a_share_cash_v1",
        owner="codex_author",
        overrides={"fees_taxes": {"commission_rate": 0.0009}},
    )

    assert draft.metadata.approval_status == "draft"
    assert draft.metadata.approved_by is None
    assert draft.metadata.approval_note is None
    assert draft.metadata.owner == "codex_author"
    assert draft.fees_taxes["commission_rate"] == pytest.approx(0.0009)


def test_schema_rejects_draft_profile_if_it_claims_approved_without_approver() -> None:
    draft = build_draft_rule_profile(
        template_id="cn_a_share_cash_v1",
        owner="codex_author",
    )
    invalid = replace(
        draft,
        metadata=replace(
            draft.metadata,
            approval_status="approved",
            approved_by=None,
        ),
    )

    with pytest.raises(InvalidEngineRequestError, match="approved_by"):
        validate_rule_profile_schema(invalid)


def test_runtime_rejects_draft_rule_profile() -> None:
    draft = build_draft_rule_profile(
        template_id="cn_a_share_cash_v1",
        owner="codex_author",
    )
    compiled = compile_rule_profile(draft, runtime_mode="long_only")

    with pytest.raises(PermissionError, match="must be approved"):
        run_production_runtime(_make_runtime_request(compiled_rules=compiled))


def test_runtime_rejects_deprecated_rule_profile() -> None:
    base = get_builtin_rule_template("cn_a_share_cash_v1")
    deprecated = replace(
        base,
        metadata=replace(
            base.metadata,
            approval_status="deprecated",
            approved_by="engine_v2",
            approval_note="deprecated for test",
        ),
    )
    compiled = compile_rule_profile(deprecated, runtime_mode="long_only")

    with pytest.raises(PermissionError, match="deprecated"):
        run_production_runtime(_make_runtime_request(compiled_rules=compiled))
