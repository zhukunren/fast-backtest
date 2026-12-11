"""Isolated worker source used by Web rewrite acceptance."""

from __future__ import annotations

_WEB_WORKER_SCRIPT = r"""
from __future__ import annotations

import json
import hashlib
import importlib.util
from importlib.machinery import PathFinder
import math
import os
from pathlib import Path
import shutil
import sys
import time


def _write(path: Path, payload: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=True, sort_keys=True), encoding="utf-8")


spec = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
source_root = Path(spec["source_root"]).resolve()
stage_root = Path(spec["stage_root"]).resolve()
library_root = stage_root / "web" / "strategy_library"
data_root = Path(spec["data_root"]).resolve()
for key, value in {
    "LOCAL_DATA_DIR": str(data_root),
    "SAMPLE_DATA_DIR": str(data_root),
    "DATA_ROOT": str(stage_root / "data"),
    "PRICE_PANEL_SOURCE": "parquet",
    "PRICE_PANEL_PATH": str(Path(spec["price_panel"]).resolve()),
    "RUN_QUIET": "1",
    "PLOT_NET_VALUE": "0",
    "CLEAR_OUTPUTS": "0",
    "CLEAR_ALL_TABLES": "0",
    "PRICE_L2_CACHE": "0",
    "PRICE_L2_WRITE": "0",
    "PYTHONDONTWRITEBYTECODE": "1",
    # The acceptance worker executes a staged copy outside the selected
    # source root.  It is still isolated to this disposable subprocess; the
    # production loader remains repo-scoped by default.
    "ALLOW_UNSAFE_STRATEGY_PATH": "1",
    "OUTER_WORKERS": "1",
    "KERNEL_THREADS": "1",
    "OPENBLAS_NUM_THREADS": "1",
    "MKL_NUM_THREADS": "1",
    "OMP_NUM_THREADS": "1",
    "NUMEXPR_NUM_THREADS": "1",
    "NUMBA_NUM_THREADS": "1",
    "PROFILE_TIMING": "0" if spec.get("final_return_only") else "1",
}.items():
    os.environ[key] = value
source_paths = [str(p) for p in (source_root, source_root / "src", source_root / "projects/factor_research/src") if p.is_dir()]
os.environ["PYTHONPATH"] = os.pathsep.join(source_paths)
sys.path = source_paths + [item for item in sys.path if item and str(item) not in source_paths]

project_prefixes = (
    "app", "backtest", "config", "core", "data", "factor_library", "factor_runtime",
    "quant_runtime", "runtime_lifecycle", "strategies", "strategy_library", "trading", "web", "tools",
)


class SelectedSourceFinder:
    def find_spec(self, fullname, path=None, target=None):
        if fullname.split(".", 1)[0] not in project_prefixes:
            return None
        # Editable-install finders can otherwise supply missing modules from
        # the working checkout even after sys.path selects the baseline.
        selected = PathFinder.find_spec(fullname, source_paths if path is None else path)
        if selected is None:
            raise ModuleNotFoundError(f"module {fullname!r} is absent from the selected source", name=fullname)
        if selected.origin and not Path(selected.origin).resolve().is_relative_to(source_root):
            raise ImportError(f"module {fullname!r} escaped the selected source")
        return selected


sys.meta_path.insert(0, SelectedSourceFinder())


def import_from_source(*names, optional=False):
    # Select the implementation shipped in this revision before importing it.
    for name in names:
        if any(Path(root).joinpath(*name.split(".")).with_suffix(".py").is_file() for root in source_paths):
            return importlib.import_module(name)
    if optional:
        return None
    raise ModuleNotFoundError(f"selected source contains none of {names!r}", name=names[0])


capture_path = Path(spec["capture_path"]).resolve()
payload_path = Path(spec["payload_path"]).resolve()
captured = {}
observed_result = None
network_attempts = []


def deny_network(*args, **kwargs):
    network_attempts.append({"operation": "network_fallback", "attempt": len(network_attempts) + 1})
    raise RuntimeError("Frozen Web replay forbids network fallback")


import socket
socket.socket.connect = deny_network
socket.socket.connect_ex = deny_network
socket.create_connection = deny_network

try:
    stage_observer = None
    if spec.get("stage_observer_path"):
        if spec.get("final_return_only"):
            raise ValueError("Stage observation requires a feature timing capture")
        evidence_path = Path(spec["stage_observer_evidence_path"])
        evidence_path.unlink(missing_ok=True)
        collector_path = Path(spec["stage_observer_path"])
        collector_bytes = collector_path.read_bytes()
        if hashlib.sha256(collector_bytes).hexdigest() != spec["stage_observer_sha256"]:
            raise ValueError("Stage observer hash mismatch")
        collector_spec = importlib.util.spec_from_file_location("_acceptance_stage_observer", collector_path)
        collector = importlib.util.module_from_spec(collector_spec)
        exec(compile(collector_bytes, str(collector_path), "exec"), collector.__dict__)
        if collector.CONTRACT != spec["stage_observer_contract"]:
            raise ValueError("Stage observer contract mismatch")
        stage_observer = collector.install()
    if spec.get("final_return_only") and sys.platform == "win32":
        # This acceptance scope has no timing requirement. Bound only the
        # disposable worker's physical residency; Windows can page its full
        # unchanged computation without consuming the system safety reserve.
        import ctypes
        from ctypes import wintypes
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.GetCurrentProcess.restype = wintypes.HANDLE
        kernel.SetProcessWorkingSetSizeEx.argtypes = (
            wintypes.HANDLE, ctypes.c_size_t, ctypes.c_size_t, wintypes.DWORD,
        )
        kernel.SetProcessWorkingSetSizeEx.restype = wintypes.BOOL
        if not kernel.SetProcessWorkingSetSizeEx(
            kernel.GetCurrentProcess(), 32 * 1024**2, 1024**3,
            0x00000002 | 0x00000004,  # HARDWS_MIN_DISABLE | HARDWS_MAX_ENABLE
        ):
            raise ctypes.WinError(ctypes.get_last_error())
    if spec.get("oracle_path") and not spec.get("final_return_only"):
        oracle_path = Path(spec["oracle_path"])
        if hashlib.sha256(oracle_path.read_bytes()).hexdigest() != spec["oracle_sha256"]:
            raise ValueError("Acceptance oracle hash mismatch")
        oracle_spec = importlib.util.spec_from_file_location("_acceptance_projection", oracle_path)
        oracle = importlib.util.module_from_spec(oracle_spec)
        oracle_spec.loader.exec_module(oracle)
        financial_digest_from_result = oracle.financial_digest_from_result
    elif not spec.get("final_return_only"):
        financial_digest_from_result = import_from_source(
            "tools._support.performance.rewrite_acceptance_projection", "tools._support.rewrite_acceptance_projection",
        ).financial_digest_from_result
    execution_trust = import_from_source("web.strategies.execution_trust", "web.strategy_execution_trust", optional=True)
    if execution_trust is not None:
        os.environ["WEB_STRATEGY_DEPLOYMENT_MANIFEST"] = str(source_root / "config/strategy-deployment.json")
        original_source = Path(spec["original_source_path"]).resolve()
        staged_source = library_root / spec["owner_name"] / original_source.name
        source_digest = hashlib.sha256(staged_source.read_bytes()).hexdigest()
        if (original_source, source_digest) not in execution_trust._deployment_entries():
            raise ValueError("Acceptance source is not registered in the selected deployment")
        deployment = stage_root / "deployment.json"
        _write(deployment, {"version": 1, "trusted_sources": [{"path": str(staged_source), "sha256": source_digest}]})
        os.environ["WEB_STRATEGY_DEPLOYMENT_MANIFEST"] = str(deployment)
    verified_indices = []
    for item in spec.get("frozen_indices", ()):
        path = Path(item["path"]).resolve()
        if not path.is_relative_to(data_root) or hashlib.sha256(path.read_bytes()).hexdigest() != item["sha256"]:
            raise ValueError("Frozen Web index hash/binding mismatch")
        verified_indices.append(item)
    if verified_indices:
        from data import akshare_source
        for name in ("_load_akshare", "read_index_daily_from_akshare", "read_board_index_daily_from_akshare"):
            if hasattr(akshare_source, name):
                setattr(akshare_source, name, deny_network)
    if spec.get("final_return_only"):
        # Serial Arrow decoding avoids concurrent temporary buffers. It does
        # not change the frozen rows, columns, ordering or strategy math.
        import pyarrow as pa
        pa.set_cpu_count(1)
        pa.set_io_thread_count(1)
        from config import get_config
        from web import execution as final_execution

        owner_dir = library_root / spec["owner_name"]
        metadata = import_from_source("web.library.metadata", "web.library_metadata")
        run_config = import_from_source("web.runs.config", "web.run_config")
        local_config = metadata._parse_strategy_config(owner_dir / "config.ini")
        local_config["strategy.module"] = str(owner_dir / Path(spec["original_source_path"]).name)
        overrides = run_config.build_library_run_overrides(
            local_config, output_root=owner_dir / "runtime", date_overrides=dict(spec["window"]),
        )
        # The original Web execution/session/engine chain is retained. Export
        # and cache publication are output-only and unnecessary for this scope.
        final_execution.export_run = lambda *args, **kwargs: None
        execution = final_execution.execute_web_backtest(base_cfg=get_config(reload=True), overrides=overrides)
        if network_attempts:
            raise RuntimeError("Frozen return-only replay attempted network fallback")
        if execution.status != "completed" or execution.run_result is None:
            raise RuntimeError("return-only backtest did not produce a curve: " + str(execution.error or execution.status))
        payload = execution.run_result.payload
        metrics = getattr(payload, "metrics", None)
        nav = getattr(metrics, "final_net_value", None)
        if isinstance(nav, bool) or not isinstance(nav, (int, float)) or not math.isfinite(float(nav)):
            raise ValueError("final net value is missing or non-finite")
        nav = float(nav)
        foreign = []
        for module_name, module in list(sys.modules.items()):
            file_name = getattr(module, "__file__", None)
            if module_name.split(".", 1)[0] in project_prefixes and file_name and not Path(file_name).resolve().is_relative_to(source_root):
                foreign.append(str(Path(file_name).resolve()))
        if foreign:
            raise RuntimeError("return-only product import escaped selected source")
        _write(capture_path, {
            "status": "completed", "scope": "final_cumulative_return_only",
            "final_net_value": nav, "final_cumulative_return": nav - 1.0,
            "final_net_value_hex": nav.hex(), "final_cumulative_return_hex": (nav - 1.0).hex(),
            "engine_id": getattr(payload, "engine_id", ""),
            "window": spec["window"], "import_isolation_ok": True,
            "network_fallback_attempts": network_attempts, "performance_evaluated": False,
            "resident_memory_policy": "win32_hard_max_1_gib" if sys.platform == "win32" else "system_default",
        })
        raise SystemExit(0)
    from web import execution as web_execution
    from web import exporter as web_exporter
    library_cache = import_from_source("web.library.cache", "web.library_cache")
    library_cache_publication = import_from_source("web.library.cache_publication", "web.library_cache_publication")
    library_catalog = import_from_source("web.domains.library.catalog", "web.library.catalog", "web.library_catalog")
    library_metadata = import_from_source("web.library.metadata", "web.library_metadata")
    library_runtime = import_from_source("web.library.runtime", "web.library_runtime")
    web_exporter._web_data_dir = lambda run_id: stage_root / "web" / "data" / run_id

    for module in (
        library_runtime,
        library_metadata,
        library_cache,
        library_cache_publication,
        library_catalog,
    ):
        if hasattr(module, "LIBRARY_ROOT"):
            module.LIBRARY_ROOT = library_root

    original_execute = library_runtime.execute_web_backtest
    boundary_timings = {}

    def measure_boundary(name, function):
        def measured(*args, **kwargs):
            started = time.perf_counter()
            try:
                return function(*args, **kwargs)
            finally:
                boundary_timings[name] = boundary_timings.get(name, 0.0) + time.perf_counter() - started
        return measured

    web_execution.export_run = measure_boundary("web_export", web_execution.export_run)
    library_cache_publication._publish_cache = measure_boundary(
        "library_publication", library_cache_publication._publish_cache,
    )
    measured_execute = measure_boundary("web_execution", original_execute)

    def capture_execute(*args, **kwargs):
        global observed_result
        execution = measured_execute(*args, **kwargs)
        run_result = getattr(execution, "run_result", None)
        captured.update({
            "execution_status": str(getattr(execution, "status", "")),
            "execution_error": getattr(execution, "error", None),
        })
        if run_result is not None:
            observed_result = run_result
            stage_timings = {}
            for name, value in getattr(getattr(run_result, "timings_sec", {}), "items", lambda: ())():
                if not isinstance(value, bool) and isinstance(value, (int, float)) and math.isfinite(float(value)) and value >= 0:
                    stage_timings[str(name)] = float(value)
            captured["stage_timings_sec"] = dict(sorted(stage_timings.items()))
        return execution

    library_runtime.execute_web_backtest = capture_execute
    owner_name = str(spec["owner_name"])
    date_overrides = dict(spec["window"])
    if bool(spec.get("warmup")):
        warm_result = library_runtime._run_single(
            owner_name,
            date_overrides=date_overrides,
            clear_outputs=False,
        )
        if str(warm_result.get("status")) not in {"completed", "no_signal"}:
            raise RuntimeError("warm-up failed: " + str(warm_result.get("error")))
        from app.runtime_service import get_runtime_host
        cache_generation = import_from_source("web.cache.generation", "web.cache_generation")
        cache_generation.clear_web_cache_generations(library_root / owner_name)
        host = get_runtime_host()
        host.execution_cache.clear()

    if stage_observer is not None:
        stage_observer.reset_for_measurement()
    captured.clear()
    observed_result = None
    boundary_timings.clear()
    started = time.perf_counter()
    run_result = library_runtime._run_single(
        owner_name,
        date_overrides=date_overrides,
        clear_outputs=False,
    )
    elapsed = time.perf_counter() - started
    measurement_path = spec.get("measurement_path")
    if measurement_path:
        marker = Path(measurement_path)
        temporary = marker.with_suffix(".tmp")
        _write(temporary, {"finished_at": time.perf_counter()})
        temporary.replace(marker)
        deadline = time.monotonic() + 10
        while not marker.with_suffix(".ack").exists():
            if time.monotonic() >= deadline:
                raise RuntimeError("Acceptance resource observer did not acknowledge product completion")
            time.sleep(0.005)
    if stage_observer is not None:
        evidence = stage_observer.evidence()
        evidence["collector_sha256"] = spec["stage_observer_sha256"]
        _write(evidence_path, evidence)
        captured["stage_telemetry"] = {
            "contract": evidence["contract"], "collector_sha256": spec["stage_observer_sha256"],
            "evidence_path": str(evidence_path), "evidence_sha256": hashlib.sha256(evidence_path.read_bytes()).hexdigest(),
        }
    if observed_result is not None:
        digest, financial_payload = financial_digest_from_result(observed_result)
        _write(payload_path, financial_payload)
        captured["financial_digest"] = digest
        captured["financial_payload_path"] = str(payload_path)
    captured.setdefault("stage_timings_sec", {}).update(boundary_timings)
    owner_dir = library_root / owner_name
    required = tuple(str(item) for item in spec.get("required_output_families", ()))
    # A Web output family is a session-owned directory contract.  Panel runs
    # may legitimately have no rows for signal/stock/trade families, but the
    # roots must still be materialized so the contract is observable without
    # borrowing artifacts from another generation.
    output_contract = {
        item: (owner_dir / item).exists()
        for item in required
    }
    result_status = str(run_result.get("status") or "failed")
    if network_attempts:
        result_status = "failed"
        captured["execution_error"] = "Frozen Web replay attempted network fallback"
    if result_status not in {"completed", "no_signal"}:
        captured.setdefault("execution_error", run_result.get("error"))
    if result_status == "completed" and not all(output_contract.values()):
        result_status = "failed"
        captured["execution_error"] = "required Web output family is missing"
    product_paths = {}
    foreign_paths = []
    for module_name, module in sorted(sys.modules.items(), key=lambda item: item[0].casefold()):
        if not module_name.split(".", 1)[0] in project_prefixes:
            continue
        file_name = getattr(module, "__file__", None)
        if not file_name:
            continue
        try:
            resolved = str(Path(file_name).resolve())
        except OSError:
            continue
        product_paths[module_name] = resolved
        if not Path(resolved).is_relative_to(source_root):
            foreign_paths.append(resolved)
    source_identity = {
        "source_root": str(source_root),
        "product_import_count": len(product_paths),
        "product_imports": product_paths,
        "foreign_product_imports": sorted(set(foreign_paths)),
        "import_isolation_ok": not foreign_paths,
    }
    if not source_identity["import_isolation_ok"]:
        result_status = "failed"
        captured["execution_error"] = "product import escaped the selected source root"
    sample = {
        "status": result_status,
        "error": captured.get("execution_error"),
        "financial_digest": captured.get("financial_digest", ""),
        "financial_payload_path": captured.get("financial_payload_path", ""),
        "core_wall_sec": float(elapsed),
        "stage_timings_sec": captured.get("stage_timings_sec", {}),
        "run_result": run_result,
        "output_contract": output_contract,
        "source_identity": source_identity,
        "oracle_sha256": spec.get("oracle_sha256"),
        "verified_index_inputs": verified_indices,
        "network_fallback_attempts": network_attempts,
        "measurement_scope": "complete_product_call_excluding_financial_oracle",
    }
    if stage_observer is not None:
        sample["stage_telemetry"] = captured["stage_telemetry"]
    _write(capture_path, sample)
except Exception as exc:
    _write(capture_path, {
        "status": "failed",
        "error": f"{type(exc).__name__}: {exc}",
        "financial_digest": "",
        "financial_payload_path": "",
    })
    raise
"""
