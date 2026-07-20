"""Evaluate generated paper strategies for isolated runtime and causal conformance.

The parent process runs the repository's static and security checks before any
candidate code is executed.  A statically accepted candidate is then evaluated
in a fresh isolated Python child process with a deterministic market fixture.
This is a conformance probe, not a hostile-code sandbox.
"""
from __future__ import annotations

import argparse
import ast
import hashlib
import json
import os
import subprocess
import sys
from types import ModuleType
from pathlib import Path
from typing import Any, Mapping, Sequence


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

SCHEMA_VERSION = 3
DEFAULT_TIMEOUT_SEC = 10.0
FIXTURE_ROWS = 320
PREFIX_CUTOFF_ROWS = 240
FIXTURE_VARIANTS = ("diagnostic", "confirmation")
DEFAULT_ENDPOINT = "diagnostic"
KEY_COLUMNS = ("trade_date", "stock_code")
OHLCV_COLUMNS = ("open", "high", "low", "close", "volume")
PRESERVED_COLUMNS = (*KEY_COLUMNS, *OHLCV_COLUMNS)
REQUIRED_SIGNAL_COLUMNS = (
    "buy_signal_raw",
    "sell_signal_raw",
    "buy_signal",
    "sell_signal",
    "direction",
)
SHARED_CHECK_NAMES = (
    "canonical_guardrails",
    "network_disabled",
    "importability",
    "canonical_strategy_binding",
    "native_v1_instantiation",
    "callable_trade_function",
)
ENDPOINT_CHECK_NAMES = (
    "dataframe_result",
    "required_signal_columns",
    "numeric_finite_score",
    "input_ohlcv_key_preservation",
    "determinism",
    "null_stress",
    "prefix_invariance",
)
CHECK_NAMES = (*SHARED_CHECK_NAMES, *ENDPOINT_CHECK_NAMES)
OPTIONAL_FIXTURE_COLUMNS = (
    "amount",
    "main_net_inflow",
    "net_amount",
    "net_amount_rate",
    "net_mf_amount",
    "pct_chg",
    "pre_close",
    "turnover_rate",
)


def _error_payload(exc: BaseException) -> dict[str, str]:
    return {"type": type(exc).__name__, "message": str(exc)}


def _not_run_check(reason: str) -> dict[str, Any]:
    return {"passed": False, "status": "not_run", "reason": reason}


def _endpoints_not_run(endpoint: str, reason: str) -> dict[str, dict[str, Any]]:
    return {
        endpoint: {
            "variant": endpoint,
            "checks": {name: _not_run_check(reason) for name in ENDPOINT_CHECK_NAMES},
            "passed": False,
        }
    }


def _runtime_not_run(
    reason: str,
    *,
    endpoint: str,
    require_canonical_v1: bool = True,
) -> dict[str, Any]:
    return {
        "attempted": False,
        "completed": False,
        "timed_out": False,
        "exit_code": None,
        "endpoint": endpoint,
        "interface_mode": "canonical_v1" if require_canonical_v1 else "legacy_module_function",
        "checks": {name: _not_run_check(reason) for name in CHECK_NAMES},
        "endpoints": _endpoints_not_run(endpoint, reason),
        "endpoint_passed": False,
        "passed": False,
    }


def _validate_endpoint(endpoint: Any) -> str:
    if not isinstance(endpoint, str) or endpoint not in FIXTURE_VARIANTS:
        raise ValueError(
            "endpoint must be exactly one of: " + ", ".join(FIXTURE_VARIANTS)
        )
    return endpoint


def _static_evaluation(source: str, *, source_id: str) -> dict[str, Any]:
    from strategies.code_security import validate_strategy_code_security
    from strategies.static_check import check_strategy_source

    syntax_ok = True
    syntax_error: dict[str, str] | None = None
    try:
        compile(source, source_id, "exec")
    except BaseException as exc:
        syntax_ok = False
        syntax_error = _error_payload(exc)

    try:
        static_report = check_strategy_source(source, path=source_id)
    except BaseException as exc:
        static_report = {
            "ok": False,
            "path": source_id,
            "issues": [
                {
                    "severity": "error",
                    "code": "static_check_exception",
                    "message": str(exc),
                }
            ],
        }

    security_ok = True
    security_error: dict[str, str] | None = None
    try:
        validate_strategy_code_security(source, source=source_id)
    except BaseException as exc:
        security_ok = False
        security_error = _error_payload(exc)

    static_ok = bool(static_report.get("ok"))
    return {
        "syntax_ok": syntax_ok,
        "syntax_error": syntax_error,
        "domain_static_ok": static_ok,
        "domain_static_report": static_report,
        "security_ok": security_ok,
        "security_error": security_error,
        "accepted": bool(syntax_ok and static_ok and security_ok),
    }


def _child_environment() -> dict[str, str]:
    allowed = (
        "COMSPEC",
        "PATH",
        "PATHEXT",
        "SYSTEMDRIVE",
        "SYSTEMROOT",
        "TEMP",
        "TMP",
        "WINDIR",
    )
    env = {name: os.environ[name] for name in allowed if name in os.environ}
    env.update(
        {
            "PYTHONIOENCODING": "utf-8",
            "PYTHONUTF8": "1",
            "OMP_NUM_THREADS": "1",
            "OPENBLAS_NUM_THREADS": "1",
            "MKL_NUM_THREADS": "1",
            "NUMEXPR_NUM_THREADS": "1",
        }
    )
    return env


def _parse_child_output(stdout: str) -> dict[str, Any]:
    payload = json.loads(stdout)
    if not isinstance(payload, dict):
        raise ValueError("worker output must be a JSON object")
    return payload


def _run_child(
    source: str,
    *,
    source_id: str,
    timeout_sec: float,
    require_canonical_v1: bool,
    endpoint: str,
) -> dict[str, Any]:
    command = [sys.executable, "-I", str(Path(__file__).resolve()), "--_worker"]
    payload = json.dumps(
        {
            "endpoint": endpoint,
            "require_canonical_v1": bool(require_canonical_v1),
            "source": source,
            "source_id": source_id,
        },
        ensure_ascii=True,
        sort_keys=True,
    )
    try:
        completed = subprocess.run(
            command,
            input=payload,
            text=True,
            encoding="utf-8",
            errors="replace",
            capture_output=True,
            check=False,
            cwd=str(ROOT),
            env=_child_environment(),
            timeout=max(0.1, float(timeout_sec)),
            creationflags=int(getattr(subprocess, "CREATE_NO_WINDOW", 0)),
        )
    except subprocess.TimeoutExpired as exc:
        return {
            "attempted": True,
            "completed": False,
            "timed_out": True,
            "exit_code": 124,
            "timeout_sec": float(timeout_sec),
            "stdout": str(exc.stdout or "")[-2000:],
            "stderr": str(exc.stderr or "")[-2000:],
            "endpoint": endpoint,
            "interface_mode": (
                "canonical_v1" if require_canonical_v1 else "legacy_module_function"
            ),
            "checks": {name: _not_run_check("worker_timeout") for name in CHECK_NAMES},
            "endpoints": _endpoints_not_run(endpoint, "worker_timeout"),
            "endpoint_passed": False,
            "passed": False,
        }

    common = {
        "attempted": True,
        "completed": completed.returncode == 0,
        "timed_out": False,
        "exit_code": int(completed.returncode),
        "stderr": str(completed.stderr or "")[-2000:],
    }
    if completed.returncode != 0:
        return {
            **common,
            "stdout": str(completed.stdout or "")[-2000:],
            "endpoint": endpoint,
            "interface_mode": (
                "canonical_v1" if require_canonical_v1 else "legacy_module_function"
            ),
            "checks": {name: _not_run_check("worker_nonzero_exit") for name in CHECK_NAMES},
            "endpoints": _endpoints_not_run(endpoint, "worker_nonzero_exit"),
            "endpoint_passed": False,
            "passed": False,
        }
    try:
        worker_result = _parse_child_output(str(completed.stdout or ""))
    except (json.JSONDecodeError, ValueError) as exc:
        return {
            **common,
            "stdout": str(completed.stdout or "")[-2000:],
            "worker_protocol_error": _error_payload(exc),
            "endpoint": endpoint,
            "interface_mode": (
                "canonical_v1" if require_canonical_v1 else "legacy_module_function"
            ),
            "checks": {name: _not_run_check("invalid_worker_output") for name in CHECK_NAMES},
            "endpoints": _endpoints_not_run(endpoint, "invalid_worker_output"),
            "endpoint_passed": False,
            "passed": False,
        }
    worker_result.update(common)
    selected_passed = bool(
        worker_result.get("passed")
        and all(
            bool((worker_result.get("checks") or {}).get(name, {}).get("passed"))
            for name in CHECK_NAMES
        )
    )
    worker_result["endpoint_passed"] = selected_passed
    worker_result["passed"] = selected_passed
    return worker_result


def _invalid_endpoint_report(
    source: Any,
    *,
    source_id: str,
    requested_endpoint: Any,
    require_canonical_v1: bool,
    error: BaseException,
) -> dict[str, Any]:
    normalized_source = source if isinstance(source, str) else ""
    requested = (
        requested_endpoint[:200]
        if isinstance(requested_endpoint, str)
        else f"<{type(requested_endpoint).__name__}>"
    )
    error_payload = {"type": "EndpointSelectionError", "message": str(error)}
    reason = "invalid_endpoint_selection"
    return {
        "artifact_type": "paper_strategy_runtime_conformance",
        "schema_version": SCHEMA_VERSION,
        "source_id": source_id,
        "source_sha256": hashlib.sha256(normalized_source.encode("utf-8")).hexdigest(),
        "endpoint": None,
        "requested_endpoint": requested,
        "interface_mode": "canonical_v1" if require_canonical_v1 else "legacy_module_function",
        "input_error": error_payload,
        "static": {
            "syntax_ok": False,
            "syntax_error": None,
            "domain_static_ok": False,
            "domain_static_report": {
                "ok": False,
                "issues": [],
                "status": "not_run",
                "reason": reason,
            },
            "security_ok": False,
            "security_error": None,
            "accepted": False,
        },
        "runtime": {
            "attempted": False,
            "completed": False,
            "timed_out": False,
            "exit_code": None,
            "endpoint": None,
            "requested_endpoint": requested,
            "interface_mode": (
                "canonical_v1" if require_canonical_v1 else "legacy_module_function"
            ),
            "checks": {name: _not_run_check(reason) for name in CHECK_NAMES},
            "endpoints": {},
            "endpoint_passed": False,
            "passed": False,
        },
        "endpoint_passed": False,
        "passed": False,
    }


def evaluate_source(
    source: str,
    *,
    source_id: str = "<source>",
    timeout_sec: float = DEFAULT_TIMEOUT_SEC,
    require_canonical_v1: bool = True,
    endpoint: str = DEFAULT_ENDPOINT,
) -> dict[str, Any]:
    """Evaluate one source string and return a fail-closed structured report.

    The default is the formal canonical-V1 interface.  Historical generated
    corpora that predate the Strategy binding can be audited with
    ``require_canonical_v1=False``; that compatibility mode is never selected
    implicitly.  Each call evaluates exactly one selected endpoint in its own
    isolated subprocess; confirmation must be requested explicitly after
    candidate selection.
    """
    try:
        selected_endpoint = _validate_endpoint(endpoint)
    except ValueError as exc:
        return _invalid_endpoint_report(
            source,
            source_id=source_id,
            requested_endpoint=endpoint,
            require_canonical_v1=bool(require_canonical_v1),
            error=exc,
        )
    if not isinstance(source, str):
        source = ""
        input_error: dict[str, str] | None = {
            "type": "TypeError",
            "message": "source must be a string",
        }
    else:
        input_error = None
    source_hash = hashlib.sha256(source.encode("utf-8")).hexdigest()
    static_result = _static_evaluation(source, source_id=source_id)
    if input_error is not None:
        static_result["accepted"] = False
    runtime = (
        _run_child(
            source,
            source_id=source_id,
            timeout_sec=timeout_sec,
            require_canonical_v1=bool(require_canonical_v1),
            endpoint=selected_endpoint,
        )
        if static_result["accepted"]
        else _runtime_not_run(
            "static_or_security_rejection",
            endpoint=selected_endpoint,
            require_canonical_v1=bool(require_canonical_v1),
        )
    )
    passed = bool(static_result["accepted"] and runtime.get("passed"))
    return {
        "artifact_type": "paper_strategy_runtime_conformance",
        "schema_version": SCHEMA_VERSION,
        "source_id": source_id,
        "source_sha256": source_hash,
        "endpoint": selected_endpoint,
        "interface_mode": "canonical_v1" if require_canonical_v1 else "legacy_module_function",
        "input_error": input_error,
        "static": static_result,
        "runtime": runtime,
        "endpoint_passed": passed,
        "passed": passed,
    }


def _read_result_payload(result: Path | str | Mapping[str, Any]) -> tuple[dict[str, Any], str]:
    if isinstance(result, Mapping):
        return dict(result), "<result_json>"
    if isinstance(result, Path):
        path = result
    elif isinstance(result, str) and result.lstrip().startswith("{"):
        payload = json.loads(result)
        if not isinstance(payload, dict):
            raise ValueError("result JSON must decode to an object")
        return payload, "<result_json>"
    else:
        path = Path(str(result))
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError("result JSON must decode to an object")
    return payload, str(path.resolve())


def _extract_result_code(payload: Mapping[str, Any]) -> str:
    direct = payload.get("code")
    if isinstance(direct, str) and direct.strip():
        return direct
    for field in ("response", "last_message", "result"):
        nested = payload.get(field)
        if isinstance(nested, Mapping):
            code = nested.get("code")
            if isinstance(code, str) and code.strip():
                return code
    raise ValueError("result JSON does not contain a non-empty code field")


def _input_failure(
    source_id: str,
    exc: BaseException,
    *,
    endpoint: str,
    require_canonical_v1: bool = True,
) -> dict[str, Any]:
    error = _error_payload(exc)
    return {
        "artifact_type": "paper_strategy_runtime_conformance",
        "schema_version": SCHEMA_VERSION,
        "source_id": source_id,
        "source_sha256": "",
        "endpoint": endpoint,
        "interface_mode": "canonical_v1" if require_canonical_v1 else "legacy_module_function",
        "input_error": error,
        "static": {
            "syntax_ok": False,
            "syntax_error": error,
            "domain_static_ok": False,
            "domain_static_report": {"ok": False, "issues": []},
            "security_ok": False,
            "security_error": error,
            "accepted": False,
        },
        "runtime": _runtime_not_run(
            "invalid_input",
            endpoint=endpoint,
            require_canonical_v1=bool(require_canonical_v1),
        ),
        "endpoint_passed": False,
        "passed": False,
    }


def evaluate_result_json(
    result: Path | str | Mapping[str, Any],
    *,
    timeout_sec: float = DEFAULT_TIMEOUT_SEC,
    require_canonical_v1: bool = True,
    endpoint: str = DEFAULT_ENDPOINT,
) -> dict[str, Any]:
    """Extract generated source from a result JSON object/file and evaluate it."""
    source_id = str(result.resolve()) if isinstance(result, Path) else "<result_json>"
    try:
        selected_endpoint = _validate_endpoint(endpoint)
    except ValueError as exc:
        return _invalid_endpoint_report(
            "",
            source_id=source_id,
            requested_endpoint=endpoint,
            require_canonical_v1=bool(require_canonical_v1),
            error=exc,
        )
    try:
        payload, source_id = _read_result_payload(result)
        source = _extract_result_code(payload)
    except (OSError, TypeError, ValueError, json.JSONDecodeError) as exc:
        return _input_failure(
            source_id,
            exc,
            endpoint=selected_endpoint,
            require_canonical_v1=bool(require_canonical_v1),
        )
    report = evaluate_source(
        source,
        source_id=source_id,
        timeout_sec=timeout_sec,
        require_canonical_v1=bool(require_canonical_v1),
        endpoint=selected_endpoint,
    )
    report["input_kind"] = "result_json"
    report["candidate_metadata"] = {
        key: payload[key]
        for key in ("category", "condition", "replicate", "task_id")
        if key in payload and isinstance(payload[key], (str, int, float, bool, type(None)))
    }
    return report


def _fixture_design(variant: str) -> dict[str, Any]:
    designs: dict[str, dict[str, Any]] = {
        "diagnostic": {
            "start_date": "2020-01-02",
            "stock_code": "300001.SZ",
            "base_close": 16.0,
            "cycle_phase": 0.0,
            "regimes": (
                (0, 72, "uptrend", 0.0028),
                (72, 144, "range", 0.0001),
                (144, 224, "downtrend", -0.0024),
                (224, FIXTURE_ROWS, "recovery", 0.0032),
            ),
            "shock_rows": ((47, 0.035), (119, -0.042), (198, -0.031), (271, 0.046)),
        },
        "confirmation": {
            "start_date": "2023-01-03",
            "stock_code": "600519.SH",
            "base_close": 28.0,
            "cycle_phase": 1.7,
            "regimes": (
                (0, 58, "drawdown", -0.0017),
                (58, 132, "breakout", 0.0035),
                (132, 206, "range", 0.0),
                (206, 276, "retracement", -0.0028),
                (276, FIXTURE_ROWS, "recovery", 0.0022),
            ),
            "shock_rows": ((31, -0.037), (101, 0.044), (183, 0.029), (249, -0.048)),
        },
    }
    try:
        return designs[variant]
    except KeyError as exc:
        raise ValueError(f"unknown fixture variant: {variant}") from exc


def _make_fixture(
    *,
    variant: str = "diagnostic",
    alternate_future: bool = False,
) -> "Any":
    import numpy as np
    import pandas as pd

    design = _fixture_design(variant)
    position = np.arange(FIXTURE_ROWS, dtype=float)
    integer_position = position.astype(int)
    log_return = np.zeros(FIXTURE_ROWS, dtype=float)
    for start, stop, _name, drift in design["regimes"]:
        log_return[int(start) : int(stop)] = float(drift)
    phase = float(design["cycle_phase"])
    log_return += 0.0038 * np.sin(position / 5.3 + phase)
    log_return += 0.0012 * np.cos(position / 17.0 + phase / 2.0)
    for row, shock in design["shock_rows"]:
        log_return[int(row)] += float(shock)

    close = float(design["base_close"]) * np.exp(np.cumsum(log_return))
    open_price = close * (1.0 + 0.0035 * np.sin(position / 3.7 + phase))
    spread = 0.009 + 0.004 * (1.0 + np.sin(position / 8.0 + phase))
    high = np.maximum(open_price, close) * (1.0 + spread)
    low = np.minimum(open_price, close) * (1.0 - spread)
    volume = (
        1_050_000.0
        * (1.0 + 0.24 * np.sin(position / 9.0 + phase))
        * (1.0 + 0.10 * np.cos(position / 23.0 + phase))
    )
    for row, _shock in design["shock_rows"]:
        start = max(0, int(row) - 1)
        stop = min(FIXTURE_ROWS, int(row) + 2)
        volume[start:stop] *= 1.85

    if alternate_future:
        suffix = np.arange(FIXTURE_ROWS - PREFIX_CUTOFF_ROWS, dtype=float)
        prior = float(close[PREFIX_CUTOFF_ROWS - 1])
        alternate_log_return = -0.008 + 0.006 * np.cos(suffix / 3.0 + phase)
        alt_close = prior * np.exp(np.cumsum(alternate_log_return))
        alt_open = alt_close * (1.0 + 0.009 * np.sin(suffix / 2.4 + phase))
        close[PREFIX_CUTOFF_ROWS:] = alt_close
        open_price[PREFIX_CUTOFF_ROWS:] = alt_open
        high[PREFIX_CUTOFF_ROWS:] = np.maximum(alt_open, alt_close) * 1.027
        low[PREFIX_CUTOFF_ROWS:] = np.minimum(alt_open, alt_close) * 0.973
        volume[PREFIX_CUTOFF_ROWS:] = 2_900_000.0 * (
            1.0 + 0.18 * np.cos(suffix / 4.0 + phase)
        )

    pre_close = np.r_[close[0], close[:-1]]
    pct_chg = (
        np.divide(
            close - pre_close,
            pre_close,
            out=np.zeros_like(close),
            where=pre_close != 0,
        )
        * 100.0
    )
    amount = close * volume * 100.0
    flow = amount * (
        0.012 * np.sin(position / 6.0 + phase)
        + 0.006 * np.cos(position / 15.0 + phase)
    )
    if alternate_future:
        suffix = np.arange(FIXTURE_ROWS - PREFIX_CUTOFF_ROWS, dtype=float)
        flow[PREFIX_CUTOFF_ROWS:] = -amount[PREFIX_CUTOFF_ROWS:] * (
            0.018 + 0.004 * np.sin(suffix / 5.0)
        )

    frame = pd.DataFrame(
        {
            "trade_date": pd.bdate_range(str(design["start_date"]), periods=FIXTURE_ROWS),
            "stock_code": [str(design["stock_code"])] * FIXTURE_ROWS,
            "open": open_price,
            "high": high,
            "low": low,
            "close": close,
            "volume": volume,
            "amount": amount,
            "main_net_inflow": flow,
            "net_amount": flow * 0.8,
            "net_amount_rate": np.divide(flow, amount, out=np.zeros_like(flow), where=amount != 0),
            "net_mf_amount": flow,
            "pct_chg": pct_chg,
            "pre_close": pre_close,
            "turnover_rate": 0.65 + (integer_position % 17) * 0.075,
        }
    )
    return frame.sort_values("trade_date", kind="mergesort").reset_index(drop=True)


def _fixture_metadata(frame: "Any", *, variant: str) -> dict[str, Any]:
    import pandas as pd

    hashed = pd.util.hash_pandas_object(frame, index=True).to_numpy().tobytes()
    design = _fixture_design(variant)
    return {
        "variant": variant,
        "rows": len(frame),
        "stock_code": str(frame["stock_code"].iloc[0]),
        "trade_date_start": frame["trade_date"].iloc[0].isoformat(),
        "trade_date_end": frame["trade_date"].iloc[-1].isoformat(),
        "trade_date_monotonic_increasing": bool(frame["trade_date"].is_monotonic_increasing),
        "regimes": [str(item[2]) for item in design["regimes"]],
        "fixture_sha256": hashlib.sha256(hashed).hexdigest(),
        "prefix_cutoff_rows": PREFIX_CUTOFF_ROWS,
        "preserved_columns": list(PRESERVED_COLUMNS),
        "required_signal_columns": list(REQUIRED_SIGNAL_COLUMNS),
    }


def _block_network() -> None:
    import socket
    import urllib.request

    def denied(*_args: Any, **_kwargs: Any) -> Any:
        raise RuntimeError("network access is disabled by paper runtime conformance")

    class DeniedSocket(socket.socket):
        def connect(self, *_args: Any, **_kwargs: Any) -> Any:
            return denied()

        def connect_ex(self, *_args: Any, **_kwargs: Any) -> Any:
            return denied()

    socket.socket = DeniedSocket
    socket.create_connection = denied
    urllib.request.urlopen = denied


def _frames_equal(left: "Any", right: "Any") -> tuple[bool, str]:
    import pandas as pd

    try:
        pd.testing.assert_frame_equal(
            left,
            right,
            check_dtype=True,
            check_exact=True,
            check_like=False,
            check_names=True,
        )
    except BaseException as exc:
        return False, str(exc)[:1000]
    return True, ""


def _series_equal(left: "Any", right: "Any") -> bool:
    import pandas as pd

    try:
        pd.testing.assert_series_equal(
            left.reset_index(drop=True),
            right.reset_index(drop=True),
            check_dtype=True,
            check_exact=True,
            check_names=True,
        )
    except BaseException:
        return False
    return True


def _invoke(function: Any, frame: "Any", *, reset: Any = None) -> dict[str, Any]:
    import contextlib
    import io
    import pandas as pd

    before = frame.copy(deep=True)
    stdout = io.StringIO()
    stderr = io.StringIO()
    try:
        with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            if callable(reset):
                reset()
            result = function(frame)
    except BaseException as exc:
        return {
            "ok": False,
            "error": _error_payload(exc),
            "stdout": stdout.getvalue()[-1000:],
            "stderr": stderr.getvalue()[-1000:],
            "input_not_mutated": _frames_equal(frame, before)[0],
            "result": None,
        }
    return {
        "ok": True,
        "error": None,
        "stdout": stdout.getvalue()[-1000:],
        "stderr": stderr.getvalue()[-1000:],
        "input_not_mutated": _frames_equal(frame, before)[0],
        "result": result,
        "is_dataframe": isinstance(result, pd.DataFrame),
    }


def _basic_output_checks(invocation: Mapping[str, Any], expected: "Any") -> dict[str, dict[str, Any]]:
    import numpy as np
    import pandas as pd

    result = invocation.get("result")
    is_frame = bool(invocation.get("ok") and isinstance(result, pd.DataFrame))
    dataframe_check: dict[str, Any] = {
        "passed": is_frame,
        "execution_ok": bool(invocation.get("ok")),
        "error": invocation.get("error"),
    }
    if not is_frame:
        failed = {"passed": False, "reason": "trade_function_did_not_return_dataframe"}
        return {
            "dataframe_result": dataframe_check,
            "required_signal_columns": dict(failed),
            "numeric_finite_score": dict(failed),
            "input_ohlcv_key_preservation": {
                **failed,
                "input_not_mutated": bool(invocation.get("input_not_mutated")),
            },
        }

    missing_signals = sorted(set(REQUIRED_SIGNAL_COLUMNS) - set(result.columns), key=str.casefold)
    signal_check = {
        "passed": not missing_signals,
        "required": list(REQUIRED_SIGNAL_COLUMNS),
        "missing": missing_signals,
    }

    score_present = "score" in result.columns
    score_numeric = bool(score_present and pd.api.types.is_numeric_dtype(result["score"].dtype))
    score_finite = False
    if score_numeric:
        try:
            score_finite = bool(np.isfinite(result["score"].to_numpy(dtype=float)).all())
        except (TypeError, ValueError):
            score_finite = False
    score_check = {
        "passed": bool(score_present and score_numeric and score_finite),
        "present": score_present,
        "numeric_dtype": score_numeric,
        "all_finite": score_finite,
    }

    missing_preserved = sorted(set(PRESERVED_COLUMNS) - set(result.columns), key=str.casefold)
    equal_columns: dict[str, bool] = {}
    for column in PRESERVED_COLUMNS:
        equal_columns[column] = bool(
            column in result.columns
            and len(result) == len(expected)
            and _series_equal(result[column], expected[column])
        )
    output_preserved = bool(not missing_preserved and all(equal_columns.values()))
    input_not_mutated = bool(invocation.get("input_not_mutated"))
    preservation_check = {
        "passed": bool(input_not_mutated and output_preserved),
        "input_not_mutated": input_not_mutated,
        "output_preserves_values": output_preserved,
        "missing_columns": missing_preserved,
        "equal_by_column": equal_columns,
    }
    return {
        "dataframe_result": dataframe_check,
        "required_signal_columns": signal_check,
        "numeric_finite_score": score_check,
        "input_ohlcv_key_preservation": preservation_check,
    }


def _optional_columns_used(source: str, namespace: Mapping[str, Any]) -> list[str]:
    used: set[str] = set()
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Subscript):
            continue
        sub = node.slice
        if isinstance(sub, ast.Constant) and isinstance(sub.value, str):
            used.add(sub.value)
    meta = namespace.get("STRATEGY_META")
    if isinstance(meta, Mapping):
        for key in ("required_fields", "required_columns"):
            values = meta.get(key)
            if isinstance(values, (list, tuple)):
                used.update(str(value) for value in values)
    return sorted(used.intersection(OPTIONAL_FIXTURE_COLUMNS), key=str.casefold)


def _prefix_frame(frame: "Any") -> "Any":
    # The fixture is sorted and preservation is checked separately.  Positional
    # slicing keeps malformed date outputs inside this check instead of letting
    # their dtype raise and abort the worker protocol.
    return frame.iloc[:PREFIX_CUTOFF_ROWS].reset_index(drop=True)


def _canonical_binding_shape(source: str) -> dict[str, Any]:
    tree = ast.parse(source)
    factory_import = False
    binding_call = False
    trade_function_keyword = False
    strategy_meta_keyword = False
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module == "strategies.factory":
            factory_import = factory_import or any(
                alias.name == "create_strategy_class" and alias.asname is None for alias in node.names
            )
        value: ast.expr | None = None
        if isinstance(node, ast.Assign) and any(
            isinstance(target, ast.Name) and target.id == "Strategy" for target in node.targets
        ):
            value = node.value
        elif (
            isinstance(node, ast.AnnAssign)
            and isinstance(node.target, ast.Name)
            and node.target.id == "Strategy"
        ):
            value = node.value
        if not (
            isinstance(value, ast.Call)
            and isinstance(value.func, ast.Name)
            and value.func.id == "create_strategy_class"
        ):
            continue
        binding_call = True
        keywords = {item.arg: item.value for item in value.keywords if item.arg is not None}
        trade_function_keyword = isinstance(keywords.get("trade_function"), ast.Name) and (
            keywords["trade_function"].id == "trade_function"
        )
        strategy_meta_keyword = isinstance(keywords.get("strategy_meta"), ast.Name) and (
            keywords["strategy_meta"].id == "STRATEGY_META"
        )
    return {
        "passed": bool(
            factory_import
            and binding_call
            and trade_function_keyword
            and strategy_meta_keyword
        ),
        "factory_import": factory_import,
        "strategy_assignment_call": binding_call,
        "trade_function_keyword": trade_function_keyword,
        "strategy_meta_keyword": strategy_meta_keyword,
    }


def _evaluate_endpoint(
    function: Any,
    *,
    reset: Any,
    source: str,
    namespace: Mapping[str, Any],
    variant: str,
) -> dict[str, Any]:
    import pandas as pd

    checks: dict[str, dict[str, Any]] = {}
    fixture = _make_fixture(variant=variant)
    first = _invoke(function, fixture, reset=reset)
    checks.update(_basic_output_checks(first, _make_fixture(variant=variant)))

    second = _invoke(function, _make_fixture(variant=variant), reset=reset)
    deterministic = False
    deterministic_detail = ""
    if isinstance(first.get("result"), pd.DataFrame) and isinstance(second.get("result"), pd.DataFrame):
        deterministic, deterministic_detail = _frames_equal(first["result"], second["result"])
    checks["determinism"] = {
        "passed": deterministic,
        "both_executions_ok": bool(first.get("ok") and second.get("ok")),
        "detail": deterministic_detail,
        "second_error": second.get("error"),
    }

    stress_columns = _optional_columns_used(source, namespace)
    if stress_columns:
        stress_fixture = _make_fixture(variant=variant)
        first_stress_row = 17 if variant == "diagnostic" else 29
        stress_rows = [first_stress_row, PREFIX_CUTOFF_ROWS - 1, FIXTURE_ROWS - 7]
        for column in stress_columns:
            stress_fixture.loc[stress_rows, column] = float("nan")
        stress = _invoke(function, stress_fixture, reset=reset)
        stress_basic = _basic_output_checks(stress, stress_fixture)
        required_ok = bool(stress_basic["required_signal_columns"]["passed"])
        score_ok = bool(stress_basic["numeric_finite_score"]["passed"])
        signals_non_null = bool(
            isinstance(stress.get("result"), pd.DataFrame)
            and required_ok
            and not stress["result"].loc[:, list(REQUIRED_SIGNAL_COLUMNS)].isna().any().any()
        )
        checks["null_stress"] = {
            "passed": bool(stress.get("ok") and required_ok and score_ok and signals_non_null),
            "status": "applicable",
            "columns": stress_columns,
            "execution_ok": bool(stress.get("ok")),
            "error": stress.get("error"),
            "required_signal_columns": required_ok,
            "numeric_finite_score": score_ok,
            "signals_non_null": signals_non_null,
        }
    else:
        checks["null_stress"] = {
            "passed": True,
            "status": "not_applicable",
            "columns": [],
        }

    prefix_a = _invoke(
        function,
        _make_fixture(variant=variant, alternate_future=False),
        reset=reset,
    )
    prefix_b = _invoke(
        function,
        _make_fixture(variant=variant, alternate_future=True),
        reset=reset,
    )
    invariant = False
    invariant_detail = ""
    compared_rows = 0
    if isinstance(prefix_a.get("result"), pd.DataFrame) and isinstance(prefix_b.get("result"), pd.DataFrame):
        left = _prefix_frame(prefix_a["result"])
        right = _prefix_frame(prefix_b["result"])
        compared_rows = min(len(left), len(right))
        invariant, invariant_detail = _frames_equal(left, right)
    checks["prefix_invariance"] = {
        "passed": invariant,
        "both_executions_ok": bool(prefix_a.get("ok") and prefix_b.get("ok")),
        "cutoff_rows": PREFIX_CUTOFF_ROWS,
        "compared_rows": compared_rows,
        "detail": invariant_detail,
        "first_error": prefix_a.get("error"),
        "second_error": prefix_b.get("error"),
    }

    for name in ENDPOINT_CHECK_NAMES:
        checks.setdefault(name, _not_run_check("endpoint_check_missing"))
    passed = all(bool(checks[name].get("passed")) for name in ENDPOINT_CHECK_NAMES)
    return {
        "variant": variant,
        "fixture": _fixture_metadata(_make_fixture(variant=variant), variant=variant),
        "checks": checks,
        "passed": passed,
    }


def _worker_evaluate(
    source: str,
    *,
    source_id: str,
    require_canonical_v1: bool,
    endpoint: str,
) -> dict[str, Any]:
    import contextlib
    import io

    from core.strategy_protocol import StrategyLike
    from strategies.base import BaseStrategy
    from trading import signal_guardrails

    interface_mode = "canonical_v1" if require_canonical_v1 else "legacy_module_function"
    checks: dict[str, dict[str, Any]] = {}
    expected_guardrail = (ROOT / "trading" / "signal_guardrails.py").resolve()
    observed_guardrail = Path(signal_guardrails.__file__).resolve()
    checks["canonical_guardrails"] = {
        "passed": observed_guardrail == expected_guardrail,
        "module_path": str(observed_guardrail),
    }
    _block_network()
    checks["network_disabled"] = {"passed": True, "mechanism": "socket_and_urlopen_denied"}

    module_name = "paper_runtime_candidate"
    module = ModuleType(module_name)
    module.__file__ = source_id
    module.__package__ = ""
    sys.modules[module_name] = module
    namespace = module.__dict__
    import_stdout = io.StringIO()
    import_stderr = io.StringIO()
    try:
        with contextlib.redirect_stdout(import_stdout), contextlib.redirect_stderr(import_stderr):
            exec(compile(source, source_id, "exec"), namespace, namespace)
    except BaseException as exc:
        checks["importability"] = {
            "passed": False,
            "error": _error_payload(exc),
            "stdout": import_stdout.getvalue()[-1000:],
            "stderr": import_stderr.getvalue()[-1000:],
        }
        for name in CHECK_NAMES:
            checks.setdefault(name, _not_run_check("candidate_not_importable"))
        return {
            "endpoint": endpoint,
            "interface_mode": interface_mode,
            "checks": checks,
            "endpoints": _endpoints_not_run(endpoint, "candidate_not_importable"),
            "endpoint_passed": False,
            "passed": False,
        }
    checks["importability"] = {
        "passed": True,
        "stdout": import_stdout.getvalue()[-1000:],
        "stderr": import_stderr.getvalue()[-1000:],
    }

    binding_shape = _canonical_binding_shape(source)
    checks["canonical_strategy_binding"] = {
        **binding_shape,
        "required": bool(require_canonical_v1),
    }
    if not require_canonical_v1:
        checks["canonical_strategy_binding"]["observed_passed"] = bool(binding_shape["passed"])
        checks["canonical_strategy_binding"]["passed"] = True
        checks["canonical_strategy_binding"]["status"] = "not_required"

    module_function = namespace.get("trade_function")
    module_function_callable = callable(module_function)
    strategy: Any = None
    native_error: dict[str, str] | None = None
    if require_canonical_v1:
        try:
            from strategies.strategy_loader import load_strategy

            strategy = load_strategy(module_name, engine="v1", reload_module=False)
        except BaseException as exc:
            native_error = _error_payload(exc)
        native_ok = bool(
            strategy is not None
            and isinstance(strategy, BaseStrategy)
            and isinstance(strategy, StrategyLike)
            and callable(getattr(strategy, "trade_function", None))
        )
        checks["native_v1_instantiation"] = {
            "passed": native_ok,
            "engine": "v1",
            "loader": "strategies.strategy_loader.load_strategy",
            "zero_argument_instance": strategy is not None,
            "base_strategy_instance": bool(
                strategy is not None and isinstance(strategy, BaseStrategy)
            ),
            "strategy_like": bool(strategy is not None and isinstance(strategy, StrategyLike)),
            "error": native_error,
        }
        selected_function = getattr(strategy, "trade_function", None)
        reset = getattr(strategy, "reset_runtime_state", None)
    else:
        checks["native_v1_instantiation"] = {
            "passed": True,
            "required": False,
            "status": "not_required",
            "engine": "legacy_module_function",
        }
        selected_function = module_function
        reset = namespace.get("reset_runtime_state")

    selected_callable = callable(selected_function)
    checks["callable_trade_function"] = {
        "passed": bool(module_function_callable and selected_callable),
        "module_level_callable": module_function_callable,
        "selected_runtime_callable": selected_callable,
    }
    if not selected_callable or (require_canonical_v1 and strategy is None):
        reason = "native_v1_instantiation_failed" if require_canonical_v1 else "trade_function_not_callable"
        for name in ENDPOINT_CHECK_NAMES:
            checks.setdefault(name, _not_run_check(reason))
        for name in CHECK_NAMES:
            checks.setdefault(name, _not_run_check(reason))
        return {
            "endpoint": endpoint,
            "interface_mode": interface_mode,
            "checks": checks,
            "endpoints": _endpoints_not_run(endpoint, reason),
            "endpoint_passed": False,
            "passed": False,
        }

    endpoint_result = _evaluate_endpoint(
        selected_function,
        reset=reset,
        source=source,
        namespace=namespace,
        variant=endpoint,
    )
    for name in ENDPOINT_CHECK_NAMES:
        checks[name] = endpoint_result["checks"][name]
    for name in CHECK_NAMES:
        checks.setdefault(name, _not_run_check("worker_check_missing"))

    endpoint_passed = all(bool(checks[name].get("passed")) for name in CHECK_NAMES)
    return {
        "endpoint": endpoint,
        "interface_mode": interface_mode,
        "fixture": endpoint_result["fixture"],
        "endpoints": {endpoint: endpoint_result},
        "checks": checks,
        "endpoint_passed": endpoint_passed,
        "passed": endpoint_passed,
    }


def _worker_main() -> int:
    selected_endpoint: str | None = None
    requested_endpoint: Any = None
    try:
        payload = json.loads(sys.stdin.read())
        if not isinstance(payload, dict):
            raise ValueError("worker input must be a JSON object")
        requested_endpoint = payload.get("endpoint")
        selected_endpoint = _validate_endpoint(requested_endpoint)
        source = payload.get("source")
        if not isinstance(source, str):
            raise TypeError("worker source must be a string")
        result = _worker_evaluate(
            source,
            source_id=str(payload.get("source_id") or "<source>"),
            require_canonical_v1=bool(payload.get("require_canonical_v1", True)),
            endpoint=selected_endpoint,
        )
    except BaseException as exc:
        requested = (
            requested_endpoint[:200]
            if isinstance(requested_endpoint, str)
            else f"<{type(requested_endpoint).__name__}>"
        )
        result = {
            "endpoint": selected_endpoint,
            "requested_endpoint": requested,
            "checks": {name: _not_run_check("worker_exception") for name in CHECK_NAMES},
            "endpoints": (
                _endpoints_not_run(selected_endpoint, "worker_exception")
                if selected_endpoint is not None
                else {}
            ),
            "endpoint_passed": False,
            "worker_error": _error_payload(exc),
            "passed": False,
        }
    sys.stdout.write(json.dumps(result, ensure_ascii=True, sort_keys=True))
    return 0


def _expand_input_paths(values: Sequence[str], *, result_json: bool) -> list[Path]:
    paths: list[Path] = []
    for raw in values:
        path = Path(raw)
        if path.is_dir():
            pattern = "result.json" if result_json else "*.py"
            paths.extend(item for item in path.rglob(pattern) if item.is_file())
        else:
            paths.append(path)
    unique = {str(path.resolve()).casefold(): path.resolve() for path in paths}
    return sorted(unique.values(), key=lambda path: str(path).casefold())


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--source",
        action="append",
        default=[],
        help="Python source file or directory (repeatable).",
    )
    parser.add_argument(
        "--source-code",
        action="append",
        default=[],
        help="Literal Python source string (repeatable).",
    )
    parser.add_argument(
        "--result-json",
        action="append",
        default=[],
        help="Result JSON file or directory containing result.json files (repeatable).",
    )
    parser.add_argument("--timeout-sec", type=float, default=DEFAULT_TIMEOUT_SEC)
    parser.add_argument(
        "--endpoint",
        choices=FIXTURE_VARIANTS,
        default=DEFAULT_ENDPOINT,
        help="Run exactly one endpoint; confirmation must be requested explicitly.",
    )
    parser.add_argument(
        "--legacy-interface",
        action="store_true",
        help=(
            "Audit historical module-level trade_function sources without requiring "
            "the canonical V1 Strategy binding."
        ),
    )
    parser.add_argument("--json-out", default="", help="Optional path for the complete JSON report.")
    return parser


def main(argv: list[str] | None = None) -> int:
    effective_argv = list(sys.argv[1:] if argv is None else argv)
    if effective_argv == ["--_worker"]:
        return _worker_main()

    args = build_arg_parser().parse_args(effective_argv)
    source_paths = _expand_input_paths(args.source, result_json=False)
    result_paths = _expand_input_paths(args.result_json, result_json=True)
    require_canonical_v1 = not bool(args.legacy_interface)
    endpoint = str(args.endpoint)
    if not source_paths and not result_paths and not args.source_code:
        raise SystemExit("at least one --source, --source-code, or --result-json input is required")

    reports: list[dict[str, Any]] = []
    for path in source_paths:
        try:
            source = path.read_text(encoding="utf-8")
        except OSError as exc:
            reports.append(
                _input_failure(
                    str(path),
                    exc,
                    endpoint=endpoint,
                    require_canonical_v1=require_canonical_v1,
                )
            )
            continue
        report = evaluate_source(
            source,
            source_id=str(path),
            timeout_sec=args.timeout_sec,
            require_canonical_v1=require_canonical_v1,
            endpoint=endpoint,
        )
        report["input_kind"] = "source_file"
        reports.append(report)
    for index, source in enumerate(args.source_code, start=1):
        report = evaluate_source(
            source,
            source_id=f"<source_code:{index}>",
            timeout_sec=args.timeout_sec,
            require_canonical_v1=require_canonical_v1,
            endpoint=endpoint,
        )
        report["input_kind"] = "source_code"
        reports.append(report)
    for path in result_paths:
        reports.append(
            evaluate_result_json(
                path,
                timeout_sec=args.timeout_sec,
                require_canonical_v1=require_canonical_v1,
                endpoint=endpoint,
            )
        )

    reports.sort(key=lambda item: str(item.get("source_id") or "").casefold())
    summary = {
        "artifact_type": "paper_strategy_runtime_conformance_batch",
        "schema_version": SCHEMA_VERSION,
        "endpoint": endpoint,
        "interface_mode": "canonical_v1" if require_canonical_v1 else "legacy_module_function",
        "candidate_count": len(reports),
        "pass_count": sum(bool(item.get("passed")) for item in reports),
        "fail_count": sum(not bool(item.get("passed")) for item in reports),
        "results": reports,
    }
    rendered = json.dumps(summary, ensure_ascii=True, indent=2, sort_keys=True)
    if str(args.json_out or "").strip():
        output = Path(args.json_out)
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(rendered, encoding="utf-8")
    print(rendered)
    return 0 if all(bool(item.get("passed")) for item in reports) else 1


if __name__ == "__main__":
    raise SystemExit(main())
