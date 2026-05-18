from __future__ import annotations

import importlib

import pandas as pd
import pytest

from engine_v2 import RunSpec
from engine_v2.accounting import LongOnlyAccountingPolicy
from engine_v2.adapters import (
    PRODUCTION_REQUEST_BUILDER_ENTRYPOINT,
    PRODUCTION_REQUEST_BUILDER_STATUS,
    PRODUCTION_REQUEST_BUILDER_SURFACE,
    PRODUCTION_REQUEST_REQUIRED_INPUTS,
    ProductionRequestDraft,
    ProductionRequestDraftInput,
    build_production_request_draft,
)
from engine_v2.data import MarketDataBundle, PricePanel, TradingCalendar
from engine_v2.domain import ExecutionTiming, Frequency
from engine_v2.execution import LongOnlyNextOpenExecutionPolicy
from engine_v2.portfolio import TopNEqualWeightPortfolioPolicy
from engine_v2.strategy import LegacySignalAdapter


pytestmark = pytest.mark.unit


def _make_draft_input() -> ProductionRequestDraftInput:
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
        execution_policy=LongOnlyNextOpenExecutionPolicy(),
        accounting_policy=LongOnlyAccountingPolicy(),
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
            execution_policy=None,
            accounting_policy=None,
        )
    )

    assert draft.engine_request is None
    assert draft.missing_inputs == PRODUCTION_REQUEST_REQUIRED_INPUTS
    assert draft.is_ready_for_approval_evidence is False
    assert draft.to_manifest()["missing_inputs"] == list(PRODUCTION_REQUEST_REQUIRED_INPUTS)


def test_production_request_builder_public_exports_resolve() -> None:
    assert PRODUCTION_REQUEST_BUILDER_ENTRYPOINT == (
        "engine_v2.adapters.production_request_builder.build_production_request_draft"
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
