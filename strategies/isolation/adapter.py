"""Host-owned callbacks bridging validated array data into the existing plan."""

from __future__ import annotations

import hashlib
from dataclasses import replace
from pathlib import Path
from types import MappingProxyType

import numpy as np

from core.panel.contracts import FeatureBatch, SignalBatch
from strategies.api import BaseStrategy, SharedBaseRef, SharedFeatureGraph, build_shared_panel_feature_graph
from strategies.descriptor import LoadedStrategyDescriptor

from .client import DockerStrategySession, IsolationExecutionError
from .financial_validation import validate_isolated_panel
from .frame_codec import frame_payload, received_frame
from .graph_adapter import isolated_graph
from .protocol import received_array, received_columns
from .target_context import context_payload
from .timing_adapter import TimingPort


def _panel_payload(panel) -> dict:
    return {
        "rows": panel.row_count,
        "columns": {name: panel.column(name) for name in panel.column_names},
        "stock_ids": np.asarray(panel.stock_id_by_row, dtype=np.int64),
        "date_ids": np.asarray(panel.date_id_by_row, dtype=np.int64),
        "universe_eligible": None
        if getattr(panel, "universe_eligible", None) is None
        else np.asarray(panel.universe_eligible, dtype=bool),
    }


def _feature_manifest(declaration, session, digest):
    declared_graph = None
    if type(declaration) is dict and declaration.get("kind") == "graph":
        declared_graph = isolated_graph(declaration, session=session, digest=digest)
        inputs = list(
            dict.fromkeys(
                ref.name for node in declared_graph.nodes for ref in node.inputs if isinstance(ref, SharedBaseRef)
            )
        )
        outputs = [node.output.name for node in declared_graph.nodes if node.export]
        dtypes = {node.output.name: node.output_dtype for node in declared_graph.nodes if node.export}
        declaration = {"graph_id": digest, "input_names": inputs, "output_names": outputs, "output_dtypes": dtypes}
    if type(declaration) is not dict or set(declaration) != {
        "graph_id",
        "input_names",
        "output_names",
        "output_dtypes",
    }:
        raise IsolationExecutionError("candidate_feature_declaration_required")
    inputs, outputs, dtypes = declaration["input_names"], declaration["output_names"], declaration["output_dtypes"]
    if type(inputs) is not list or type(outputs) is not list or not outputs or type(dtypes) is not dict:
        raise IsolationExecutionError("candidate_feature_declaration_invalid")
    if not all(type(name) is str for name in (*inputs, *outputs)) or len(set(outputs)) != len(outputs):
        raise IsolationExecutionError("candidate_feature_declaration_invalid")
    if set(dtypes) - set(outputs) or any(
        dtype not in {"float64", "float32", "int64", "int32", "bool"} for dtype in dtypes.values()
    ):
        raise IsolationExecutionError("candidate_feature_dtype_invalid")

    return declared_graph, inputs, outputs, dtypes


class _ExecutionPort:
    def __init__(self, session, decision_session, outputs):
        self.session = session
        self.decision_session = decision_session
        self.outputs = None if outputs is None else tuple(outputs)
        self.binding: dict[str, LoadedStrategyDescriptor] = {}

    def features(self, panel):
        result = self.session.call("features", **_panel_payload(panel))
        if set(result) != {"columns"}:
            raise IsolationExecutionError("candidate_feature_result_invalid")
        columns = received_columns(result["columns"], expected_rows=panel.row_count)
        if (self.outputs is not None and tuple(columns) != self.outputs) or set(columns).intersection(
            panel.column_names
        ):
            raise IsolationExecutionError("candidate_feature_ownership_invalid")
        return FeatureBatch(columns=columns)

    def signals(self, panel):
        result = self.session.call("signals", **_panel_payload(panel))
        if set(result) != {"buy_raw", "sell_raw", "columns"}:
            raise IsolationExecutionError("candidate_signal_result_invalid")
        buy = received_array(result["buy_raw"], expected_rows=panel.row_count)
        sell = received_array(result["sell_raw"], expected_rows=panel.row_count)
        columns = received_columns(result["columns"], expected_rows=panel.row_count)
        if buy.dtype != np.dtype(bool) or sell.dtype != np.dtype(bool) or set(columns).intersection(panel.column_names):
            raise IsolationExecutionError("candidate_signal_ownership_invalid")
        return SignalBatch(buy_raw=buy, sell_raw=sell, columns=columns)

    def reset(self):
        self.session.call("reset")
        if self.decision_session is not None:
            self.decision_session.call("reset")

    def targets(self, context):
        if self.decision_session is None:
            raise IsolationExecutionError("isolated_decision_session_required")
        result = self.decision_session.call("targets", context=context_payload(context))
        if set(result) != {"weights"} or result["weights"] is not None and type(result["weights"]) is not dict:
            raise IsolationExecutionError("candidate_target_result_invalid")
        return result["weights"]

    def _single_result(self, frame):
        result = self.session.call("single", frame=frame_payload(frame))
        if set(result) != {"frame"}:
            raise IsolationExecutionError("candidate_single_result_invalid")
        return received_frame(result["frame"], expected_rows=len(frame))

    def single_unchecked(self, frame):
        output = self._single_result(frame)
        from core.frames.invariants import assert_price_frame_preserved, capture_price_frame_invariants

        assert_price_frame_preserved(
            capture_price_frame_invariants(frame), output, source="isolated_single", error_cls=ValueError
        )
        if not output.index.equals(frame.index):
            raise IsolationExecutionError("candidate_single_index_invalid")
        return output

    def single(self, frame):
        from .financial_validation import validate_isolated_single

        validate_isolated_single(self.binding["descriptor"], frame, self._single_result)
        return self.single_unchecked(frame)

    def validate_panel(self, panel, compute_features):
        validate_isolated_panel(self.binding["descriptor"], panel, compute_features)


def isolated_descriptor(
    *,
    source: str,
    session: DockerStrategySession,
    owner: str,
    source_path: Path | None = None,
    decision_session: DockerStrategySession | None = None,
) -> LoadedStrategyDescriptor:
    """Import only inside the worker; the host constructs platform callbacks."""
    manifest = session.call("load", source=source)
    if set(manifest) != {"meta", "semantics", "description", "limits", "hooks", "feature_declaration"}:
        raise IsolationExecutionError("candidate_manifest_invalid")
    if not all(type(manifest[key]) is dict for key in ("meta", "semantics", "description", "limits")):
        raise IsolationExecutionError("candidate_manifest_invalid")
    hooks = manifest["hooks"]
    if type(hooks) is not list or not all(type(name) is str for name in hooks):
        raise IsolationExecutionError("candidate_hooks_invalid")
    # Advanced callbacks are enabled only after their dedicated data contracts
    # and parity tests exist. They never fall through to a local import.
    mode = manifest["meta"].get("execution_mode")
    advanced = manifest["meta"]
    dynamic = advanced.get("portfolio_construction", {}).get("mode") == "target_weight"
    if dynamic and "build_target_weights" in hooks:
        if decision_session is None:
            raise IsolationExecutionError("isolated_decision_session_required")
        if decision_session.call("load", source=source) != manifest:
            raise IsolationExecutionError("isolated_decision_manifest_changed")
    if mode not in {"panel", "single"}:
        raise IsolationExecutionError("isolated_mode_not_available")
    if mode == "panel" and ("compute_features" not in hooks or not dynamic and "compute_signals" not in hooks):
        raise IsolationExecutionError("isolated_mode_not_available")
    if mode == "single" and "build_single_signals" not in hooks:
        raise IsolationExecutionError("isolated_mode_not_available")
    if (
        advanced.get("use_index_timing")
        and "build_time_ok" not in hooks
        or advanced.get("use_board_timing")
        and "build_board_time_ok" not in hooks
    ):
        raise IsolationExecutionError("isolated_timing_hook_required")
    declaration = manifest["feature_declaration"]
    digest = hashlib.sha256(source.encode("utf-8")).hexdigest()
    declared_graph, inputs, outputs, dtypes = (
        _feature_manifest(declaration, session, digest)
        if mode == "panel" and declaration is not None
        else (None, [], None, {})
    )

    port = _ExecutionPort(session, decision_session, outputs)
    timing = TimingPort(session, advanced)

    proxy_type = type(
        "IsolatedStrategy",
        (BaseStrategy,),
        {
            "__module__": __name__,
            "STRATEGY_META": manifest["meta"],
            "STRATEGY_SEMANTICS": manifest["semantics"],
            "STRATEGY_DESCRIPTION": manifest["description"],
            "STRATEGY_LIMITS": manifest["limits"],
            **(
                {
                    "compute_features": port.features,
                    **(
                        {"compute_signals": port.signals}
                        if not dynamic
                        else {"build_target_weights": port.targets}
                        if "build_target_weights" in hooks
                        else {}
                    ),
                }
                if mode == "panel"
                else {"build_single_signals": port.single}
            ),
            "reset_runtime_state": port.reset,
            "_isolated_validate_panel": port.validate_panel,
            "_isolated_source_sha256": hashlib.sha256(source.encode("utf-8")).hexdigest(),
            **({"build_time_ok": timing.index} if advanced.get("use_index_timing") else {}),
            **({"build_board_time_ok": timing.board} if advanced.get("use_board_timing") else {}),
        },
    )
    if mode == "panel" and declaration is not None:
        graph = declared_graph or build_shared_panel_feature_graph(
            proxy_type, graph_id="isolated:" + digest, input_names=inputs, output_names=outputs, output_dtypes=dtypes
        )
        owned_graph = SharedFeatureGraph()
        for node in graph.nodes:
            # User code is never trusted to be pure or deterministic. Do not cache
            # or fuse it across requests; existing platform graphs are unchanged.
            owned_graph.add_node(node if declared_graph is not None else replace(node, pure=False, deterministic=False))
        setattr(proxy_type, "FEATURE_GRAPH", owned_graph.freeze())
    proxy = proxy_type()
    descriptor = LoadedStrategyDescriptor.build(module_path=owner, strategy=proxy)
    shared = replace(
        descriptor.plan.shared_plan,
        transition=MappingProxyType({**descriptor.plan.shared_plan.transition, "sandbox_session_bound": True}),
    )
    plan = replace(
        descriptor.plan,
        shared_plan=shared,
        plan_hash=hashlib.sha256((digest + descriptor.plan.plan_hash).encode()).hexdigest(),
    )
    descriptor = replace(descriptor, source_path=None if source_path is None else str(source_path), plan=plan)
    port.binding["descriptor"] = descriptor
    return descriptor


def fixed_configuration_descriptor(*, meta: dict, source: str, source_path: Path, owner: str):
    """Compile server-owned allocation data without loading candidate Python."""
    if set(meta) != {
        "strategy_contract_version",
        "execution_mode",
        "sort_spec",
        "portfolio_num_j",
        "portfolio_num_i",
        "target_weights",
        "rebalance_frequency",
    }:
        raise IsolationExecutionError("fixed_configuration_fields_invalid")
    if meta["execution_mode"] != "fixed_rebalance":
        raise IsolationExecutionError("fixed_configuration_mode_invalid")
    digest = hashlib.sha256(source.encode("utf-8")).hexdigest()
    proxy_type = type(
        "FixedConfiguration",
        (BaseStrategy,),
        {"__module__": __name__, "STRATEGY_META": dict(meta), "_isolated_source_sha256": digest},
    )
    descriptor = LoadedStrategyDescriptor.build(module_path=owner, strategy=proxy_type())
    shared = replace(
        descriptor.plan.shared_plan,
        transition=MappingProxyType({**descriptor.plan.shared_plan.transition, "sandbox_session_bound": True}),
    )
    return replace(
        descriptor,
        source_path=str(source_path),
        plan=replace(
            descriptor.plan,
            shared_plan=shared,
            plan_hash=hashlib.sha256((digest + descriptor.plan.plan_hash).encode()).hexdigest(),
        ),
    )
