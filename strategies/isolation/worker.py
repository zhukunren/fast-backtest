"""Untrusted-container entrypoint. Its image contains only this public boundary."""

from __future__ import annotations

import sys
from collections.abc import Mapping
from types import ModuleType

import numpy as np

from . import public_api, public_graph, public_timing
from .frame_codec import frame_payload, received_frame
from .protocol import (
    MAX_FRAME_BYTES,
    PROTOCOL_VERSION,
    MessageAssembler,
    message_frames,
    received_array,
    received_columns,
)
from .target_context import TargetWeightContext

_OPERATIONS = frozenset(
    {"load", "features", "signals", "node", "single", "targets", "timing", "experiment", "reset", "close"}
)


def _install_author_api():
    package = ModuleType("strategies")
    # The image only contains the reviewed shared author modules. Preserve
    # their package path for declarative contracts with lazy imports.
    package.__path__ = list(sys.modules["strategies"].__path__)
    api = ModuleType("strategies.api")
    for name in (
        "BaseStrategy",
        "FeatureBatch",
        "SignalBatch",
        "PanelView",
        "PANEL_SORTED_ATTR",
        "build_shared_panel_feature_graph",
        "compute_feature_batch",
        "compute_signal_batch",
        "resolve_declared_parameters",
        "finalize_signals",
        "safe_divide",
        "stock_pct_change",
        "stock_rolling",
        "stock_shift",
    ):
        setattr(api, name, getattr(public_api, name))
    for name in public_graph.__all__:
        setattr(api, name, getattr(public_graph, name))
    api.TargetWeightContext = TargetWeightContext
    for name in public_timing.__all__:
        setattr(api, name, getattr(public_timing, name))
    package.api = api
    sys.modules["strategies"] = package
    sys.modules["strategies.api"] = api


def _load_candidate(request, strategy):
    if strategy is not None or type(request.get("source")) is not str or len(request["source"].encode()) > 200000:
        raise ValueError("invalid candidate load")
    module = ModuleType("candidate")
    exec(compile(request["source"], "candidate.py", "exec"), module.__dict__)
    strategy = module.Strategy()
    declaration = getattr(strategy, "FEATURE_GRAPH", None)
    if declaration is not None and not isinstance(
        declaration, (public_api.PublicFeatureDeclaration, public_graph.SharedFeatureGraph)
    ):
        raise ValueError("unsupported feature declaration")
    result = {
        "meta": strategy.STRATEGY_META,
        "semantics": strategy.STRATEGY_SEMANTICS,
        "description": strategy.STRATEGY_DESCRIPTION,
        "limits": strategy.STRATEGY_LIMITS,
        "hooks": [
            name
            for name in (
                "compute_features",
                "compute_signals",
                "build_single_signals",
                "build_target_weights",
                "build_time_ok",
                "build_board_time_ok",
                "reset_runtime_state",
            )
            if callable(getattr(strategy, name, None))
        ],
        "feature_declaration": None
        if declaration is None
        else public_graph.graph_manifest(declaration)
        if isinstance(declaration, public_graph.SharedFeatureGraph)
        else {
            "graph_id": declaration.graph_id,
            "input_names": list(declaration.input_names),
            "output_names": list(declaration.output_names),
            "output_dtypes": declaration.output_dtypes,
        },
    }
    return strategy, result


def _panel_view(request):
    rows = request.get("rows")
    if type(rows) is not int or rows < 0:
        raise ValueError("invalid panel rows")
    columns = received_columns(request.get("columns"), expected_rows=rows)
    stock_ids = received_array(request.get("stock_ids"), expected_rows=rows)
    date_ids = received_array(request.get("date_ids"), expected_rows=rows)
    if stock_ids.dtype != np.dtype("int64") or date_ids.dtype != np.dtype("int64"):
        raise ValueError("invalid panel ids")
    eligibility = request.get("universe_eligible")
    if eligibility is not None:
        eligibility = received_array(eligibility, expected_rows=rows)
        if eligibility.dtype != np.dtype(bool):
            raise ValueError("invalid universe eligibility")
    return public_api.received_panel_view(columns, stock_ids, date_ids, eligibility), columns


def _compute_candidate(request, strategy, op):
    if op == "timing":
        frame = received_frame(request["frame"])
        kind, code = request["kind"], request["code"]
        with public_timing.timing_input(kind, code, frame):
            result = (
                strategy.build_time_ok(request["stock_code"]) if kind == "index" else strategy.build_board_time_ok(code)
            )
        return {"frame": frame_payload(result)}
    if op == "targets":
        from numbers import Real

        weights = strategy.build_target_weights(TargetWeightContext(request["context"]))
        if weights is not None:
            if not isinstance(weights, Mapping) or any(
                not isinstance(value, Real) or isinstance(value, (bool, np.bool_)) for value in weights.values()
            ):
                raise ValueError("target weights must be a numeric mapping or None")
            weights = {name: float(value) for name, value in weights.items()}
        return {"weights": weights}
    if op == "single":
        frame = received_frame(request["frame"])
        return {"frame": frame_payload(strategy.build_single_signals(frame))}
    view, columns = _panel_view(request)
    if op == "node":
        if not isinstance(strategy.FEATURE_GRAPH, public_graph.SharedFeatureGraph):
            raise ValueError("node callback requires a graph")
        result = {"columns": public_graph.execute_node(strategy.FEATURE_GRAPH, request["node_id"], columns, view)}
    elif op == "features":
        output = strategy.compute_features(view)
        if not isinstance(output, public_api.FeatureBatch):
            raise ValueError("feature callback must return FeatureBatch")
        result = {"columns": dict(output.columns)}
    else:
        output = strategy.compute_signals(view)
        if not isinstance(output, public_api.SignalBatch):
            raise ValueError("signal callback must return SignalBatch")
        if np.asarray(output.buy_raw).dtype != np.dtype(bool) or np.asarray(output.sell_raw).dtype != np.dtype(bool):
            raise ValueError("signals must be boolean arrays")
        result = {
            "buy_raw": np.asarray(output.buy_raw),
            "sell_raw": np.asarray(output.sell_raw),
            "columns": dict(output.columns),
        }
    return result


def _experiment(request):
    source = request.get("code")
    if type(source) is not str or len(source.encode("utf-8")) > 200000:
        raise ValueError("invalid experiment code")
    namespace = {"data": request.get("data", {})}
    exec(compile(source, "experiment.py", "exec"), namespace)
    result = namespace.get("result")
    if type(result) is not dict:
        raise ValueError("experiment must set a data-only result dictionary")
    return result


def main():
    _install_author_api()
    strategy = None
    # Cgroup is configured by the trusted launcher, never candidate metadata.
    with open("/sys/fs/cgroup/memory.max", encoding="ascii") as handle:
        array_budget = int(handle.read().strip()) // 2
    assembler = MessageAssembler(max_array_bytes=array_budget)
    while True:
        encoded = sys.stdin.buffer.readline(MAX_FRAME_BYTES + 1)
        if not encoded:
            return 0
        if len(encoded) > MAX_FRAME_BYTES:
            return 2
        request = assembler.feed(encoded)
        if request is None:
            continue
        identity = request.get("id")
        result = None
        try:
            if (
                type(request.get("version")) is not int
                or request.get("version") != PROTOCOL_VERSION
                or request.get("op") not in _OPERATIONS
            ):
                raise ValueError("unsupported protocol operation")
            op = request["op"]
            if op == "close":
                return 0
            if op == "load":
                strategy, result = _load_candidate(request, strategy)
            elif op == "experiment":
                result = _experiment(request)
            elif strategy is None:
                raise ValueError("candidate is not loaded")
            elif op == "reset":
                strategy.reset_runtime_state()
                result = {}
            else:
                result = _compute_candidate(request, strategy, op)
            response = {"version": PROTOCOL_VERSION, "id": identity, "ok": True, "result": result}
        except Exception as exc:
            diagnostic = {"code": "candidate_execution_failed"}
            if isinstance(exc, SyntaxError):
                diagnostic.update(code="candidate_syntax_error", line=exc.lineno, column=exc.offset)
            response = {"version": PROTOCOL_VERSION, "id": identity, "ok": False, "diagnostic": diagnostic}
        for frame in message_frames(response):
            sys.stdout.buffer.write(frame)
        sys.stdout.buffer.flush()
        # The preceding feature arrays can be as large as the next request.
        del request, result, response
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
