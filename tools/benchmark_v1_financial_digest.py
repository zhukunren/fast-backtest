"""Canonical financial snapshot encoding for the V1 panel benchmark."""
from __future__ import annotations

import dataclasses
import hashlib
import json
import math
import struct
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd


DIGEST_SCHEMA_VERSION = 1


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


def _case_config_hash(case: Mapping[str, object]) -> str:
    return _sha256_bytes(_canonical_json_bytes(case.get("config", {})))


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


__all__ = [
    "BenchmarkError",
    "compare_financial_snapshots",
    "sha256_file",
    "write_financial_snapshot",
]
