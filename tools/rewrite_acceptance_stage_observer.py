"""Opt-in, closed feature-phase observation for serial frozen Web replay.

This collector supports only the original one-worker protocol. Missing hooks,
unsupported execution paths and incomplete phases never produce measurements.
It retains scalar events only; product imports remain lazy and source-isolated.
"""

from __future__ import annotations

import sys
import threading
from collections import Counter
from functools import wraps
from time import perf_counter

CONTRACT = "closed-serial-feature-phase-v1"
NODE_FIELD = "batch_shared_feature_node_count"
PARALLEL_FIELDS = tuple(
    f"batch_shared_parallel_{scope}_{metric}" for scope in ("date", "stock") for metric in ("batches", "sec", "tasks")
)
FIELDS = (NODE_FIELD, *PARALLEL_FIELDS)
TARGETS = {
    "backtest.engines.decision_program_executor": "decision",
    "backtest.engines.panel_wave_executor": "legacy",
    "quant_runtime.planning.execution_plan": "plan",
    "quant_runtime.planning.node_execution": "node",
    "quant_runtime.planning.parallel_execution": "parallel",
}


class StageObserver:
    def __init__(self):
        self.hooks = set()
        self.reset_for_measurement()

    def reset_for_measurement(self):
        if getattr(self, "active", False):
            raise RuntimeError("Cannot reset an open feature observation")
        self.active = False
        self.closed = False
        self.family = None
        self.expected = []
        self.visited = []
        self.events = []
        self.values = None
        self.error = None
        self.graph_closed = False
        self.dispatches = 0
        self.blocks = 0
        self.invocations = 0
        self.node_stack = []

    def _require(self, condition, message):
        if not condition:
            self.error = message
            raise RuntimeError("Stage observation: " + message)

    def _serial(self, instance):
        self._require(int(instance.workers) == 1, "collector requires exactly one worker")
        self.events.append(
            {
                "event": "serial_dispatch",
                "workers": int(instance.workers),
                "executor_present": instance.executor is not None,
            }
        )
        self.dispatches += 1

    def _patch(self, owner, name, wrapper, label):
        original = getattr(owner, name)
        setattr(owner, name, wraps(original)(wrapper(original)))
        self.hooks.add(label)

    def patch_module(self, module):
        kind = TARGETS[module.__name__]
        if kind == "decision":
            self._patch(module.DecisionProgramExecutor, "compute_features", self._phase, "phase")
        elif kind == "legacy":
            cls = module.PanelWaveExecutor
            self._patch(cls, "execute_feature_graph", self._legacy_graph, "legacy_graph")
            self._patch(cls, "execute_feature_node", self._legacy_node, "legacy_node")
            self._patch(cls, "_node_blocks", self._legacy_blocks, "legacy_blocks")
            self._patch(module, "_invoke_feature_node", self._legacy_task, "legacy_task")
        elif kind == "plan":
            self._patch(module.CompiledFeaturePlan, "execute", self._shared_plan, "shared_plan")
        elif kind == "node":
            self._patch(module.FeatureNodeExecutor, "evaluate", self._shared_node, "shared_node")
        elif kind == "parallel":
            cls = module.ParallelFeatureExecutor
            self._patch(cls, "execute", self._shared_dispatch, "shared_dispatch")
            for name in ("_stock", "_date", "_submit"):
                self._patch(cls, name, self._forbid_parallel, name)

    def _phase(self, function):
        def observed(instance, panel, *args, **kwargs):
            self._require(not self.active and not self.closed, "expected exactly one feature phase")
            self.active = True
            self.thread_id = threading.get_ident()
            self.events.append({"event": "features_enter", "rows": int(panel.row_count)})
            try:
                result = function(instance, panel, *args, **kwargs)
                self._finish(instance.timings)
                return result
            except BaseException as exc:
                self.error = self.error or f"feature phase failed: {type(exc).__name__}"
                self.values = None
                raise
            finally:
                self.active = False

        return observed

    def _start_graph(self, family, nodes):
        self._require(self.family is None, "multiple feature graphs")
        self.family = family
        self.expected = [str(node.node_id) for node in nodes]
        self._require(bool(self.expected), "empty feature graph")
        self.events.append(
            {
                "event": "graph_enter",
                "family": family,
                "nodes": list(self.expected),
                "scopes": [str(node.scope) for node in nodes],
            }
        )

    def _legacy_graph(self, function):
        def observed(instance, panel, *args, **kwargs):
            if not self.active:
                return function(instance, panel, *args, **kwargs)
            nodes = tuple(instance.descriptor.plan.feature_graph.topological_nodes())
            self._start_graph("legacy_feature_graph", nodes)
            self._serial(instance)
            result = function(instance, panel, *args, **kwargs)
            self.graph_closed = True
            self.events.append({"event": "graph_exit"})
            return result

        return observed

    def _legacy_node(self, function):
        def observed(instance, panel, store, node, *args, **kwargs):
            if not self.active:
                return function(instance, panel, store, node, *args, **kwargs)
            self._serial(instance)
            self.node_stack.append(str(node.node_id))
            started = perf_counter()
            try:
                result = function(instance, panel, store, node, *args, **kwargs)
                self.visited.append(str(node.node_id))
                self.events.append(
                    {
                        "event": "node_exit",
                        "node": str(node.node_id),
                        "scope": str(node.scope),
                        "elapsed_sec": perf_counter() - started,
                    }
                )
                return result
            finally:
                self.node_stack.pop()

        return observed

    def _legacy_blocks(self, function):
        def observed(instance, panel, node, *args, **kwargs):
            result = function(instance, panel, node, *args, **kwargs)
            if self.active:
                self._require(bool(self.node_stack), "blocks outside observed node")
                self._require(int(instance.workers) == 1 and len(result) == 1, "nonserial legacy blocks")
                self.blocks += len(result)
                self.events.append({"event": "blocks", "node": str(node.node_id), "count": len(result)})
            return result

        return observed

    def _legacy_task(self, function):
        def observed(*args, **kwargs):
            if self.active:
                self._require(
                    threading.get_ident() == self.thread_id and bool(self.node_stack),
                    "legacy task escaped observed serial node",
                )
                self.invocations += 1
                self.events.append({"event": "task_invoke", "node": self.node_stack[-1]})
            return function(*args, **kwargs)

        return observed

    def _shared_plan(self, function):
        def observed(instance, *args, **kwargs):
            if not self.active:
                return function(instance, *args, **kwargs)
            self._require(int(kwargs.get("parallel_workers", 1)) == 1, "nonserial shared plan")
            self._start_graph("shared_compiled_plan", instance.nodes)
            result = function(instance, *args, **kwargs)
            self.graph_closed = True
            self.events.append({"event": "graph_exit"})
            return result

        return observed

    def _shared_node(self, function):
        def observed(instance, node, *args, **kwargs):
            result = function(instance, node, *args, **kwargs)
            if self.active:
                self.visited.append(str(node.node_id))
                self.events.append({"event": "node_evaluated", "node": str(node.node_id), "scope": str(node.scope)})
            return result

        return observed

    def _shared_dispatch(self, function):
        def observed(instance, *args, **kwargs):
            if self.active:
                self._serial(instance)
            result = function(instance, *args, **kwargs)
            if self.active:
                self._require(result[1] is False, "parallel result in serial protocol")
            return result

        return observed

    def _forbid_parallel(self, function):
        def observed(*args, **kwargs):
            if self.active:
                self.events.append({"event": "unexpected_parallel_boundary", "name": function.__name__})
                self._require(False, "parallel boundary entered in serial protocol")
            return function(*args, **kwargs)

        return observed

    def _finish(self, timings):
        self._require(self.graph_closed and self.family is not None, "graph observation did not close")
        self._require(Counter(self.expected) == Counter(self.visited), "node coverage incomplete")
        self._require(self.dispatches > 0, "no observed dispatch")
        required = {"phase"}
        if self.family == "legacy_feature_graph":
            required.update({"legacy_graph", "legacy_node", "legacy_blocks", "legacy_task"})
            self._require(self.blocks == self.invocations == len(self.visited), "legacy task coverage incomplete")
        else:
            required.update({"shared_plan", "shared_node", "shared_dispatch", "_stock", "_date", "_submit"})
        self._require(required <= self.hooks, "required hook missing")
        # The entire graph closed with every node and serial dispatch accounted
        # for, and all parallel entry points guarded. The empty observed set of
        # parallel events therefore has count and elapsed sum zero. This is not
        # a fallback for absent native fields or an incomplete observation.
        values = {name: float(sum(())) for name in PARALLEL_FIELDS}
        values[NODE_FIELD] = float(len(self.visited))
        if self.family == "shared_compiled_plan":
            self._require(
                all(name in timings and timings[name] == value for name, value in values.items()),
                "native shared telemetry disagrees with observation",
            )
        else:
            self._require(not set(FIELDS).intersection(timings), "legacy field unexpectedly already present")
            timings.update(values)
        self.values = values
        self.closed = True
        self.events.append({"event": "features_exit", "complete": True})

    def evidence(self):
        self._require(
            self.closed and self.values is not None and self.error is None, "no complete measured feature phase"
        )
        return {
            "contract": CONTRACT,
            "complete": True,
            "family": self.family,
            "graph_node_granularity": "native nodes in each actual execution graph",
            "value_origin": "closed_observation"
            if self.family == "legacy_feature_graph"
            else "native_verified_by_observer",
            "units": {name: "seconds" if name.endswith("_sec") else "count" for name in FIELDS},
            "values": dict(self.values),
            "hooks": sorted(self.hooks, key=str.casefold),
            "events": list(self.events),
        }


def install():
    observer = StageObserver()

    class ObservedLoader:
        def __init__(self, loader):
            self.loader = loader

        def create_module(self, spec):
            create = getattr(self.loader, "create_module", None)
            return create(spec) if create else None

        def exec_module(self, module):
            self.loader.exec_module(module)
            observer.patch_module(module)

        def __getattr__(self, name):
            return getattr(self.loader, name)

    class ObserverFinder:
        def find_spec(self, fullname, path=None, target=None):
            if fullname not in TARGETS:
                return None
            for finder in sys.meta_path:
                if finder is self:
                    continue
                spec = finder.find_spec(fullname, path, target)
                if spec is not None:
                    if spec.loader is None:
                        raise ImportError("Observed product module has no loader")
                    spec.loader = ObservedLoader(spec.loader)
                    return spec
            return None

    for name in sorted(TARGETS, key=str.casefold):
        if name in sys.modules:
            observer.patch_module(sys.modules[name])
    sys.meta_path.insert(0, ObserverFinder())
    return observer
