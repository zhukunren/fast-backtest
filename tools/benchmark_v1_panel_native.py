"""Reproducible candidate and paired A/B benchmark for the V1 panel-native runtime."""
from __future__ import annotations

import argparse
import dataclasses
import hashlib
import json
import math
import os
import platform
import struct
import subprocess
import sys
import time
from collections.abc import Iterable, Mapping, Sequence
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import psutil


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_SPEC = ROOT / "tools" / "benchmarks" / "v1_panel_native" / "spec.json"
DIGEST_SCHEMA_VERSION = 1
BENCHMARK_SCHEMA_VERSION = 1
BOOTSTRAP_SEED = 20260805
RSS_POLL_INTERVAL_SEC = 0.01
FIXED_ENV_KEYS = (
    "PYTHONHASHSEED",
    "OMP_NUM_THREADS",
    "OPENBLAS_NUM_THREADS",
    "MKL_NUM_THREADS",
    "NUMEXPR_NUM_THREADS",
    "NUMBA_NUM_THREADS",
    "PLOTLY_RENDERER",
    "PLOTLY_SHOW",
)


class BenchmarkError(RuntimeError):
    pass


def _sha256_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _ordered_mapping(value: Mapping[object, object]) -> dict[str, object]:
    return {
        str(key): _json_safe(item)
        for key, item in sorted(value.items(), key=lambda pair: str(pair[0]).casefold())
    }


def _json_safe(value: object) -> object:
    if dataclasses.is_dataclass(value) and not isinstance(value, type):
        return {
            field.name: _json_safe(getattr(value, field.name))
            for field in dataclasses.fields(value)
        }
    if isinstance(value, Mapping):
        return _ordered_mapping(value)
    if isinstance(value, (list, tuple)):
        return [_json_safe(item) for item in value]
    if isinstance(value, Path):
        return str(value)
    if isinstance(value, (pd.Timestamp, np.datetime64)):
        return pd.Timestamp(value).isoformat()
    if isinstance(value, np.generic):
        return value.item()
    if isinstance(value, float) and not math.isfinite(value):
        if math.isnan(value):
            return "NaN"
        return "Infinity" if value > 0 else "-Infinity"
    return value


def _canonical_json_bytes(value: object) -> bytes:
    return json.dumps(
        _json_safe(value),
        ensure_ascii=True,
        separators=(",", ":"),
        sort_keys=False,
    ).encode("utf-8")


def _write_json(path: Path, value: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(_json_safe(value), ensure_ascii=True, indent=2, sort_keys=False) + "\n",
        encoding="utf-8",
    )


def _read_json(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise BenchmarkError(f"cannot read JSON {path}: {exc}") from exc
    if not isinstance(value, dict):
        raise BenchmarkError(f"JSON root must be an object: {path}")
    return value


def _is_missing(value: object) -> bool:
    if value is None or value is pd.NA or value is pd.NaT:
        return True
    try:
        result = pd.isna(value)
    except (TypeError, ValueError):
        return False
    return bool(result) if isinstance(result, (bool, np.bool_)) else False


def _string_bytes(value: object) -> bytes:
    if isinstance(value, (Mapping, list, tuple)) or dataclasses.is_dataclass(value):
        return _canonical_json_bytes(value)
    if isinstance(value, bytes):
        return value
    if isinstance(value, (pd.Timestamp, np.datetime64)):
        return pd.Timestamp(value).isoformat().encode("utf-8")
    return str(value).encode("utf-8")


def _pack_string_values(values: Sequence[object], missing: np.ndarray) -> bytes:
    chunks: list[bytes] = []
    for index, value in enumerate(values):
        encoded = b"" if bool(missing[index]) else _string_bytes(value)
        chunks.append(struct.pack("<Q", len(encoded)))
        chunks.append(encoded)
    return b"".join(chunks)


def _column_payload(series: pd.Series) -> tuple[dict[str, object], bytes, bytes]:
    row_count = len(series)
    missing = series.isna().to_numpy(dtype=bool, copy=False)
    bitmap = np.packbits(missing.astype(np.uint8), bitorder="little").tobytes()
    dtype = series.dtype
    meta: dict[str, object] = {
        "logical_dtype": str(dtype),
        "shape": [row_count],
    }

    if pd.api.types.is_datetime64_any_dtype(dtype):
        values = series.to_numpy(dtype="datetime64[ns]", copy=True).view("int64")
        values[missing] = 0
        value_dtype = np.dtype("<i8")
        raw = np.ascontiguousarray(values.astype(value_dtype, copy=False)).tobytes()
        meta.update({"encoding": "fixed", "value_dtype": value_dtype.str, "itemsize": 8})
        return meta, bitmap, raw

    if pd.api.types.is_bool_dtype(dtype) and not pd.api.types.is_object_dtype(dtype):
        values = series.to_numpy(dtype=bool, na_value=False, copy=True).astype(np.uint8)
        raw = np.ascontiguousarray(values).tobytes()
        meta.update({"encoding": "fixed", "value_dtype": "|u1", "itemsize": 1})
        return meta, bitmap, raw

    if pd.api.types.is_integer_dtype(dtype):
        numpy_dtype = getattr(dtype, "numpy_dtype", None)
        if numpy_dtype is None:
            numpy_dtype = np.dtype(dtype)
        numpy_dtype = np.dtype(numpy_dtype).newbyteorder("<")
        values = series.to_numpy(dtype=numpy_dtype, na_value=0, copy=True)
        raw = np.ascontiguousarray(values.astype(numpy_dtype, copy=False)).tobytes()
        meta.update(
            {
                "encoding": "fixed",
                "value_dtype": numpy_dtype.str,
                "itemsize": int(numpy_dtype.itemsize),
            }
        )
        return meta, bitmap, raw

    if pd.api.types.is_float_dtype(dtype):
        numpy_dtype = getattr(dtype, "numpy_dtype", None)
        if numpy_dtype is None:
            numpy_dtype = np.dtype(dtype)
        numpy_dtype = np.dtype(numpy_dtype).newbyteorder("<")
        values = series.to_numpy(dtype=numpy_dtype, na_value=np.nan, copy=True)
        if bool(missing.any()):
            values[missing] = np.asarray(np.nan, dtype=numpy_dtype)
        raw = np.ascontiguousarray(values.astype(numpy_dtype, copy=False)).tobytes()
        meta.update(
            {
                "encoding": "fixed",
                "value_dtype": numpy_dtype.str,
                "itemsize": int(numpy_dtype.itemsize),
            }
        )
        return meta, bitmap, raw

    raw = _pack_string_values(series.tolist(), missing)
    meta.update({"encoding": "utf8_length_prefixed", "value_dtype": "utf8", "itemsize": None})
    return meta, bitmap, raw


def _normalized_rows(value: Sequence[object]) -> list[object]:
    return [
        _ordered_mapping(item) if isinstance(item, Mapping) else {"value": _json_safe(item)}
        for item in value
    ]


def _flatten_stage(prefix: str, value: object) -> list[tuple[str, pd.DataFrame]]:
    if isinstance(value, pd.DataFrame):
        return [(prefix, value.reset_index(drop=True))]
    if isinstance(value, pd.Series):
        return [(prefix, value.reset_index(drop=True).to_frame())]
    if value is None:
        return [(prefix, pd.DataFrame())]
    if dataclasses.is_dataclass(value) and not isinstance(value, type):
        output: list[tuple[str, pd.DataFrame]] = []
        for field in dataclasses.fields(value):
            output.extend(_flatten_stage(f"{prefix}.{field.name}", getattr(value, field.name)))
        return output
    if isinstance(value, Mapping):
        if any(
            isinstance(item, (pd.DataFrame, pd.Series))
            or (dataclasses.is_dataclass(item) and not isinstance(item, type))
            for item in value.values()
        ):
            output = []
            for key, item in sorted(value.items(), key=lambda pair: str(pair[0]).casefold()):
                output.extend(_flatten_stage(f"{prefix}.{key}", item))
            return output
        row = _ordered_mapping(value)
        return [(prefix, pd.DataFrame([row]))]
    if isinstance(value, (list, tuple)):
        if not value:
            return [(prefix, pd.DataFrame())]
        return [(prefix, pd.DataFrame(_normalized_rows(value)))]
    return [(prefix, pd.DataFrame({"value": [_json_safe(value)]}))]


def write_financial_snapshot(
    stages: Mapping[str, object],
    output_dir: Path,
) -> dict[str, object]:
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    flattened: list[tuple[str, pd.DataFrame]] = []
    for name, value in sorted(stages.items(), key=lambda pair: str(pair[0]).casefold()):
        flattened.extend(_flatten_stage(str(name), value))
    flattened.sort(key=lambda item: item[0].casefold())

    stage_records: list[dict[str, object]] = []
    overall = hashlib.sha256()
    for stage_index, (stage_name, frame) in enumerate(flattened):
        columns: list[dict[str, object]] = []
        payloads: list[tuple[bytes, bytes]] = []
        for column_index, raw_name in enumerate(frame.columns):
            name = str(raw_name)
            meta, bitmap, values = _column_payload(frame.iloc[:, column_index])
            mask_file = f"stage_{stage_index:04d}_column_{column_index:04d}.mask.bin"
            values_file = f"stage_{stage_index:04d}_column_{column_index:04d}.values.bin"
            (output_dir / mask_file).write_bytes(bitmap)
            (output_dir / values_file).write_bytes(values)
            column_hash = hashlib.sha256()
            column_hash.update(bitmap)
            column_hash.update(values)
            columns.append(
                {
                    "name": name,
                    **meta,
                    "missing_file": mask_file,
                    "values_file": values_file,
                    "missing_sha256": _sha256_bytes(bitmap),
                    "values_sha256": _sha256_bytes(values),
                    "digest": column_hash.hexdigest(),
                }
            )
            payloads.append((bitmap, values))
        header = {
            "stage": stage_name,
            "column_order": [str(name) for name in frame.columns],
            "columns": [
                {
                    "name": item["name"],
                    "logical_dtype": item["logical_dtype"],
                    "shape": item["shape"],
                    "encoding": item["encoding"],
                    "value_dtype": item["value_dtype"],
                }
                for item in columns
            ],
            "shape": [int(frame.shape[0]), int(frame.shape[1])],
            "row_count": int(len(frame)),
        }
        header_bytes = _canonical_json_bytes(header)
        stage_hash = hashlib.sha256()
        stage_hash.update(header_bytes)
        for bitmap, values in payloads:
            stage_hash.update(bitmap)
            stage_hash.update(values)
        digest = stage_hash.hexdigest()
        overall.update(stage_name.encode("utf-8"))
        overall.update(bytes.fromhex(digest))
        stage_records.append(
            {
                **header,
                "header_sha256": _sha256_bytes(header_bytes),
                "digest": digest,
                "columns": columns,
            }
        )
    manifest: dict[str, object] = {
        "schema": "canonical_financial_digest",
        "schema_version": DIGEST_SCHEMA_VERSION,
        "digest": overall.hexdigest(),
        "stage_count": len(stage_records),
        "stages": stage_records,
    }
    _write_json(output_dir / "manifest.json", manifest)
    return manifest


def _unpack_missing(record: Mapping[str, object], root: Path) -> np.ndarray:
    row_count = int(record["shape"][0])  # type: ignore[index]
    raw = (root / str(record["missing_file"])).read_bytes()
    return np.unpackbits(np.frombuffer(raw, dtype=np.uint8), bitorder="little")[:row_count].astype(bool)


def _decode_fixed(record: Mapping[str, object], raw: bytes, row: int) -> object:
    dtype = np.dtype(str(record["value_dtype"]))
    itemsize = int(record["itemsize"])
    value = np.frombuffer(raw[row * itemsize : (row + 1) * itemsize], dtype=dtype, count=1)[0]
    if str(record["logical_dtype"]).startswith("datetime64"):
        return pd.Timestamp(int(value), unit="ns").isoformat()
    if dtype.kind == "b" or dtype.str == "|u1" and str(record["logical_dtype"]).casefold() in {"bool", "boolean"}:
        return bool(value)
    return _json_safe(value)


def _decode_strings(raw: bytes, row_count: int) -> list[bytes]:
    values: list[bytes] = []
    offset = 0
    for _ in range(row_count):
        if offset + 8 > len(raw):
            raise BenchmarkError("invalid length-prefixed digest payload")
        length = struct.unpack_from("<Q", raw, offset)[0]
        offset += 8
        stop = offset + int(length)
        if stop > len(raw):
            raise BenchmarkError("invalid length-prefixed digest payload")
        values.append(raw[offset:stop])
        offset = stop
    if offset != len(raw):
        raise BenchmarkError("trailing bytes in length-prefixed digest payload")
    return values


def _first_column_difference(
    baseline: Mapping[str, object],
    candidate: Mapping[str, object],
    *,
    baseline_root: Path,
    candidate_root: Path,
) -> dict[str, object] | None:
    baseline_missing = _unpack_missing(baseline, baseline_root)
    candidate_missing = _unpack_missing(candidate, candidate_root)
    if not np.array_equal(baseline_missing, candidate_missing):
        row = int(np.flatnonzero(baseline_missing != candidate_missing)[0])
        return {
            "row": row,
            "kind": "missing_bitmap",
            "baseline": bool(baseline_missing[row]),
            "candidate": bool(candidate_missing[row]),
        }
    baseline_raw = (baseline_root / str(baseline["values_file"])).read_bytes()
    candidate_raw = (candidate_root / str(candidate["values_file"])).read_bytes()
    row_count = int(baseline["shape"][0])  # type: ignore[index]
    if str(baseline["encoding"]) == "fixed":
        itemsize = int(baseline["itemsize"])
        for row in range(row_count):
            start = row * itemsize
            stop = start + itemsize
            if baseline_raw[start:stop] != candidate_raw[start:stop]:
                return {
                    "row": row,
                    "kind": "value",
                    "baseline": _decode_fixed(baseline, baseline_raw, row),
                    "candidate": _decode_fixed(candidate, candidate_raw, row),
                }
        if len(baseline_raw) != len(candidate_raw):
            return {"row": row_count, "kind": "payload_length"}
        return None
    baseline_values = _decode_strings(baseline_raw, row_count)
    candidate_values = _decode_strings(candidate_raw, row_count)
    for row, (left, right) in enumerate(zip(baseline_values, candidate_values)):
        if left != right:
            return {
                "row": row,
                "kind": "value",
                "baseline": left.decode("utf-8", errors="replace"),
                "candidate": right.decode("utf-8", errors="replace"),
            }
    return None


def compare_financial_snapshots(
    baseline_manifest_path: Path,
    candidate_manifest_path: Path,
) -> dict[str, object]:
    baseline_manifest_path = Path(baseline_manifest_path)
    candidate_manifest_path = Path(candidate_manifest_path)
    baseline = _read_json(baseline_manifest_path)
    candidate = _read_json(candidate_manifest_path)
    result: dict[str, object] = {
        "equal": baseline.get("digest") == candidate.get("digest"),
        "baseline_digest": baseline.get("digest"),
        "candidate_digest": candidate.get("digest"),
        "first_difference": None,
    }
    if result["equal"]:
        return result
    baseline_stages = baseline.get("stages")
    candidate_stages = candidate.get("stages")
    if not isinstance(baseline_stages, list) or not isinstance(candidate_stages, list):
        raise BenchmarkError("digest manifest stages must be lists")
    for stage_index in range(max(len(baseline_stages), len(candidate_stages))):
        if stage_index >= len(baseline_stages) or stage_index >= len(candidate_stages):
            result["first_difference"] = {
                "stage_index": stage_index,
                "kind": "stage_count",
            }
            return result
        left = baseline_stages[stage_index]
        right = candidate_stages[stage_index]
        if not isinstance(left, dict) or not isinstance(right, dict):
            raise BenchmarkError("digest stage record must be an object")
        if left.get("stage") != right.get("stage"):
            result["first_difference"] = {
                "stage_index": stage_index,
                "kind": "stage_name",
                "baseline": left.get("stage"),
                "candidate": right.get("stage"),
            }
            return result
        stage_name = str(left.get("stage"))
        left_columns = left.get("columns")
        right_columns = right.get("columns")
        structural_keys = ("column_order", "shape", "row_count", "header_sha256")
        if any(left.get(key) != right.get(key) for key in structural_keys):
            result["first_difference"] = {
                "stage": stage_name,
                "kind": "stage_header",
                "baseline": {key: left.get(key) for key in structural_keys},
                "candidate": {key: right.get(key) for key in structural_keys},
            }
            return result
        if not isinstance(left_columns, list) or not isinstance(right_columns, list):
            raise BenchmarkError("digest stage columns must be lists")
        for column_index, (left_column, right_column) in enumerate(zip(left_columns, right_columns)):
            if not isinstance(left_column, dict) or not isinstance(right_column, dict):
                raise BenchmarkError("digest column record must be an object")
            column_keys = ("name", "logical_dtype", "shape", "encoding", "value_dtype", "itemsize")
            if any(left_column.get(key) != right_column.get(key) for key in column_keys):
                result["first_difference"] = {
                    "stage": stage_name,
                    "column_index": column_index,
                    "kind": "column_header",
                    "baseline": {key: left_column.get(key) for key in column_keys},
                    "candidate": {key: right_column.get(key) for key in column_keys},
                }
                return result
            if left_column.get("digest") == right_column.get("digest"):
                continue
            detail = _first_column_difference(
                left_column,
                right_column,
                baseline_root=baseline_manifest_path.parent,
                candidate_root=candidate_manifest_path.parent,
            ) or {"kind": "column_digest"}
            result["first_difference"] = {
                "stage": stage_name,
                "column": left_column.get("name"),
                "column_index": column_index,
                **detail,
            }
            return result
    result["first_difference"] = {"kind": "overall_digest"}
    return result


def financial_stages_from_result(
    result: object,
    *,
    include_decision_artifacts: bool = True,
) -> dict[str, object]:
    from backtest.result import CurvePayload

    stages: dict[str, object] = {}
    request = getattr(result, "request", None)
    if request is not None:
        stages["request"] = request
    payload = getattr(result, "payload", None)
    if isinstance(payload, CurvePayload):
        stages["metrics"] = payload.metrics
        stages["equity_curve"] = payload.equity_curve
        if include_decision_artifacts:
            stages["decision"] = payload.decision_artifacts
        stages["execution"] = payload.execution
    else:
        stages["payload"] = payload
    return stages


def _spec_path(raw: object) -> Path:
    path = Path(str(raw or DEFAULT_SPEC))
    return path if path.is_absolute() else ROOT / path


def _resolve_input_path(spec_path: Path, raw: object) -> Path:
    path = Path(str(raw))
    return path if path.is_absolute() else spec_path.parent / path


def _case_config_hash(case: Mapping[str, object]) -> str:
    return _sha256_bytes(_canonical_json_bytes(case.get("config", {})))


def verify_inputs(spec_path: Path, *, panel_path_override: Path | None = None) -> dict[str, object]:
    spec_path = Path(spec_path).resolve()
    spec = _read_json(spec_path)
    errors: list[str] = []
    if int(spec.get("schema_version", 0)) != BENCHMARK_SCHEMA_VERSION:
        errors.append(f"unsupported spec schema_version={spec.get('schema_version')!r}")
    inputs = spec.get("inputs")
    if not isinstance(inputs, dict):
        raise BenchmarkError("spec.inputs must be an object")
    checked: dict[str, object] = {}
    for name in sorted(inputs, key=str.casefold):
        record = inputs[name]
        if not isinstance(record, dict) or "path" not in record or "sha256" not in record:
            errors.append(f"input {name!r} must declare path and sha256")
            continue
        path = _resolve_input_path(spec_path, record["path"])
        if name == "panel" and panel_path_override is not None:
            path = Path(panel_path_override).resolve()
        if not path.is_file():
            errors.append(f"input {name!r} is missing: {path}")
            continue
        actual = sha256_file(path)
        expected = str(record.get("sha256") or "").casefold()
        if actual != expected:
            errors.append(f"input {name!r} hash mismatch: expected={expected} actual={actual}")
        checked[name] = {"path": str(path), "sha256": actual, "size_bytes": path.stat().st_size}

    universe_record = inputs.get("universe")
    if isinstance(universe_record, dict) and "path" in universe_record:
        universe_path = _resolve_input_path(spec_path, universe_record["path"])
        if universe_path.is_file():
            codes = [line.strip() for line in universe_path.read_text(encoding="utf-8").splitlines() if line.strip()]
            if codes != sorted(codes, key=str.casefold):
                errors.append("universe manifest is not sorted by str.casefold")
            if len(codes) != len(set(codes)):
                errors.append("universe manifest contains duplicates")
            expected_count = int(universe_record.get("row_count", 0))
            if len(codes) != expected_count:
                errors.append(f"universe row_count mismatch: expected={expected_count} actual={len(codes)}")

    cases = spec.get("cases")
    if not isinstance(cases, list) or not cases:
        errors.append("spec.cases must be a non-empty list")
    else:
        case_ids: list[str] = []
        for case in cases:
            if not isinstance(case, dict):
                errors.append("case record must be an object")
                continue
            case_id = str(case.get("id") or "")
            case_ids.append(case_id)
            expected_config_hash = str(case.get("config_sha256") or "")
            actual_config_hash = _case_config_hash(case)
            if expected_config_hash != actual_config_hash:
                errors.append(
                    f"case {case_id} config hash mismatch: expected={expected_config_hash} actual={actual_config_hash}"
                )
            strategy_path_raw = case.get("strategy_path")
            if strategy_path_raw:
                strategy_path = (ROOT / str(strategy_path_raw)).resolve()
                if not strategy_path.is_file():
                    errors.append(f"case {case_id} strategy source is missing: {strategy_path}")
                else:
                    actual_strategy_hash = sha256_file(strategy_path)
                    expected_strategy_hash = str(case.get("strategy_sha256") or "")
                    if actual_strategy_hash != expected_strategy_hash:
                        errors.append(
                            f"case {case_id} strategy hash mismatch: expected={expected_strategy_hash} "
                            f"actual={actual_strategy_hash}"
                        )
        if case_ids != sorted(case_ids, key=str.casefold) or len(case_ids) != len(set(case_ids)):
            errors.append("case ids must be unique and sorted")

    expected_dependencies = spec.get("dependencies")
    actual_dependencies = _dependency_versions()
    if not isinstance(expected_dependencies, dict):
        errors.append("spec.dependencies must be an object")
    else:
        for name in sorted(expected_dependencies, key=str.casefold):
            expected = str(expected_dependencies[name])
            actual = str(actual_dependencies.get(name, "unavailable"))
            if expected != actual:
                errors.append(
                    f"dependency version mismatch for {name}: expected={expected} actual={actual}"
                )

    return {
        "ok": not errors,
        "spec": str(spec_path),
        "spec_sha256": sha256_file(spec_path),
        "checked_inputs": checked,
        "errors": errors,
    }


def _dependency_versions() -> dict[str, str]:
    versions = {
        "python": platform.python_version(),
        "numpy": np.__version__,
        "pandas": pd.__version__,
        "psutil": psutil.__version__,
    }
    try:
        import pyarrow

        versions["pyarrow"] = pyarrow.__version__
    except ImportError:
        versions["pyarrow"] = "unavailable"
    try:
        import numba

        versions["numba"] = numba.__version__
    except ImportError:
        versions["numba"] = "unavailable"
    return versions


def materialize_inputs(
    spec_path: Path,
    *,
    source_compiled_plan: Path,
    panel_path: Path,
) -> dict[str, object]:
    spec_path = Path(spec_path).resolve()
    spec = _read_json(spec_path)
    source = _read_json(Path(source_compiled_plan))
    universe = source.get("universe")
    if not isinstance(universe, dict) or not isinstance(universe.get("stock_code_list"), list):
        raise BenchmarkError("compiled plan does not contain universe.stock_code_list")
    codes = sorted({str(code).strip().upper() for code in universe["stock_code_list"] if str(code).strip()}, key=str.casefold)
    expected_count = int(spec.get("universe_count", 1952))
    if len(codes) != expected_count:
        raise BenchmarkError(f"compiled plan universe count mismatch: expected={expected_count} actual={len(codes)}")

    inputs = spec.get("inputs")
    if not isinstance(inputs, dict):
        raise BenchmarkError("spec.inputs must be an object")
    universe_path = _resolve_input_path(spec_path, inputs["universe"]["path"])
    calendar_path = _resolve_input_path(spec_path, inputs["trade_calendar"]["path"])
    board_path = _resolve_input_path(spec_path, inputs["industry_board"]["path"])
    universe_path.parent.mkdir(parents=True, exist_ok=True)
    universe_path.write_text("\n".join(codes) + "\n", encoding="utf-8", newline="\n")

    panel_path = Path(panel_path).resolve()
    dates = pd.read_parquet(panel_path, columns=["trade_date"])["trade_date"]
    dates = pd.to_datetime(dates, errors="raise").dt.normalize()
    start = pd.Timestamp("2021-01-04")
    end = pd.Timestamp("2026-06-23")
    calendar = pd.DataFrame(
        {"trade_date": sorted(dates.loc[dates.between(start, end)].drop_duplicates().tolist())}
    )
    calendar.to_parquet(calendar_path, index=False, engine="pyarrow")
    industry_board = pd.DataFrame(
        {
            "stock_code": pd.Series([], dtype="string"),
            "board_code": pd.Series([], dtype="string"),
            "effective_from": pd.Series([], dtype="datetime64[ns]"),
            "effective_to": pd.Series([], dtype="datetime64[ns]"),
        }
    )
    industry_board.to_parquet(board_path, index=False, engine="pyarrow")

    panel_record = inputs.get("panel")
    if not isinstance(panel_record, dict):
        raise BenchmarkError("spec.inputs.panel must be an object")
    panel_record["path"] = os.path.relpath(panel_path, spec_path.parent).replace("\\", "/")
    panel_record["sha256"] = sha256_file(panel_path)
    manifest_path = panel_path.with_suffix(".manifest.json")
    manifest_record = inputs.get("panel_manifest")
    if not isinstance(manifest_record, dict):
        raise BenchmarkError("spec.inputs.panel_manifest must be an object")
    manifest_record["path"] = os.path.relpath(manifest_path, spec_path.parent).replace("\\", "/")
    manifest_record["sha256"] = sha256_file(manifest_path)
    for name, path, row_count in (
        ("universe", universe_path, len(codes)),
        ("trade_calendar", calendar_path, len(calendar)),
        ("industry_board", board_path, len(industry_board)),
    ):
        record = inputs[name]
        record["sha256"] = sha256_file(path)
        record["row_count"] = row_count
    spec["dependencies"] = _dependency_versions()
    spec["source_provenance"] = {
        "compiled_plan": os.path.relpath(Path(source_compiled_plan).resolve(), ROOT).replace("\\", "/"),
        "compiled_plan_sha256": sha256_file(Path(source_compiled_plan)),
        "run_id": source.get("run_id"),
    }
    cases = spec.get("cases")
    if not isinstance(cases, list):
        raise BenchmarkError("spec.cases must be a list")
    for case in cases:
        if not isinstance(case, dict):
            continue
        strategy_path = ROOT / str(case["strategy_path"])
        case["strategy_sha256"] = sha256_file(strategy_path)
        case["config_sha256"] = _case_config_hash(case)
    _write_json(spec_path, spec)
    report = verify_inputs(spec_path, panel_path_override=panel_path)
    report["materialized"] = {
        "universe_count": len(codes),
        "calendar_rows": len(calendar),
        "industry_board_rows": len(industry_board),
    }
    return report


def _git(args: Sequence[str], *, repo_root: Path, check: bool = True) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", "-C", str(repo_root), *args],
        check=check,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )


def code_identity(repo_root: Path) -> dict[str, object]:
    repo_root = Path(repo_root).resolve()
    status = _git(["status", "--porcelain=v1", "--untracked-files=all"], repo_root=repo_root).stdout
    commit = _git(["rev-parse", "HEAD"], repo_root=repo_root).stdout.strip()
    tree = _git(["rev-parse", "HEAD^{tree}"], repo_root=repo_root).stdout.strip()
    diff = subprocess.run(
        ["git", "-C", str(repo_root), "diff", "--binary", "HEAD"],
        check=True,
        capture_output=True,
    ).stdout
    identity_hash = hashlib.sha256(diff)
    untracked = [
        line[3:]
        for line in status.splitlines()
        if line.startswith("?? ")
    ]
    for relative in sorted(untracked, key=str.casefold):
        path = repo_root / relative
        identity_hash.update(relative.encode("utf-8"))
        if path.is_file():
            identity_hash.update(bytes.fromhex(sha256_file(path)))
    return {
        "repo_root": str(repo_root),
        "commit": commit,
        "tree": tree,
        "dirty": bool(status.strip()),
        "status_porcelain": status.splitlines(),
        "workspace_identity_sha256": identity_hash.hexdigest(),
    }


def environment_identity() -> dict[str, object]:
    return {
        "executable": sys.executable,
        "python": platform.python_version(),
        "platform": platform.platform(),
        "machine": platform.machine(),
        "processor": platform.processor(),
        "cpu_physical": psutil.cpu_count(logical=False),
        "cpu_logical": psutil.cpu_count(logical=True),
        "memory_bytes": int(psutil.virtual_memory().total),
        "dependencies": _dependency_versions(),
        "environment": {key: os.environ.get(key) for key in FIXED_ENV_KEYS},
    }


def _case_map(spec: Mapping[str, object]) -> dict[str, dict[str, object]]:
    cases = spec.get("cases")
    if not isinstance(cases, list):
        raise BenchmarkError("spec.cases must be a list")
    return {
        str(case["id"]): case
        for case in cases
        if isinstance(case, dict) and case.get("id")
    }


def _selected_cases(spec: Mapping[str, object], raw: str) -> list[dict[str, object]]:
    cases = _case_map(spec)
    requested = [token.strip().upper() for token in str(raw or "").split(",") if token.strip()]
    if not requested:
        requested = list(cases)
    unknown = sorted(set(requested) - set(cases), key=str.casefold)
    if unknown:
        raise BenchmarkError(f"unknown benchmark cases: {unknown}")
    return [cases[case_id] for case_id in requested]


def _fixed_worker_env() -> dict[str, str]:
    env = os.environ.copy()
    env.update(
        {
            "PYTHONHASHSEED": str(BOOTSTRAP_SEED),
            "OMP_NUM_THREADS": "1",
            "OPENBLAS_NUM_THREADS": "1",
            "MKL_NUM_THREADS": "1",
            "NUMEXPR_NUM_THREADS": "1",
            "NUMBA_NUM_THREADS": "1",
            # P5 must construct the full figure without launching a browser;
            # keep renderer/show settings deterministic for every worker.
            "PLOTLY_RENDERER": "json",
            "PLOTLY_SHOW": "0",
        }
    )
    return env


def _process_tree_rss(root: psutil.Process) -> int:
    processes = [root]
    try:
        processes.extend(root.children(recursive=True))
    except (psutil.AccessDenied, psutil.NoSuchProcess, psutil.ZombieProcess):
        pass
    total = 0
    for process in processes:
        try:
            total += int(process.memory_info().rss)
        except (psutil.AccessDenied, psutil.NoSuchProcess, psutil.ZombieProcess):
            continue
    return total


def _run_worker(
    *,
    repo_root: Path,
    spec_path: Path,
    case_id: str,
    output_dir: Path,
    panel_path: Path,
    baseline_legacy_contract: bool = False,
) -> dict[str, object]:
    output_dir.mkdir(parents=True, exist_ok=True)
    result_path = output_dir / "worker_result.json"
    marker_path = output_dir / "measurement_state.txt"
    command = [
        sys.executable,
        str(Path(__file__).resolve()),
        "worker",
        "--repo-root",
        str(Path(repo_root).resolve()),
        "--spec",
        str(Path(spec_path).resolve()),
        "--case",
        case_id,
        "--panel-path",
        str(Path(panel_path).resolve()),
        "--output-dir",
        str(output_dir.resolve()),
        "--result-json",
        str(result_path.resolve()),
        "--marker",
        str(marker_path.resolve()),
    ]
    if baseline_legacy_contract:
        command.append("--baseline-legacy-contract")
    process = subprocess.Popen(
        command,
        cwd=str(Path(repo_root).resolve()),
        env=_fixed_worker_env(),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    root_process = psutil.Process(process.pid)
    peak_rss = 0
    measurement_seen = False
    while process.poll() is None:
        state = marker_path.read_text(encoding="ascii").strip() if marker_path.is_file() else ""
        if state == "running":
            measurement_seen = True
            peak_rss = max(peak_rss, _process_tree_rss(root_process))
        time.sleep(RSS_POLL_INTERVAL_SEC)
    stdout, stderr = process.communicate()
    if process.returncode != 0:
        raise BenchmarkError(
            f"worker failed case={case_id} repo={repo_root} returncode={process.returncode}\n"
            f"STDOUT:\n{stdout}\nSTDERR:\n{stderr}"
        )
    if not measurement_seen:
        raise BenchmarkError(f"worker never entered measurement interval: case={case_id}")
    result = _read_json(result_path)
    result["peak_rss_bytes"] = peak_rss
    result["worker_stdout"] = stdout.splitlines()
    return result


def _build_case_overrides(case: Mapping[str, object], *, panel_path: Path, output_dir: Path) -> dict[str, object]:
    config = case.get("config")
    if not isinstance(config, dict):
        raise BenchmarkError(f"case {case.get('id')} config must be an object")
    paths = {
        "paths.data_root": str(output_dir),
        "paths.signal_data": str(output_dir / "signal_data"),
        "paths.stock_data": str(output_dir / "stock_data"),
        "paths.trade_data": str(output_dir / "trade_data"),
        "paths.return_date": str(output_dir / "return_date"),
        "paths.return_date_with_returns": str(output_dir / "return_date_with_returns"),
        "paths.net_value_unique_date": str(output_dir / "net_value_unique_date"),
    }
    overrides: dict[str, object] = {
        **paths,
        "strategy.module": case["strategy_module"],
        "backtest.start_time": config["start_time"],
        "backtest.end_time": config["end_time"],
        "backtest.offset_days": config["offset_days"],
        "panel.source": "parquet",
        "panel.path": str(panel_path),
        "portfolio.engine": config["engine"],
        "run.run_mode": "curve",
        "run.quiet": True,
        "run.profile_timing": True,
        "run.compute_metrics": True,
        "run.plot_net_value": bool(config["full_artifacts"]),
        "run.build_topn_trade_segments_report": bool(config["full_artifacts"]),
        "run.clear_outputs": False,
        "run.clear_all_tables": False,
        "diagnostics.enabled": False,
        "diagnostics.multi_start_enabled": False,
    }
    return overrides


def _worker_run(args: argparse.Namespace) -> dict[str, object]:
    repo_root = Path(args.repo_root).resolve()
    if str(repo_root) in sys.path:
        sys.path.remove(str(repo_root))
    sys.path.insert(0, str(repo_root))
    spec_path = Path(args.spec).resolve()
    spec = _read_json(spec_path)
    case = _case_map(spec).get(str(args.case).upper())
    if case is None:
        raise BenchmarkError(f"unknown worker case: {args.case}")
    output_dir = Path(args.output_dir).resolve()
    marker = Path(args.marker).resolve()
    panel_path = Path(args.panel_path).resolve()

    if str(case["id"]) == "P0":
        from tests_support.offline_smoke_support import run_offline_smoke_backtest

        marker.write_text("running", encoding="ascii")
        cpu_started = time.process_time()
        wall_started = time.perf_counter()
        offline = run_offline_smoke_backtest(profile_timing=True)
        result = offline.result
        end_to_end_sec = time.perf_counter() - wall_started
        process_cpu_sec = time.process_time() - cpu_started
        marker.write_text("done", encoding="ascii")
    else:
        from app.backtest_session_service import run_backtest_session
        from config import apply_config_overrides, get_config
        from strategies.api import load_strategy_descriptor

        cfg = apply_config_overrides(
            get_config(reload=True),
            _build_case_overrides(case, panel_path=panel_path, output_dir=output_dir / "artifacts"),
        )
        universe_record = spec["inputs"]["universe"]  # type: ignore[index]
        universe_path = _resolve_input_path(spec_path, universe_record["path"])
        stock_codes = tuple(
            line.strip()
            for line in universe_path.read_text(encoding="utf-8").splitlines()
            if line.strip()
        )
        descriptor = load_strategy_descriptor(str(case["strategy_module"]), reload_module=True)
        marker.write_text("running", encoding="ascii")
        cpu_started = time.process_time()
        wall_started = time.perf_counter()
        session_kwargs = {
            "raw_print": lambda *_args, **_kwargs: None,
            "print_summary": False,
            "stock_code_list": stock_codes,
            "prepared_strategy": descriptor.strategy,
            "prepared_strategy_descriptor": descriptor,
        }
        if not bool(getattr(args, "baseline_legacy_contract", False)):
            session_kwargs["artifact_policy"] = str(case["config"]["artifact_policy"])  # type: ignore[index]
        outcome = run_backtest_session(cfg, **session_kwargs)
        end_to_end_sec = time.perf_counter() - wall_started
        process_cpu_sec = time.process_time() - cpu_started
        marker.write_text("done", encoding="ascii")
        result = outcome.result
        if result is None:
            raise BenchmarkError(f"case {case['id']} completed without RunResult")

    case_config = case.get("config")
    include_decision_artifacts = bool(
        isinstance(case_config, dict) and case_config.get("full_artifacts", False)
    ) or str(case.get("id")) == "P0"
    stages = financial_stages_from_result(
        result,
        include_decision_artifacts=include_decision_artifacts,
    )
    digest = write_financial_snapshot(stages, output_dir / "financial_snapshot")
    timings = {
        str(name): float(value)
        for name, value in sorted(
            getattr(result, "timings_sec", {}).items(),
            key=lambda item: str(item[0]).casefold(),
        )
    }
    decision_build = float(timings.get("decision_build", 0.0))
    engine_run = float(timings.get("engine_run", 0.0))
    measurement = {
        "panel_load_sec": float(
            timings.get(
                "panel_load",
                timings.get("panel_read_price_panel", timings.get("batch_panel_preload_call", 0.0)),
            )
        ),
        "decision_build_sec": decision_build,
        "engine_run_sec": engine_run,
        "projection_sec": float(timings.get("result_projection", 0.0)),
        "artifact_write_sec": float(timings.get("artifact_write", 0.0)),
        "kernel_sec": decision_build + engine_run,
        "end_to_end_sec": float(end_to_end_sec),
        "process_cpu_sec": float(process_cpu_sec),
    }
    payload = {
        "schema_version": BENCHMARK_SCHEMA_VERSION,
        "case": case["id"],
        "measurement": measurement,
        "stage_timings_sec": timings,
        "digest": digest["digest"],
        "digest_manifest": str(output_dir / "financial_snapshot" / "manifest.json"),
        "environment": environment_identity(),
    }
    _write_json(Path(args.result_json), payload)
    return payload


def _candidate_report(
    *,
    spec_path: Path,
    repo_root: Path,
    panel_path: Path,
    cases: list[dict[str, object]],
    warmups: int,
    repeats: int,
    output_dir: Path,
) -> dict[str, object]:
    identity = code_identity(repo_root)
    samples: list[dict[str, object]] = []
    digest_checks: list[dict[str, object]] = []
    for case in cases:
        case_id = str(case["id"])
        for warmup_index in range(warmups):
            _run_worker(
                repo_root=repo_root,
                spec_path=spec_path,
                case_id=case_id,
                output_dir=output_dir / case_id / f"warmup_{warmup_index + 1:02d}",
                panel_path=panel_path,
            )
        first_manifest: Path | None = None
        for repeat_index in range(repeats):
            sample = _run_worker(
                repo_root=repo_root,
                spec_path=spec_path,
                case_id=case_id,
                output_dir=output_dir / case_id / f"sample_{repeat_index + 1:02d}",
                panel_path=panel_path,
            )
            sample["repeat_index"] = repeat_index + 1
            samples.append(sample)
            manifest = Path(str(sample["digest_manifest"]))
            if first_manifest is None:
                first_manifest = manifest
            else:
                digest_checks.append(compare_financial_snapshots(first_manifest, manifest))
    valid = all(bool(check["equal"]) for check in digest_checks)
    return {
        "schema_version": BENCHMARK_SCHEMA_VERSION,
        "mode": "candidate",
        "formal_eligible": False,
        "acceptance_status": "candidate_only_dirty_worktree" if identity["dirty"] else "candidate_only",
        "valid": valid,
        "code_identity": identity,
        "environment": environment_identity(),
        "spec": str(spec_path),
        "spec_sha256": sha256_file(spec_path),
        "raw_samples": samples,
        "digest_checks": digest_checks,
    }


def _ratios(values: Iterable[tuple[float, float]]) -> list[float]:
    return [candidate / baseline for baseline, candidate in values if baseline > 0 and candidate >= 0]


def _ratio_stats(values: Sequence[float], *, seed: int = BOOTSTRAP_SEED) -> dict[str, object]:
    clean = np.asarray([float(value) for value in values if value > 0 and math.isfinite(value)], dtype=np.float64)
    if len(clean) == 0:
        return {"count": 0, "geometric_mean": None, "median": None, "upper_95": None}
    logs = np.log(clean)
    rng = np.random.default_rng(seed)
    sampled = rng.choice(logs, size=(10_000, len(logs)), replace=True).mean(axis=1)
    return {
        "count": int(len(clean)),
        "geometric_mean": float(np.exp(logs.mean())),
        "median": float(np.median(clean)),
        "upper_95": float(np.exp(np.quantile(sampled, 0.95))),
    }


def _paired_summary(pairs: Sequence[Mapping[str, object]]) -> dict[str, object]:
    metrics = (
        "panel_load_sec",
        "decision_build_sec",
        "engine_run_sec",
        "projection_sec",
        "artifact_write_sec",
        "kernel_sec",
        "end_to_end_sec",
        "process_cpu_sec",
        "peak_rss_bytes",
    )
    by_case: dict[str, dict[str, object]] = {}
    for case_id in sorted({str(pair["case"]) for pair in pairs}, key=str.casefold):
        case_pairs = [pair for pair in pairs if str(pair["case"]) == case_id]
        by_case[case_id] = {}
        for metric in metrics:
            values: list[tuple[float, float]] = []
            for pair in case_pairs:
                baseline = pair["baseline"]
                candidate = pair["candidate"]
                if not isinstance(baseline, dict) or not isinstance(candidate, dict):
                    continue
                if metric == "peak_rss_bytes":
                    left = float(baseline.get(metric, 0.0))
                    right = float(candidate.get(metric, 0.0))
                else:
                    left = float(baseline["measurement"].get(metric, 0.0))  # type: ignore[index]
                    right = float(candidate["measurement"].get(metric, 0.0))  # type: ignore[index]
                values.append((left, right))
            by_case[case_id][metric] = _ratio_stats(_ratios(values))

    def aggregate(case_ids: set[str], metric: str) -> dict[str, object]:
        values: list[float] = []
        for pair in pairs:
            if str(pair["case"]) not in case_ids:
                continue
            baseline = pair["baseline"]
            candidate = pair["candidate"]
            if metric == "peak_rss_bytes":
                left = float(baseline[metric])  # type: ignore[index]
                right = float(candidate[metric])  # type: ignore[index]
            else:
                left = float(baseline["measurement"][metric])  # type: ignore[index]
                right = float(candidate["measurement"][metric])  # type: ignore[index]
            if left > 0 and right >= 0:
                values.append(right / left)
        return _ratio_stats(values)

    aggregates = {
        "P1_P4_decision_build": aggregate({"P1", "P2", "P3", "P4"}, "decision_build_sec"),
        "P1_P4_kernel": aggregate({"P1", "P2", "P3", "P4"}, "kernel_sec"),
        "P2_P5_peak_rss": aggregate({"P2", "P3", "P4", "P5"}, "peak_rss_bytes"),
        "P5_end_to_end": aggregate({"P5"}, "end_to_end_sec"),
    }
    checks = {
        "decision_build_upper_95_le_0_80": (aggregates["P1_P4_decision_build"]["upper_95"] or math.inf) <= 0.80,
        "kernel_upper_95_le_0_85": (aggregates["P1_P4_kernel"]["upper_95"] or math.inf) <= 0.85,
        "peak_rss_upper_95_le_0_90": (aggregates["P2_P5_peak_rss"]["upper_95"] or math.inf) <= 0.90,
        "p5_end_to_end_upper_95_le_0_95": (aggregates["P5_end_to_end"]["upper_95"] or math.inf) <= 0.95,
    }
    individual_ok = True
    for case_summary in by_case.values():
        for metric in ("decision_build_sec", "kernel_sec", "end_to_end_sec", "peak_rss_bytes"):
            median = case_summary[metric]["median"]  # type: ignore[index]
            if median is not None and float(median) > 1.03:
                individual_ok = False
    checks["all_single_case_wall_rss_medians_le_1_03"] = individual_ok
    return {"by_case": by_case, "aggregates": aggregates, "checks": checks, "passed": all(checks.values())}


def _paired_report(
    *,
    spec_path: Path,
    baseline_root: Path,
    candidate_root: Path,
    panel_path: Path,
    cases: list[dict[str, object]],
    warmups: int,
    pair_count: int,
    output_dir: Path,
) -> dict[str, object]:
    baseline_identity = code_identity(baseline_root)
    candidate_identity = code_identity(candidate_root)
    if baseline_identity["dirty"] or candidate_identity["dirty"]:
        raise BenchmarkError(
            "formal paired A/B requires two clean worktrees; "
            f"baseline_dirty={baseline_identity['dirty']} candidate_dirty={candidate_identity['dirty']}"
        )
    if baseline_identity["repo_root"] == candidate_identity["repo_root"]:
        raise BenchmarkError("baseline and candidate must be independent worktrees")
    pairs: list[dict[str, object]] = []
    digest_checks: list[dict[str, object]] = []
    for case in cases:
        case_id = str(case["id"])
        for side, repo_root in (("baseline", baseline_root), ("candidate", candidate_root)):
            for warmup_index in range(warmups):
                _run_worker(
                    repo_root=repo_root,
                    spec_path=spec_path,
                    case_id=case_id,
                    output_dir=output_dir / case_id / f"warmup_{side}_{warmup_index + 1:02d}",
                    panel_path=panel_path,
                    baseline_legacy_contract=side == "baseline",
                )
        for pair_index in range(1, pair_count + 1):
            order = (
                (("baseline", baseline_root), ("candidate", candidate_root))
                if pair_index % 2 == 1
                else (("candidate", candidate_root), ("baseline", baseline_root))
            )
            samples: dict[str, dict[str, object]] = {}
            for side, repo_root in order:
                samples[side] = _run_worker(
                    repo_root=repo_root,
                    spec_path=spec_path,
                    case_id=case_id,
                    output_dir=output_dir / case_id / f"pair_{pair_index:02d}_{side}",
                    panel_path=panel_path,
                    baseline_legacy_contract=side == "baseline",
                )
            comparison = compare_financial_snapshots(
                Path(str(samples["baseline"]["digest_manifest"])),
                Path(str(samples["candidate"]["digest_manifest"])),
            )
            digest_checks.append({"case": case_id, "pair": pair_index, **comparison})
            pairs.append(
                {
                    "case": case_id,
                    "pair": pair_index,
                    "order": [side for side, _repo in order],
                    "baseline": samples["baseline"],
                    "candidate": samples["candidate"],
                }
            )
    digest_equal = all(bool(check["equal"]) for check in digest_checks)
    performance = _paired_summary(pairs) if digest_equal else None
    return {
        "schema_version": BENCHMARK_SCHEMA_VERSION,
        "mode": "formal_paired_ab",
        "formal_eligible": True,
        "valid": digest_equal,
        "passed": bool(digest_equal and performance and performance["passed"]),
        "baseline_identity": baseline_identity,
        "candidate_identity": candidate_identity,
        "environment": environment_identity(),
        "spec": str(spec_path),
        "spec_sha256": sha256_file(spec_path),
        "warmups_per_side": warmups,
        "pair_count": pair_count,
        "raw_pairs": pairs,
        "digest_checks": digest_checks,
        "performance": performance,
    }


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)

    verify = subparsers.add_parser("verify-inputs", help="Verify every fixed input and source hash.")
    verify.add_argument("--spec", default=str(DEFAULT_SPEC))
    verify.add_argument("--panel-path", default="")

    materialize = subparsers.add_parser("materialize-inputs", help="Materialize the fixed S0 manifests.")
    materialize.add_argument("--spec", default=str(DEFAULT_SPEC))
    materialize.add_argument("--source-compiled-plan", required=True)
    materialize.add_argument("--panel-path", required=True)

    compare = subparsers.add_parser("compare-digests", help="Compare two canonical digest snapshots.")
    compare.add_argument("--baseline", required=True)
    compare.add_argument("--candidate", required=True)

    candidate = subparsers.add_parser("candidate", help="Run local candidate-only samples.")
    candidate.add_argument("--spec", default=str(DEFAULT_SPEC))
    candidate.add_argument("--repo-root", default=str(ROOT))
    candidate.add_argument("--panel-path", default="")
    candidate.add_argument("--cases", default="P0")
    candidate.add_argument("--warmups", type=int, default=0)
    candidate.add_argument("--repeats", type=int, default=1)
    candidate.add_argument("--output-dir", default="output/tools/v1_panel_native_candidate")
    candidate.add_argument("--json-out", default="")

    paired = subparsers.add_parser("paired", help="Run the formal clean-worktree paired A/B protocol.")
    paired.add_argument("--spec", default=str(DEFAULT_SPEC))
    paired.add_argument("--baseline-worktree", required=True)
    paired.add_argument("--candidate-worktree", required=True)
    paired.add_argument("--panel-path", default="")
    paired.add_argument("--cases", default="P1,P2,P3,P4,P5")
    paired.add_argument("--warmups", type=int, default=3)
    paired.add_argument("--pairs", type=int, default=15)
    paired.add_argument("--output-dir", default="output/tools/v1_panel_native_paired")
    paired.add_argument("--json-out", default="")

    worker = subparsers.add_parser("worker", help=argparse.SUPPRESS)
    worker.add_argument("--repo-root", required=True)
    worker.add_argument("--spec", required=True)
    worker.add_argument("--case", required=True)
    worker.add_argument("--panel-path", required=True)
    worker.add_argument("--output-dir", required=True)
    worker.add_argument("--result-json", required=True)
    worker.add_argument("--marker", required=True)
    worker.add_argument("--baseline-legacy-contract", action="store_true")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        if args.command == "verify-inputs":
            spec_path = _spec_path(args.spec)
            report = verify_inputs(
                spec_path,
                panel_path_override=Path(args.panel_path).resolve() if args.panel_path else None,
            )
            print(json.dumps(_json_safe(report), ensure_ascii=True, sort_keys=True))
            return 0 if report["ok"] else 1
        if args.command == "materialize-inputs":
            report = materialize_inputs(
                _spec_path(args.spec),
                source_compiled_plan=Path(args.source_compiled_plan),
                panel_path=Path(args.panel_path),
            )
            print(json.dumps(_json_safe(report), ensure_ascii=True, sort_keys=True))
            return 0 if report["ok"] else 1
        if args.command == "compare-digests":
            report = compare_financial_snapshots(Path(args.baseline), Path(args.candidate))
            print(json.dumps(_json_safe(report), ensure_ascii=True, sort_keys=True))
            return 0 if report["equal"] else 1
        if args.command == "worker":
            _worker_run(args)
            return 0

        spec_path = _spec_path(args.spec).resolve()
        spec = _read_json(spec_path)
        panel_record = spec["inputs"]["panel"]  # type: ignore[index]
        panel_path = (
            Path(args.panel_path).resolve()
            if args.panel_path
            else _resolve_input_path(spec_path, panel_record["path"])
        )
        verified = verify_inputs(spec_path, panel_path_override=panel_path)
        if not verified["ok"]:
            raise BenchmarkError("fixed input verification failed: " + " | ".join(verified["errors"]))
        cases = _selected_cases(spec, args.cases)
        output_dir = Path(args.output_dir)
        if not output_dir.is_absolute():
            output_dir = ROOT / output_dir
        output_dir = output_dir.resolve()
        if args.command == "candidate":
            report = _candidate_report(
                spec_path=spec_path,
                repo_root=Path(args.repo_root),
                panel_path=panel_path,
                cases=cases,
                warmups=max(0, int(args.warmups)),
                repeats=max(1, int(args.repeats)),
                output_dir=output_dir,
            )
        else:
            report = _paired_report(
                spec_path=spec_path,
                baseline_root=Path(args.baseline_worktree),
                candidate_root=Path(args.candidate_worktree),
                panel_path=panel_path,
                cases=cases,
                warmups=max(0, int(args.warmups)),
                pair_count=max(1, int(args.pairs)),
                output_dir=output_dir,
            )
        json_out = Path(args.json_out) if args.json_out else output_dir / "report.json"
        if not json_out.is_absolute():
            json_out = ROOT / json_out
        _write_json(json_out, report)
        print(json.dumps({"ok": True, "report": str(json_out), "mode": report["mode"], "valid": report["valid"]}, ensure_ascii=True, sort_keys=True))
        return 0 if report["valid"] else 1
    except BenchmarkError as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=True, sort_keys=True), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
