"""Version-bound JSHS bridge. Framework imports are isolated in this module/API."""

from __future__ import annotations

import contextlib
import copy
import json
import logging
import time
import uuid
from dataclasses import asdict, replace
from pathlib import Path

from .identity import digest, file_sha256, json_value
from .runtime_guard import BRIDGE_SCHEMA as BRIDGE_SCHEMA
from .runtime_guard import runtime_identity as runtime_identity


def bind_program_config(cfg, program):
    return replace(cfg, strategy=replace(cfg.strategy, module=str(program.path)))


def preflight_descriptor(descriptor, cfg=None, *, execution=None):
    """Validate actual metadata against the adapter's real runtime contract."""
    from backtest.engines.contracts import resolve_execution
    from strategies.api import RuntimeEnvironment, preflight_strategy_requirements

    if cfg is not None and str(getattr(cfg.panel, "pit_snapshot_root", "") or "").strip():
        raise ValueError("this batch adapter does not bind configured PIT snapshots; use a PIT-capable session adapter")
    if execution is None:
        execution = resolve_execution(
            str(cfg.portfolio.engine) if cfg is not None else "legacy",
            str(cfg.run.run_mode) if cfg is not None else "curve",
        )
    if (
        descriptor.plan.execution_mode != "panel"
        or descriptor.advanced.portfolio_construction.mode == "target_weight"
        or execution.run_mode != "curve"
        or execution.engine_id not in {"legacy", "slot", "slot_broker", "broker"}
    ):
        raise ValueError("candidate adapter supports only signal panel + curve with legacy/slot/slot_broker/broker")
    environment = RuntimeEnvironment.standard_v1(
        panel_source=str(cfg.panel.source) if cfg is not None else "parquet",
        portfolio_engine=str(cfg.portfolio.engine) if cfg is not None else execution.engine_id,
        run_mode=str(cfg.run.run_mode) if cfg is not None else execution.run_mode,
        execution=execution,
    )
    return preflight_strategy_requirements(
        spec=descriptor.spec,
        strategy=descriptor.strategy,
        advanced_spec=descriptor.advanced,
        runtime=environment,
    )


def load_profile(path: Path, *, output_root: Path, validate_adapter: bool = True):
    from config import apply_config_overrides, load_config

    path = Path(path).resolve()
    profile = json.loads(path.read_text(encoding="utf-8"))
    if profile.get("schema_version") != 1 or set(profile) - {"schema_version", "config_overrides", "data_directory"}:
        raise ValueError("profile needs schema_version=1, config_overrides and optional data_directory")
    overrides = profile.get("config_overrides")
    if not isinstance(overrides, dict):
        raise ValueError("config_overrides must be an object")
    required = {"panel.path", "backtest.start_time", "backtest.end_time", "portfolio.engine", "run.run_mode"}
    if required - set(overrides):
        raise ValueError(f"profile must explicitly bind {sorted(required - set(overrides), key=str.casefold)}")
    overrides = copy.deepcopy(overrides)
    for name in ("panel.path", "panel.pit_snapshot_root"):
        if overrides.get(name):
            value = Path(overrides[name])
            overrides[name] = str((value if value.is_absolute() else path.parent / value).resolve())
    panel_path = Path(overrides["panel.path"])
    data_directory = Path(profile.get("data_directory") or (panel_path if panel_path.is_dir() else panel_path.parent))
    if not data_directory.is_absolute():
        data_directory = path.parent / data_directory
    data_directory = data_directory.resolve()
    output_root = Path(output_root).resolve()
    overrides.update(
        {
            "paths.data_root": str(output_root),
            "paths.local_data_dir": data_directory,
            "paths.signal_data": str(output_root / "signal_data"),
            "paths.stock_data": str(output_root / "stock_data"),
            "paths.trade_data": str(output_root / "trade_data"),
            "paths.return_date": str(output_root / "return_date"),
            "paths.return_date_with_returns": str(output_root / "return_date_with_returns"),
            "paths.net_value_unique_date": str(output_root / "net_value_unique_date"),
            "run.clear_outputs": False,
            "run.clear_all_tables": False,
            "run.plot_net_value": False,
            "run.quiet": True,
            "run.profile_timing": True,
            "performance.outer_workers": 1,
        }
    )
    overrides.setdefault("performance.kernel_threads", 1)
    cfg = apply_config_overrides(load_config(), overrides)
    compatible = str(cfg.run.run_mode) == "curve" and str(cfg.portfolio.engine) in {
        "legacy",
        "slot",
        "slot_broker",
        "broker",
    }
    if validate_adapter and not compatible:
        raise ValueError(
            "this adapter supports curve with legacy/slot/slot_broker/broker; other modes need another adapter"
        )
    if validate_adapter and str(getattr(cfg.panel, "pit_snapshot_root", "") or "").strip():
        raise ValueError("this batch adapter does not bind configured PIT snapshots; use a PIT-capable session adapter")
    from backtest.engines import ENGINE_REGISTRY
    from core.contracts.config_validation import validate_config

    errors, _ = validate_config(cfg, engine_catalog=ENGINE_REGISTRY)
    if errors:
        raise ValueError("; ".join(errors))
    return cfg, {"LOCAL_DATA_DIR": str(cfg.paths.local_data_dir)}


def input_identity(cfg):
    from core.runtime.data_paths import resolve_local_data_dir
    from data.batch_panel_inputs import market_input_files, market_input_stamp
    from data.timing_readers import board_member_input_path

    references = {board_member_input_path()}
    local_root = resolve_local_data_dir(cfg)
    if local_root is not None:
        # Freeze the reader's local lookup namespace, including aliases under
        # prices/. A runtime read outside this set cannot fall back to the network.
        for directory in (local_root, local_root / "prices"):
            if directory.is_dir():
                references.update(
                    path.resolve()
                    for path in sorted(directory.iterdir(), key=lambda p: p.name.casefold())
                    if path.is_file() and path.suffix.casefold() in {".csv", ".json"}
                )
    paths = tuple(sorted(set(market_input_files(cfg)) | references, key=lambda p: str(p).casefold()))
    stamps = market_input_stamp(paths)
    manifests = {str(path): file_sha256(path) for path in paths if path.is_file() and path.suffix == ".json"}
    return {
        "stamps": stamps,
        "manifests": manifests,
        "reference_files": [str(path) for path in sorted(references, key=lambda p: str(p).casefold())],
        "reference_policy": "frozen_local_only_v1",
    }


def safe_config_identity(cfg) -> dict:
    values = asdict(cfg)
    values.pop("tushare", None)  # Maintenance credentials are not part of backtest identity.
    return json_value(values)


def framework_capability_ids() -> tuple[str, ...]:
    from strategies.authoring.capabilities import list_capabilities

    return list_capabilities()


def authoring_catalog(profile: Path | None = None, selected=()) -> dict:
    """Read the full framework catalog without selecting investment formulas."""
    from backtest.engines.contracts import resolve_execution
    from strategies.authoring.capabilities import list_capabilities
    from strategies.authoring.capability_details import capability_details, composition_guidance, explain_composition
    from strategies.authoring.fields import field_catalog_payload

    request = {}
    conditions = None
    if profile is not None:
        cfg, _ = load_profile(
            profile, output_root=Path(profile).resolve().parent / "output" / "authoring", validate_adapter=False
        )
        request = {
            "portfolio_engine": str(cfg.portfolio.engine),
            "run_mode": str(cfg.run.run_mode),
            "start_date": cfg.backtest.start_time,
            "end_date": cfg.backtest.end_time,
        }
        conditions = safe_config_identity(cfg)
    execution = resolve_execution(request.get("portfolio_engine"), request.get("run_mode", "curve"))
    records = []
    for name in sorted(list_capabilities(), key=str.casefold):
        record = capability_details(name, request, execution=execution)
        if profile is None:
            record["availability"] = "requires_profile"
            record["availability_reason"] = (
                "fix the engine, mode, window and data before evaluating runtime availability"
            )
        records.append(record)
    selected = tuple(sorted(set(selected), key=str.casefold))
    unknown = sorted(set(selected) - set(list_capabilities()), key=str.casefold)
    if unknown:
        raise ValueError(f"unknown framework capabilities: {unknown}")
    composition = (
        explain_composition(list(selected), request, execution=execution) if selected and profile is not None else None
    )
    return {
        "profile_bound": profile is not None,
        "request": request,
        "fixed_conditions": conditions,
        "capabilities": records,
        "selected": list(selected),
        "composition": composition,
        "field_catalog": field_catalog_payload(),
        "composition_guidance": composition_guidance(),
        "input_evidence": "not_inspected; field catalog and runtime availability do not establish actual input coverage",
        "adapter": {
            "execution_mode": "panel",
            "run_mode": "curve",
            "engines": ["broker", "legacy", "slot", "slot_broker"],
            "compatible_with_profile": None
            if profile is None
            else (
                request["run_mode"] == "curve"
                and request["portfolio_engine"] in {"broker", "legacy", "slot", "slot_broker"}
                and not str(getattr(cfg.panel, "pit_snapshot_root", "") or "").strip()
            ),
            "other_execution_shapes": "strategies/templates/README.md; an explicit batch adapter is required before bulk execution",
        },
    }


def capability_report(program, cfg, *, execution=None) -> dict:
    from backtest.engines.contracts import resolve_execution
    from strategies.authoring.capabilities import list_capabilities
    from strategies.authoring.capability_details import capability_details, explain_composition

    from .candidates import execution_adapter

    program = execution_adapter(program)
    request = {
        "portfolio_engine": str(cfg.portfolio.engine),
        "run_mode": str(cfg.run.run_mode),
        "start_date": cfg.backtest.start_time,
        "end_date": cfg.backtest.end_time,
        "portfolio_num_j": program.metadata.get("portfolio_num_j", 1),
        "portfolio_num_i": program.metadata.get("portfolio_num_i", 1),
    }
    if execution is None:
        execution = resolve_execution(cfg.portfolio.engine, cfg.run.run_mode)
    records = []
    for name in sorted(list_capabilities(), key=str.casefold):
        item = capability_details(name, request, execution=execution)
        records.append(
            {
                key: item.get(key)
                for key in (
                    "id",
                    "availability",
                    "availability_reason",
                    "execution_stage",
                    "depends_on",
                    "conflicts_with",
                    "decision_roles",
                )
            }
        )
    selected = program.spec.get("capabilities", [])
    composition = explain_composition(selected, request, execution=execution) if selected else None
    return {
        "request": request,
        "capabilities": records,
        "composition": composition,
        "input_evidence": "not_inspected; registry availability is not proof of physical inputs",
        "adapter": "panel_signal_curve",
        "author_protocol": program.kind,
        "count_unit": program.count_unit,
        "feature_reuse": "same source owner + complete pure dependencies"
        if program.feature_reuse
        else "explicit pure FeatureGraph and cross-section nodes only; opaque native hooks remain uncached",
    }


def _feature_affinity(descriptor, payload):
    """Suggest a warm worker using only the dependencies of a compiled pure feature graph."""
    shared = descriptor.plan.shared_plan
    nodes = getattr(shared.feature_plan, "nodes", ())
    if not nodes or any(not node.pure or not node.deterministic for node in nodes):
        return None
    names = {name for inputs in shared.parameter_dependencies.values() for name in inputs}
    values = payload["values"]
    if not names <= values.keys():
        return None
    # Some explicit graphs bind already resolved values under their declared
    # parameter names rather than using ParamRef. This is still only a hint.
    for node in nodes:
        for name, value in node.params.items():
            if name in values and type(value) is type(values[name]) and value == values[name]:
                names.add(name)
    return payload["assembly_id"], {name: values[name] for name in sorted(names, key=str.casefold)}


class EngineSession:
    """One serial resident owner; each execution creates a fresh framework context."""

    def __init__(
        self,
        cfg,
        program,
        root: Path,
        *,
        feature_cache_bytes: int,
        raw_cache_bytes: int,
        use_raw_cache=True,
        export_observations=False,
        market_root: Path | None = None,
    ):
        from backtest.engines.contracts import resolve_execution
        from data.batch_panel_inputs import BatchPanelInputs

        from .validity import PrefixIndexCache

        cfg = bind_program_config(cfg, program)
        self.cfg = cfg
        self.execution = resolve_execution(cfg.portfolio.engine, cfg.run.run_mode)
        self.program = program
        self.root = Path(root)
        self.instance_id = uuid.uuid4().hex
        self.export_observations = export_observations
        from .candidates import execution_adapter

        self.adapter = execution_adapter(program)
        self.inputs_identity = input_identity(cfg)
        self._input_files = tuple(Path(item[0]) for item in self.inputs_identity["stamps"])
        self.context_identity = digest({"config": safe_config_identity(cfg), "inputs": self.inputs_identity})
        behavior_config = safe_config_identity(cfg)
        behavior_config.pop("paths", None)
        behavior_config.get("strategy", {}).pop("module", None)
        self.behavior_context = digest({"inputs": self.inputs_identity, "config": behavior_config})
        caches = self.adapter.create_caches(feature_cache_bytes)
        self.features, self.node_backend = caches.features, caches.nodes
        self.prefix_indexes = PrefixIndexCache()
        self.raw = (
            BatchPanelInputs(
                root / "market_inputs" if market_root is None else market_root,
                cfg=cfg,
                max_bytes=max(1, raw_cache_bytes),
                before_retention_change=self.prefix_indexes.clear,
            )
            if use_raw_cache
            else None
        )
        self.logger = logging.getLogger(f"strategy_lab.{id(self)}")
        self.logger.addHandler(logging.NullHandler())
        self.logger.propagate = False
        report = capability_report(program, cfg, execution=self.execution)
        composition = report["composition"] or {}
        if composition.get("unsupported") or composition.get("conflicts"):
            raise ValueError(f"unsupported capability composition: {composition}")

    def check_inputs(self) -> None:
        from data.batch_panel_inputs import market_input_stamp

        if file_sha256(self.program.path) != self.program.source_sha256:
            raise ValueError("batch source changed during execution")
        if market_input_stamp(self._input_files) != tuple(tuple(item) for item in self.inputs_identity["stamps"]):
            raise ValueError("market input changed during execution")

    def execute(self, candidate: dict, *, include_result: bool = False) -> dict:
        from backtest.context import RunControl, prepare_backtest
        from backtest.orchestration import run_prepared_backtest
        from backtest.result import CurvePayload
        from config.app_config import session_config_scope
        from core.contracts.execution import get_execution_policy
        from data.timing_readers import frozen_reference_inputs

        from .feature_cache import FeatureBank
        from .validity import PanelPrefixAudit, PrefixViolation

        input_guard_started = time.perf_counter()
        self.check_inputs()
        input_guard_sec = time.perf_counter() - input_guard_started
        raw_before = self.raw.stats() if self.raw is not None else {}
        parameters = candidate["parameters"]
        started = time.perf_counter()
        descriptor = self.adapter.build(candidate, features=self.features, context_identity=self.context_identity)
        compile_sec = time.perf_counter() - started
        strategy = descriptor.strategy
        nodes = self.node_backend.bind(descriptor) if self.node_backend is not None else None
        node_before = self.node_backend.stats() if self.node_backend is not None else None
        requirements = preflight_descriptor(descriptor, self.cfg, execution=self.execution)
        probe_features = FeatureBank(0) if self.features is not None else None
        audit = PanelPrefixAudit(
            candidate_id=candidate["candidate_id"],
            context=self.behavior_context,
            descriptor_factory=lambda: self.adapter.build(
                candidate, features=probe_features, context_identity=self.context_identity
            ),
            prefix_indexes=self.prefix_indexes,
            retention_headroom=self.raw.retention_headroom if self.raw is not None else None,
        )
        with session_config_scope(self.cfg), frozen_reference_inputs(self.inputs_identity["reference_files"]):
            prepared = prepare_backtest(
                cfg=self.cfg,
                spec=descriptor.spec,
                risk_cfg=descriptor.risk_control,
                execution_policy=get_execution_policy(self.cfg),
                execution=self.execution,
                artifact_policy="none",
                strategy=strategy,
                strategy_descriptor=descriptor,
                requirements=requirements,
            )
            with self.raw.run_scope() if self.raw is not None else contextlib.nullcontext():
                try:
                    result = run_prepared_backtest(
                        prepared,
                        control=RunControl(),
                        logger=self.logger,
                        run_id=candidate.get("task_id", candidate["candidate_id"]),
                        market_inputs=self.raw,
                        execution_cache=nodes,
                        panel_signal_check=audit,
                    )
                except PrefixViolation as exc:
                    self.check_inputs()
                    return {
                        "candidate_id": candidate["candidate_id"],
                        "worker_instance_id": self.instance_id,
                        "status": "invalid",
                        "error": str(exc),
                        "duration_sec": time.perf_counter() - started,
                        "metrics": None,
                        "timings_sec": audit.timer.snapshot(),
                        "prefix_index_task_delta": audit.index_delta,
                        "prefix_index_retained_bytes": self.prefix_indexes.retained_bytes,
                        "strategy_evidence": {"behavior_context": self.behavior_context},
                        "validity": audit.evidence,
                    }
        input_guard_started = time.perf_counter()
        self.check_inputs()
        input_guard_sec += time.perf_counter() - input_guard_started
        payload = result.payload
        if not isinstance(payload, CurvePayload):
            raise TypeError("signal curve adapter received a non-curve result")
        metrics = payload.metrics
        from .behavior import execution_evidence

        observation = execution_evidence(payload)
        summary = {
            "worker_instance_id": self.instance_id,
            "candidate_id": candidate["candidate_id"],
            "status": "completed" if metrics is not None else "no_signal",
            "duration_sec": time.perf_counter() - started,
            "metrics": asdict(metrics) if metrics is not None else None,
            "stage_counts": result.diagnostics.values.get("stage_counts", {}),
            "stage_bytes": result.diagnostics.values.get("stage_bytes", {}),
            "timings_sec": {
                **result.timings_sec,
                "candidate_validation_compile": compile_sec,
                "input_identity_guard": input_guard_sec,
                **audit.timer.snapshot(),
            },
            "provenance": asdict(result.provenance),
            "feature_cache": self.features.stats()
            if self.features is not None
            else {"disabled": True, "reason": "no native cross-candidate pure feature contract"},
            "market_inputs": self.raw.stats() if self.raw is not None else {"disabled": True},
            "strategy_evidence": {
                **self.adapter.evidence(parameters),
                "signal_fingerprint": getattr(strategy, "_composition_signal_fingerprint", None),
                "signal_fingerprint_scope": "aligned raw buy/sell and numeric priority on this input; not trade equivalence",
                "behavior_context": self.behavior_context,
                "buy_intent_rows": getattr(strategy, "_composition_buy_rows", None),
                "sell_intent_rows": getattr(strategy, "_composition_sell_rows", None),
                **observation,
                "declared_capabilities": sorted(set(self.program.spec.get("capabilities", [])), key=str.casefold),
                "configured_capabilities": list(descriptor.requirements.capabilities),
                "cross_section_methods": sorted({item.method for item in descriptor.advanced.cross_section_specs}),
                "feature_scope": descriptor.spec.feature_scope,
                "scope": "configured requirements and observed framework timings; no independent-alpha certification",
            },
            "validity": audit.evidence,
            "prefix_index_task_delta": audit.index_delta,
            "prefix_index_retained_bytes": self.prefix_indexes.retained_bytes,
        }
        if self.raw is not None:
            summary["market_inputs_task_delta"] = {
                key: value - raw_before[key]
                for key, value in self.raw.stats().items()
                if key
                in {
                    "hits",
                    "misses",
                    "uncached_views",
                    "annotation_hits",
                    "annotation_misses",
                    "annotation_admission_rejections",
                    "annotation_map_sec",
                    "annotation_size_sec",
                    "annotation_panel_sec",
                    "view_builds",
                    "view_opens",
                    "view_lock_wait_sec",
                    "view_build_sec",
                    "view_open_sec",
                    "lease_hit_sec",
                    "view_fallback_sec",
                }
            }
        if self.node_backend is not None:
            node_after = self.node_backend.stats()
            graph_enabled = hasattr(descriptor.plan.shared_plan.feature_plan, "nodes")
            summary["node_cache"] = {
                "kind": "pure_source_nodes",
                "lifecycle_totals": node_after,
                "task_delta": {
                    key: value - node_before[key]
                    for key, value in node_after.items()
                    if isinstance(value, (int, float))
                },
                "feature_graph_enabled": graph_enabled,
                "cross_section_enabled": bool(descriptor.advanced.cross_section_specs),
            }
            summary["feature_cache"] = {
                "disabled": not graph_enabled,
                "kind": "pure_source_graph" if graph_enabled else "opaque_hook_uncached",
                "node_lifecycle_totals": node_after,
            }
        if self.node_backend is not None:
            summary["feature_affinity"] = _feature_affinity(descriptor, parameters)
        json_value(summary)  # Do not publish non-finite summary values as successful evidence.
        if self.export_observations:
            from .observations import save_observations

            export_started = time.perf_counter()
            summary["observations"] = save_observations(
                self.root,
                payload,
                candidate_id=candidate["candidate_id"],
                task_id=candidate.get("task_id", candidate["candidate_id"]),
                context=self.behavior_context,
            )
            summary["timings_sec"]["observation_export"] = time.perf_counter() - export_started
            summary["duration_sec"] = time.perf_counter() - started
        if include_result:
            summary["_run_result"] = result
        return summary

    def close(self) -> None:
        if self.features is not None:
            self.features.clear()
        if self.node_backend is not None:
            self.node_backend.clear()
        if self.raw is not None:
            self.raw.close()
