from __future__ import annotations

import importlib

import pandas as pd
import pytest

from engine_v2 import RunSpec
from engine_v2.adapters import (
    INTERLEAVED_DEFAULT_SWITCH_APPROVAL_EVIDENCE_ENTRYPOINT,
    INTERLEAVED_DEFAULT_SWITCH_APPROVAL_EVIDENCE_STATUS,
    INTERLEAVED_DEFAULT_SWITCH_APPROVAL_EVIDENCE_SURFACE,
    PRODUCTION_RUNNER_MODE_BATCH,
    PRODUCTION_RUNNER_MODE_DEFAULT,
    PRODUCTION_RUNNER_MODE_INTERLEAVED,
    PRODUCTION_REQUEST_BUILDER_ENTRYPOINT,
    PRODUCTION_REQUEST_BUILDER_STATUS,
    PRODUCTION_REQUEST_BUILDER_SURFACE,
    PRODUCTION_REQUEST_REQUIRED_INPUTS,
    ProductionRequestDraft,
    ProductionRequestDraftInput,
    build_production_request_draft,
    describe_interleaved_default_switch_approval_evidence,
)
from engine_v2.data import MarketDataBundle, PricePanel, TradingCalendar
from engine_v2.domain import ExecutionTiming, Frequency
from engine_v2.portfolio import MaxPositionsPortfolioPolicy, TopNEqualWeightPortfolioPolicy
from engine_v2.rules import build_cn_a_share_cash_v1_template, build_cn_a_share_margin_short_v1_template, compile_rule_profile
from engine_v2.strategy import LegacySignalAdapter


pytestmark = pytest.mark.unit


def _make_draft_input() -> ProductionRequestDraftInput:
    compiled_rules = compile_rule_profile(
        build_cn_a_share_cash_v1_template(),
        runtime_mode="long_only",
    )
    return ProductionRequestDraftInput(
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
        market_data=MarketDataBundle(
            prices=PricePanel(
                frames={
                    "AAA.SZ": pd.DataFrame(
                        {
                            "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03"]),
                            "stock_code": ["AAA.SZ", "AAA.SZ"],
                            "direction": ["buy", ""],
                            "score": [1.0, 0.0],
                            "open": [10.0, 10.5],
                            "close": [10.0, 10.5],
                            "volume": [1000, 1000],
                        }
                    )
                }
            ),
            calendar=TradingCalendar(("2024-01-02", "2024-01-03")),
        ),
        portfolio_policy=TopNEqualWeightPortfolioPolicy(top_n=1),
        compiled_rules=compiled_rules,
        metadata={"z_source": "fixture", "A_owner": "test"},
    )


def test_production_request_draft_blocks_runtime_invocation_even_when_inputs_complete() -> None:
    draft = build_production_request_draft(_make_draft_input())

    assert isinstance(draft, ProductionRequestDraft)
    assert draft.surface == PRODUCTION_REQUEST_BUILDER_SURFACE
    assert draft.status == "ready"
    assert draft.callable_entrypoint == PRODUCTION_REQUEST_BUILDER_ENTRYPOINT
    assert draft.engine_request is not None
    assert draft.missing_inputs == ()
    assert draft.is_ready_for_approval_evidence is True
    assert draft.blocked_actions == ()
    assert draft.evidence["metadata_keys"] == ["A_owner", "z_source"]
    assert draft.evidence["runner_mode"] == PRODUCTION_RUNNER_MODE_INTERLEAVED
    assert draft.evidence["runner_mode_default"] == PRODUCTION_RUNNER_MODE_DEFAULT
    assert draft.evidence["runner_mode_rollout_stage"] == "default"
    assert draft.evidence["runner_mode_sizing_semantics"] == "daily_ledger_state_sizing"
    assert draft.engine_request.metadata["production_runner_mode"] == PRODUCTION_RUNNER_MODE_INTERLEAVED
    assert draft.engine_request.metadata["production_runner_mode_rollout_stage"] == "default"

    manifest = draft.to_manifest()
    assert manifest["engine_request"] == "draft_only"
    assert manifest["status"] == "ready"
    assert manifest["evidence"]["production_io_adapter_status"] == "implemented_in_repo_local_runtime"
    assert manifest["evidence"]["production_runtime_surface"] == "callable_with_explicit_approval"
    assert manifest["evidence"]["default_entrypoint_surface"] == "callable_with_cutover_approval"


def test_production_request_draft_reports_missing_required_inputs() -> None:
    draft = build_production_request_draft(
        ProductionRequestDraftInput(
            run_spec=None,
            strategy=None,
            market_data=None,
            portfolio_policy=None,
            compiled_rules=None,
        )
    )

    assert draft.engine_request is None
    assert draft.missing_inputs == PRODUCTION_REQUEST_REQUIRED_INPUTS
    assert draft.is_ready_for_approval_evidence is False
    assert draft.to_manifest()["missing_inputs"] == list(PRODUCTION_REQUEST_REQUIRED_INPUTS)


def test_production_request_builder_accepts_compiled_rule_runtime_bundle_without_manual_policies() -> None:
    compiled_rules = _make_draft_input().compiled_rules
    assert compiled_rules is not None
    draft = build_production_request_draft(
        ProductionRequestDraftInput(
            run_spec=_make_draft_input().run_spec,
            strategy=_make_draft_input().strategy,
            market_data=_make_draft_input().market_data,
            portfolio_policy=None,
            compiled_rules=compiled_rules,
            metadata={"template": "cn_a_share_cash_v1"},
        )
    )

    assert draft.status == "ready"
    assert draft.engine_request is not None
    assert draft.engine_request.metadata["broker_rule_profile"]["lot_size"] == 100
    assert draft.evidence["rules_entry_surface"] == "compiled_rule_runtime_bundle"
    assert draft.evidence["portfolio_policy_source"] == "compiled_rule_runtime_bundle"


def test_production_request_builder_uses_compiled_portfolio_policy() -> None:
    draft = build_production_request_draft(_make_draft_input())

    assert draft.engine_request is not None
    assert isinstance(draft.engine_request.portfolio_policy, MaxPositionsPortfolioPolicy)


def test_production_request_builder_passes_explicit_batch_rollback_mode_to_engine_request() -> None:
    draft_input = _make_draft_input()
    draft = build_production_request_draft(
        ProductionRequestDraftInput(
            run_spec=draft_input.run_spec,
            strategy=draft_input.strategy,
            market_data=draft_input.market_data,
            portfolio_policy=draft_input.portfolio_policy,
            compiled_rules=draft_input.compiled_rules,
            runner_mode=PRODUCTION_RUNNER_MODE_BATCH,
        )
    )

    assert draft.status == "ready"
    assert draft.engine_request is not None
    assert draft.evidence["runner_mode"] == PRODUCTION_RUNNER_MODE_BATCH
    assert draft.evidence["runner_mode_default"] == PRODUCTION_RUNNER_MODE_DEFAULT
    assert draft.evidence["runner_mode_rollout_stage"] == "explicit_rollback_diagnostic"
    assert draft.evidence["runner_mode_sizing_semantics"] == "single_pass_full_window_portfolio_build"
    assert draft.engine_request.metadata["production_runner_mode"] == PRODUCTION_RUNNER_MODE_BATCH
    assert (
        draft.engine_request.metadata["production_runner_mode_rollout_stage"]
        == "explicit_rollback_diagnostic"
    )


def test_production_request_builder_requires_external_policy_when_compiled_bundle_has_none() -> None:
    draft_input = _make_draft_input()
    compiled_rules = compile_rule_profile(
        build_cn_a_share_margin_short_v1_template(),
        runtime_mode="long_short",
    )

    draft = build_production_request_draft(
        ProductionRequestDraftInput(
            run_spec=draft_input.run_spec,
            strategy=draft_input.strategy,
            market_data=draft_input.market_data,
            portfolio_policy=None,
            compiled_rules=compiled_rules,
        )
    )

    assert draft.engine_request is None
    assert draft.missing_inputs == ("portfolio_policy",)
    assert draft.evidence["portfolio_policy_source"] == "missing"


def test_production_request_builder_public_exports_resolve() -> None:
    assert PRODUCTION_REQUEST_BUILDER_ENTRYPOINT == (
        "engine_v2.adapters.production.request_builder.build_production_request_draft"
    )
    module_name, _, attribute_name = PRODUCTION_REQUEST_BUILDER_ENTRYPOINT.rpartition(".")
    module = importlib.import_module(module_name)

    assert getattr(module, attribute_name) is build_production_request_draft
    assert module.__all__ == [
        "PRODUCTION_REQUEST_BUILDER_ENTRYPOINT",
        "PRODUCTION_REQUEST_BUILDER_STATUS",
        "PRODUCTION_REQUEST_BUILDER_SURFACE",
        "PRODUCTION_REQUEST_REQUIRED_INPUTS",
        "ProductionRequestDraft",
        "ProductionRequestDraftInput",
        "build_production_request_draft",
    ]


def test_interleaved_default_switch_approval_public_export_resolves() -> None:
    assert INTERLEAVED_DEFAULT_SWITCH_APPROVAL_EVIDENCE_SURFACE == (
        "interleaved_default_switch_approval_evidence"
    )
    assert INTERLEAVED_DEFAULT_SWITCH_APPROVAL_EVIDENCE_STATUS == "approved_applied"

    module_name, _, attribute_name = INTERLEAVED_DEFAULT_SWITCH_APPROVAL_EVIDENCE_ENTRYPOINT.rpartition(".")
    module = importlib.import_module(module_name)

    assert getattr(module, attribute_name) is describe_interleaved_default_switch_approval_evidence
    assert describe_interleaved_default_switch_approval_evidence().to_manifest()["approval_status"] == "approved"
