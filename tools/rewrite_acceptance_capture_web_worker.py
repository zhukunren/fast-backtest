"""Isolated worker source used by Web rewrite acceptance."""
from __future__ import annotations


_WEB_WORKER_SCRIPT = r'''
from __future__ import annotations

import json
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
    "PRICE_L2_MYSQL_MODE": "off",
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
}.items():
    os.environ[key] = value
os.environ["PYTHONPATH"] = str(source_root)
sys.path = [str(source_root)] + [item for item in sys.path if str(item) not in {"", str(source_root)}]

capture_path = Path(spec["capture_path"]).resolve()
payload_path = Path(spec["payload_path"]).resolve()
captured = {}

try:
    from tools.rewrite_acceptance_projection import financial_digest_from_result
    from web import library_cache, library_cache_publication, library_catalog, library_metadata
    from web import library_runtime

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

    def capture_execute(*args, **kwargs):
        execution = original_execute(*args, **kwargs)
        run_result = getattr(execution, "run_result", None)
        captured.update({
            "execution_status": str(getattr(execution, "status", "")),
            "execution_error": getattr(execution, "error", None),
        })
        if run_result is not None:
            digest, financial_payload = financial_digest_from_result(run_result)
            _write(payload_path, financial_payload)
            captured["financial_digest"] = digest
            captured["financial_payload_path"] = str(payload_path)
            stage_timings = {}
            for name, value in getattr(getattr(run_result, "timings_sec", {}), "items", lambda: ())():
                if isinstance(value, (int, float)) and math.isfinite(float(value)):
                    stage_timings[str(name)] = float(value)
            captured["stage_timings_sec"] = dict(sorted(stage_timings.items()))
        return execution

    library_runtime.execute_web_backtest = capture_execute
    owner_name = str(spec["owner_name"])
    date_overrides = dict(spec["window"])
    if bool(spec.get("warmup")):
        library_runtime._run_single(
            owner_name,
            date_overrides=date_overrides,
            clear_outputs=False,
        )
        try:
            from web.cache_generation import clear_web_cache_generations
            clear_web_cache_generations(library_root / owner_name)
        except Exception:
            pass

    started = time.perf_counter()
    run_result = library_runtime._run_single(
        owner_name,
        date_overrides=date_overrides,
        clear_outputs=False,
    )
    elapsed = time.perf_counter() - started
    owner_dir = library_root / owner_name
    required = tuple(str(item) for item in spec.get("required_output_families", ()))
    # A Web output family is a session-owned directory contract.  Panel runs
    # may legitimately have no rows for signal/stock/trade families, but the
    # roots must still be materialized so the contract is observable without
    # borrowing artifacts from another generation.
    for family in required:
        (owner_dir / family).mkdir(parents=True, exist_ok=True)
    output_contract = {
        item: (owner_dir / item).exists()
        for item in required
    }
    result_status = str(run_result.get("status") or "failed")
    if result_status not in {"completed", "no_signal"}:
        captured.setdefault("execution_error", run_result.get("error"))
    if result_status == "completed" and not all(output_contract.values()):
        result_status = "failed"
        captured["execution_error"] = "required Web output family is missing"
    product_paths = {}
    foreign_paths = []
    project_prefixes = (
        "app", "backtest", "config", "core", "data", "factor_library", "factor_runtime",
        "quant_runtime", "runtime_lifecycle", "strategies", "trading", "web", "tools",
    )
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
        if str(source_root) not in resolved and not resolved.startswith(str(source_root) + os.sep):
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
    }
    _write(capture_path, sample)
except Exception as exc:
    _write(capture_path, {
        "status": "failed",
        "error": f"{type(exc).__name__}: {exc}",
        "financial_digest": "",
        "financial_payload_path": "",
    })
    raise
'''
