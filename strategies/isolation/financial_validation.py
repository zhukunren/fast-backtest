"""Mandatory real-input behavioral checks before isolated decisions execute."""

from dataclasses import replace
from types import SimpleNamespace

import numpy as np
import pandas as pd

from core.exceptions import DataValidationError
from strategies.api import BehavioralProbeInputs, FeatureBatch, SignalBatch, probe_strategy_behavior


def validate_isolated_panel(descriptor, panel, compute_features):
    frame = pd.DataFrame(dict(panel.columns), copy=False)
    if frame.empty:
        raise DataValidationError("isolated_financial_input_empty")
    first = frame.loc[frame["stock_code"] == frame["stock_code"].iloc[0]].copy()

    def actual_features(view):
        store = compute_features(view._panel)
        return FeatureBatch({name: store.column(name) for name in store.names})

    def actual_signals(view):
        if descriptor.plan.uses_target_weights:
            return SignalBatch(np.zeros(view.row_count, dtype=bool), np.zeros(view.row_count, dtype=bool), {})
        batch = descriptor.strategy.compute_signals(view)
        for name, _ascending in descriptor.spec.sort_spec:
            values = batch.columns.get(name)
            if values is None:
                values = view.column(name)
            values = np.asarray(values)
            if values.dtype.kind not in {"i", "u", "f"} or np.any(np.isinf(values)):
                raise DataValidationError("isolated_ranking_values_invalid")
            if np.any(np.asarray(batch.buy_raw) & ~np.isfinite(values)):
                raise DataValidationError("isolated_ranking_values_invalid")
        return batch

    # Probe the actual compiled graph, including remote custom kernels. An
    # innocent author hook cannot conceal an acausal node used by execution.
    proxy = SimpleNamespace(
        STRATEGY_META=descriptor.strategy.STRATEGY_META,
        compute_features=actual_features,
        compute_signals=actual_signals,
        reset_runtime_state=descriptor.strategy.reset_runtime_state,
    )
    checked = replace(descriptor, strategy=proxy)
    if descriptor.advanced.auxiliary_data or descriptor.advanced.reference_series:
        # The execution panel has already received the trusted PIT/reference
        # join. Probe that prepared snapshot without joining or reading again.
        prepared_advanced = replace(descriptor.advanced, auxiliary_data=(), reference_series=())
        checked = replace(checked, contract=replace(checked.contract, advanced=prepared_advanced))
    failed = False
    try:
        report = probe_strategy_behavior(checked, BehavioralProbeInputs(single_stock_frame=first, panel_frame=frame))
        if not report.ok:
            failed_checks = sorted(check.code for check in report.checks if check.status == "fail")
            raise DataValidationError("isolated_financial_contract_failed:" + ",".join(failed_checks))
    except BaseException:
        failed = True
        raise
    finally:
        try:
            descriptor.strategy.reset_runtime_state()
        except Exception:
            if not failed:
                raise


def validate_isolated_single(descriptor, frame, compute_single):
    proxy = SimpleNamespace(
        STRATEGY_META=descriptor.strategy.STRATEGY_META,
        build_single_signals=lambda data: compute_single(
            data.sort_values("trade_date", kind="mergesort").reset_index(drop=True)
        ),
        reset_runtime_state=descriptor.strategy.reset_runtime_state,
    )
    failed = False
    try:
        report = probe_strategy_behavior(
            replace(descriptor, strategy=proxy), BehavioralProbeInputs(single_stock_frame=frame)
        )
        if not report.ok:
            raise DataValidationError(
                "isolated_single_contract_failed:"
                + ",".join(sorted(check.code for check in report.checks if check.status == "fail"))
            )
    except BaseException:
        failed = True
        raise
    finally:
        try:
            descriptor.strategy.reset_runtime_state()
        except Exception:
            if not failed:
                raise
