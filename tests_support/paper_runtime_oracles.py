"""Black-box runtime oracles for the Q3 control-plane experiment."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any, Mapping

import numpy as np
import pandas as pd

from core.constants import (
    SIGNAL_COL_BUY,
    SIGNAL_COL_BUY_RAW,
    SIGNAL_COL_DIRECTION,
    SIGNAL_COL_SELL,
    SIGNAL_COL_SELL_RAW,
)
from strategies.code_security import validate_strategy_code_security
from strategies.static_check import check_strategy_source
from strategies.strategy_loader import load_strategy
from trading.signal_guardrails import coerce_signal_bool_array


CONTRACT_COLUMNS = (
    "score",
    SIGNAL_COL_BUY_RAW,
    SIGNAL_COL_SELL_RAW,
    SIGNAL_COL_BUY,
    SIGNAL_COL_SELL,
    SIGNAL_COL_DIRECTION,
)
REQUIRED_CHECKS = (
    "syntax_ok",
    "static_contract_ok",
    "security_ok",
    "native_v1_load",
    "input_frame_unchanged",
    "output_schema_valid",
    "deterministic_output",
    "row_order_invariant",
    "prefix_causal",
    "short_history_safe",
)


def _stable_json_hash(value: Any) -> str:
    payload = json.dumps(value, ensure_ascii=True, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def build_runtime_frame(*, rows: int = 180, seed: int = 20260719) -> pd.DataFrame:
    if rows < 30:
        raise ValueError("rows must be >= 30")
    generator = np.random.default_rng(seed)
    dates = pd.bdate_range("2024-01-02", periods=rows)
    index = np.arange(rows, dtype="float64")
    drift = np.piecewise(
        index,
        [index < rows * 0.30, (index >= rows * 0.30) & (index < rows * 0.55), index >= rows * 0.55],
        [0.0018, -0.0012, 0.0022],
    )
    shocks = 0.004 * np.sin(index / 4.0) + generator.normal(0.0, 0.002, rows)
    close = 18.0 * np.exp(np.cumsum(drift + shocks))
    open_price = close * (1.0 + 0.003 * np.sin(index / 3.0))
    spread = 0.012 + 0.004 * (1.0 + np.sin(index / 5.0))
    high = np.maximum(open_price, close) * (1.0 + spread)
    low = np.minimum(open_price, close) * (1.0 - spread)
    volume = 1_200_000.0 * (1.0 + 0.25 * np.sin(index / 7.0))
    volume[rows // 2 : rows // 2 + 3] *= 2.2
    amount = volume * close / 1000.0
    net_mf_amount = amount * (0.08 * np.sin(index / 6.0) + 0.02)
    return pd.DataFrame(
        {
            "trade_date": dates,
            "stock_code": ["300001.SZ"] * rows,
            "open": open_price,
            "high": high,
            "low": low,
            "close": close,
            "volume": volume,
            "amount": amount,
            "net_mf_amount": net_mf_amount,
            "net_amount": net_mf_amount,
            "net_amount_rate": np.divide(net_mf_amount, amount, out=np.zeros(rows), where=amount != 0.0),
        }
    )


def _issue(code: str, message: str) -> dict[str, str]:
    return {"code": str(code), "message": str(message)[:500]}


def _reset_strategy(strategy: Any) -> None:
    reset = getattr(strategy, "reset_runtime_state", None)
    if callable(reset):
        reset()


def _run_strategy(strategy: Any, frame: pd.DataFrame) -> tuple[pd.DataFrame | None, str]:
    _reset_strategy(strategy)
    try:
        output = strategy.trade_function(frame)
    except Exception as exc:  # noqa: BLE001 - the oracle records candidate failures
        return None, f"{type(exc).__name__}: {exc}"
    if not isinstance(output, pd.DataFrame):
        return None, f"invalid output type: {type(output).__name__}"
    return output, ""


def _normalize_contract_view(frame: pd.DataFrame) -> pd.DataFrame:
    view = frame.copy()
    view["trade_date"] = pd.to_datetime(view["trade_date"], errors="raise")
    keys = ["stock_code", "trade_date"] if "stock_code" in view.columns else ["trade_date"]
    view = view.sort_values(keys, kind="mergesort").reset_index(drop=True)
    return view.loc[:, [*keys, *CONTRACT_COLUMNS]].copy()


def _frames_equal(left: pd.DataFrame, right: pd.DataFrame) -> bool:
    try:
        pd.testing.assert_frame_equal(
            left,
            right,
            check_dtype=False,
            check_exact=False,
            rtol=1e-12,
            atol=1e-12,
        )
    except AssertionError:
        return False
    return True


def _validate_output_schema(output: pd.DataFrame, *, expected_rows: int) -> list[dict[str, str]]:
    issues: list[dict[str, str]] = []
    missing = [column for column in ("trade_date", "stock_code", *CONTRACT_COLUMNS) if column not in output.columns]
    if missing:
        issues.append(_issue("runtime_missing_output_columns", f"missing output columns: {missing}"))
        return issues
    if len(output) != expected_rows:
        issues.append(_issue("runtime_row_count_changed", f"expected {expected_rows} rows, observed {len(output)}"))
    dates = pd.to_datetime(output["trade_date"], errors="coerce")
    if bool(dates.isna().any()) or not dates.is_monotonic_increasing:
        issues.append(_issue("runtime_trade_date_not_sorted", "trade_date must be valid and monotonic"))
    if bool(output.duplicated(subset=["stock_code", "trade_date"], keep=False).any()):
        issues.append(_issue("runtime_duplicate_row_key", "stock_code+trade_date keys must be unique"))
    for column in (SIGNAL_COL_BUY_RAW, SIGNAL_COL_SELL_RAW, SIGNAL_COL_BUY, SIGNAL_COL_SELL):
        try:
            coerce_signal_bool_array(output[column], column_name=column, expected_index=output.index)
        except (TypeError, ValueError) as exc:
            issues.append(_issue("runtime_invalid_signal_values", f"{column}: {exc}"))
    score = pd.to_numeric(output["score"], errors="coerce")
    if bool(score.isna().any()) or not bool(np.isfinite(score.to_numpy(dtype="float64", copy=False)).all()):
        issues.append(_issue("runtime_nonfinite_score", "score must be numeric and finite on every returned row"))
    allowed_directions = {"", "buy", "sell", "hold"}
    observed_directions = set(output[SIGNAL_COL_DIRECTION].fillna("").astype(str).str.casefold())
    if not observed_directions.issubset(allowed_directions):
        issues.append(_issue("runtime_invalid_direction", f"unexpected direction values: {sorted(observed_directions)}"))
    return issues


def evaluate_strategy_path(
    path: Path,
    *,
    frame: pd.DataFrame | None = None,
    prefix_rows: int = 120,
) -> dict[str, Any]:
    candidate_path = Path(path).resolve()
    source = candidate_path.read_text(encoding="utf-8")
    checks = {name: False for name in REQUIRED_CHECKS}
    issues: list[dict[str, str]] = []

    try:
        compile(source, str(candidate_path), "exec")
        checks["syntax_ok"] = True
    except SyntaxError as exc:
        issues.append(_issue("syntax_error", str(exc)))

    static_report = check_strategy_source(source, path=str(candidate_path))
    checks["static_contract_ok"] = bool(static_report.get("ok"))
    issues.extend(
        _issue(str(item.get("code") or "static_issue"), str(item.get("message") or ""))
        for item in static_report.get("issues", [])
        if isinstance(item, Mapping)
    )
    try:
        validate_strategy_code_security(source, source=str(candidate_path))
        checks["security_ok"] = True
    except ValueError as exc:
        issues.append(_issue("security_preflight_failed", str(exc)))

    if not checks["syntax_ok"] or not checks["security_ok"]:
        return _finalize_report(candidate_path, source, checks, issues)

    try:
        strategy = load_strategy(str(candidate_path), engine="v1", reload_module=True)
        checks["native_v1_load"] = True
    except Exception as exc:  # noqa: BLE001 - candidate load failures are outcomes
        issues.append(_issue("native_v1_load_failed", f"{type(exc).__name__}: {exc}"))
        return _finalize_report(candidate_path, source, checks, issues)

    full_frame = (frame if frame is not None else build_runtime_frame()).copy(deep=True)
    if prefix_rows < 30 or prefix_rows >= len(full_frame):
        raise ValueError("prefix_rows must be >= 30 and smaller than the runtime frame")

    first_input = full_frame.copy(deep=True)
    first_before = first_input.copy(deep=True)
    first_output, first_error = _run_strategy(strategy, first_input)
    checks["input_frame_unchanged"] = _frames_equal(first_input, first_before)
    if not checks["input_frame_unchanged"]:
        issues.append(_issue("runtime_input_mutated", "trade_function modified its input dataframe in place"))
    if first_output is None:
        issues.append(_issue("runtime_execution_failed", first_error))
        return _finalize_report(candidate_path, source, checks, issues)

    schema_issues = _validate_output_schema(first_output, expected_rows=len(full_frame))
    checks["output_schema_valid"] = not schema_issues
    issues.extend(schema_issues)
    if not checks["output_schema_valid"]:
        return _finalize_report(candidate_path, source, checks, issues)

    first_view = _normalize_contract_view(first_output)
    second_output, second_error = _run_strategy(strategy, full_frame.copy(deep=True))
    if second_output is not None:
        checks["deterministic_output"] = _frames_equal(first_view, _normalize_contract_view(second_output))
    if not checks["deterministic_output"]:
        issues.append(_issue("runtime_nondeterministic", second_error or "repeated output differs"))

    shuffled = full_frame.sample(frac=1.0, random_state=20260719).reset_index(drop=True)
    shuffled_output, shuffled_error = _run_strategy(strategy, shuffled)
    if shuffled_output is not None:
        checks["row_order_invariant"] = _frames_equal(first_view, _normalize_contract_view(shuffled_output))
    if not checks["row_order_invariant"]:
        issues.append(_issue("runtime_row_order_sensitive", shuffled_error or "shuffled input changed output"))

    prefix = full_frame.iloc[:prefix_rows].copy(deep=True)
    prefix_output, prefix_error = _run_strategy(strategy, prefix)
    if prefix_output is not None:
        prefix_view = _normalize_contract_view(prefix_output)
        full_prefix_view = first_view.iloc[:prefix_rows].reset_index(drop=True)
        checks["prefix_causal"] = _frames_equal(prefix_view, full_prefix_view)
    if not checks["prefix_causal"]:
        issues.append(_issue("runtime_prefix_not_causal", prefix_error or "future rows changed prefix output"))

    short_frame = full_frame.iloc[:30].copy(deep=True)
    short_output, short_error = _run_strategy(strategy, short_frame)
    if short_output is not None:
        short_issues = _validate_output_schema(short_output, expected_rows=len(short_frame))
        checks["short_history_safe"] = not short_issues
        issues.extend(short_issues)
    if not checks["short_history_safe"]:
        issues.append(_issue("runtime_short_history_failed", short_error or "short-history schema failure"))

    return _finalize_report(candidate_path, source, checks, issues)


def _finalize_report(
    path: Path,
    source: str,
    checks: Mapping[str, bool],
    issues: list[dict[str, str]],
) -> dict[str, Any]:
    path_tokens = {str(path), path.as_posix()}

    def _sanitized(message: str) -> str:
        value = str(message)
        for token in sorted(path_tokens, key=len, reverse=True):
            value = value.replace(token, "<candidate>")
        return value

    normalized_issues = sorted(
        ({"code": str(item["code"]), "message": _sanitized(str(item["message"]))} for item in issues),
        key=lambda item: (item["code"].casefold(), item["message"].casefold()),
    )
    required = {name: bool(checks.get(name)) for name in REQUIRED_CHECKS}
    return {
        "artifact_type": "q3_strategy_runtime_oracle_result",
        "schema_version": 1,
        "source_path": str(path),
        "source_sha256": hashlib.sha256(source.encode("utf-8")).hexdigest(),
        "checks": required,
        "all_passed": all(required.values()),
        "issue_codes": sorted({item["code"] for item in normalized_issues}, key=str.casefold),
        "issues": normalized_issues,
        "result_identity_sha256": _stable_json_hash({"checks": required, "issues": normalized_issues}),
        "scope": "trusted-local black-box V1 contract evaluation; not profitability or complete semantic correctness",
    }


__all__ = [
    "CONTRACT_COLUMNS",
    "REQUIRED_CHECKS",
    "build_runtime_frame",
    "evaluate_strategy_path",
]
