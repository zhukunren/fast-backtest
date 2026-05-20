"""D2 sample snapshot export helpers for Engine V3."""
from __future__ import annotations

import csv
import hashlib
import json
from dataclasses import asdict, dataclass, field
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any, Callable, Iterable, Mapping, Sequence

from .catalog import DatasetCatalogEntry
from .materialization import build_materialization_plan
from .snapshot import SnapshotPreflight, preflight_snapshot_manifest


class D2SampleExportError(ValueError):
    """Raised when the D2 sample snapshot cannot be exported."""


D2_DATASET_ID = "d2_ashare_growth_pool_mysql_logical_20240101_20251231"
DEFAULT_D2_SAMPLE_START_DATE = "20240102"
DEFAULT_D2_SAMPLE_END_DATE = "20240131"
DEFAULT_D2_SAMPLE_MAX_SYMBOLS = 20
DEFAULT_D2_SAMPLE_SCAN_LIMIT = 500
DEFAULT_D2_SAMPLE_COLUMNS = (
    "trade_date",
    "stock_code",
    "open",
    "high",
    "low",
    "close",
    "volume",
    "amount",
    "pre_close",
    "pct_chg",
)

StockUniverseReader = Callable[[], Any]
OhlcvReader = Callable[[str, str, str, Sequence[str]], Any]


def _normalize_text(value: Any) -> str:
    return str(value or "").strip()


def _normalize_date_text(value: Any) -> str:
    if isinstance(value, datetime):
        return value.strftime("%Y-%m-%d")
    if isinstance(value, date):
        return value.strftime("%Y-%m-%d")
    text = _normalize_text(value)
    if len(text) == 8 and text.isdigit():
        return f"{text[:4]}-{text[4:6]}-{text[6:8]}"
    return text


def _date_sort_key(value: Any) -> str:
    return _normalize_date_text(value).replace("-", "").replace("/", "")


def _iter_records(table_like: Any) -> Iterable[Mapping[str, Any]]:
    if table_like is None:
        return ()
    to_dict = getattr(table_like, "to_dict", None)
    if callable(to_dict):
        records = to_dict(orient="records")
        return tuple(record for record in records if isinstance(record, Mapping))
    if isinstance(table_like, Mapping):
        return (table_like,)
    return tuple(record for record in table_like if isinstance(record, Mapping))


def _record_value(record: Mapping[str, Any], *names: str) -> Any:
    for name in names:
        if name in record:
            return record[name]
    folded = {str(key).casefold(): key for key in record}
    for name in names:
        key = folded.get(name.casefold())
        if key is not None:
            return record[key]
    return ""


def _normalize_symbol_code(raw: Any) -> str:
    return _normalize_text(raw).upper()


def _is_bj_symbol(symbol_code: str) -> bool:
    return symbol_code.endswith(".BJ") or symbol_code.startswith(("8", "4"))


def _is_st_name(raw_name: Any) -> bool:
    name = _normalize_text(raw_name).upper().replace(" ", "")
    return "ST" in name


def resolve_d2_sample_symbols(
    universe_records: Any,
    *,
    universe_prefixes: Sequence[str],
    exclude_bj: bool,
    exclude_st: bool,
    max_symbols: int | None = None,
) -> tuple[str, ...]:
    if max_symbols is not None and max_symbols <= 0:
        raise D2SampleExportError("max_symbols must be positive.")
    prefixes = tuple(_normalize_text(item) for item in universe_prefixes if _normalize_text(item))
    symbols: list[str] = []
    seen: set[str] = set()
    for record in _iter_records(universe_records):
        symbol_code = _normalize_symbol_code(_record_value(record, "stock_code", "ts_code", "symbol"))
        if not symbol_code or symbol_code in seen:
            continue
        bare_code = symbol_code.split(".", 1)[0]
        if prefixes and not bare_code.startswith(prefixes):
            continue
        if exclude_bj and _is_bj_symbol(symbol_code):
            continue
        if exclude_st and _is_st_name(_record_value(record, "stock_name", "name")):
            continue
        seen.add(symbol_code)
        symbols.append(symbol_code)
    sorted_symbols = tuple(sorted(symbols, key=str.casefold))
    if max_symbols is None:
        return sorted_symbols
    return sorted_symbols[:max_symbols]


def _coerce_cell(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, float):
        return repr(value)
    return _normalize_date_text(value)


def _normalize_ohlcv_rows(
    table_like: Any,
    *,
    symbol_code: str,
    columns: Sequence[str],
) -> tuple[dict[str, str], ...]:
    rows: list[dict[str, str]] = []
    wanted = tuple(columns)
    for record in _iter_records(table_like):
        row: dict[str, str] = {}
        for column in wanted:
            if column == "stock_code":
                value = _record_value(record, "stock_code", "ts_code", "symbol") or symbol_code
            else:
                value = _record_value(record, column)
            row[column] = _coerce_cell(value)
        if not row.get("trade_date"):
            continue
        rows.append(row)
    return tuple(rows)


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _dtype_for_column(column: str) -> str:
    if column == "trade_date":
        return "date"
    if column == "stock_code":
        return "string"
    if column == "volume":
        return "float64"
    return "float64"


def _write_csv_partition(path: Path, *, rows: Sequence[Mapping[str, str]], columns: Sequence[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(columns), lineterminator="\n")
        writer.writeheader()
        for row in rows:
            writer.writerow({column: row.get(column, "") for column in columns})


def _write_manifest(
    path: Path,
    *,
    dataset_id: str,
    start_date: str,
    end_date: str,
    created_at: str,
    columns: Sequence[str],
    row_count: int,
    symbol_count: int,
    partition_name: str,
    partition_sha256: str,
    notes: Sequence[str],
) -> None:
    manifest = {
        "version": "2026-05-20.d2_sample.v1",
        "dataset_id": dataset_id,
        "status": "ready",
        "source_dataset_id": dataset_id,
        "snapshot_format": "csv",
        "window": {
            "start_time": start_date,
            "end_time": end_date,
        },
        "primary_keys": ["trade_date", "stock_code"],
        "columns": [{"name": column, "dtype": _dtype_for_column(column)} for column in columns],
        "row_count": row_count,
        "symbol_count": symbol_count,
        "partitions": [
            {
                "path": partition_name,
                "format": "csv",
                "row_count": row_count,
                "sha256": partition_sha256,
            }
        ],
        "created_at": created_at,
        "notes": list(notes),
    }
    path.write_text(json.dumps(manifest, ensure_ascii=True, indent=2), encoding="utf-8")


@dataclass(frozen=True, slots=True)
class D2SampleSnapshotExportResult:
    dataset_id: str
    target_root: str
    manifest_path: str
    partition_path: str
    symbols: tuple[str, ...]
    row_count: int
    symbol_count: int
    columns: tuple[str, ...]
    preflight: SnapshotPreflight
    warnings: tuple[str, ...] = field(default_factory=tuple)

    def as_dict(self) -> dict[str, Any]:
        payload = asdict(self)
        payload["symbols"] = list(self.symbols)
        payload["columns"] = list(self.columns)
        payload["warnings"] = list(self.warnings)
        payload["preflight"] = self.preflight.as_dict()
        return payload


def export_d2_sample_snapshot(
    entry: DatasetCatalogEntry,
    *,
    project_root: Path | str | None = None,
    output_root: Path | str | None = None,
    start_date: str = DEFAULT_D2_SAMPLE_START_DATE,
    end_date: str = DEFAULT_D2_SAMPLE_END_DATE,
    max_symbols: int = DEFAULT_D2_SAMPLE_MAX_SYMBOLS,
    scan_limit: int = DEFAULT_D2_SAMPLE_SCAN_LIMIT,
    created_at: str | None = None,
    columns: Sequence[str] = DEFAULT_D2_SAMPLE_COLUMNS,
    stock_universe_reader: StockUniverseReader,
    ohlcv_reader: OhlcvReader,
) -> D2SampleSnapshotExportResult:
    if entry.dataset_id != D2_DATASET_ID:
        raise D2SampleExportError(f"unsupported dataset for d2 sample export: {entry.dataset_id}")
    if entry.source_type != "mysql_logical_snapshot":
        raise D2SampleExportError(f"dataset {entry.dataset_id} source_type must be mysql_logical_snapshot")

    logical_source = entry.payload.get("logical_source")
    if not isinstance(logical_source, Mapping):
        logical_source = {}
    prefixes = tuple(logical_source.get("universe_prefixes") or ())
    exclude_bj = bool(logical_source.get("exclude_bj"))
    exclude_st = bool(logical_source.get("exclude_st"))

    target_root = (
        Path(output_root).resolve()
        if output_root is not None
        else Path(
            build_materialization_plan(entry, project_root=Path(project_root).resolve() if project_root else None).target_root  # type: ignore[union-attr]
        )
    )
    target_root.mkdir(parents=True, exist_ok=True)
    partition_path = target_root / "part-000.csv"
    manifest_path = target_root / "manifest.json"

    candidate_symbols = resolve_d2_sample_symbols(
        stock_universe_reader(),
        universe_prefixes=prefixes,
        exclude_bj=exclude_bj,
        exclude_st=exclude_st,
        max_symbols=None,
    )
    if not candidate_symbols:
        raise D2SampleExportError("d2 sample universe resolved no symbols.")
    if max_symbols <= 0:
        raise D2SampleExportError("max_symbols must be positive.")
    if scan_limit <= 0:
        raise D2SampleExportError("scan_limit must be positive.")

    all_rows: list[dict[str, str]] = []
    warnings: list[str] = []
    symbols_with_rows: list[str] = []
    for symbol_code in candidate_symbols[:scan_limit]:
        if len(symbols_with_rows) >= max_symbols:
            break
        try:
            symbol_rows = _normalize_ohlcv_rows(
                ohlcv_reader(symbol_code, start_date, end_date, columns),
                symbol_code=symbol_code,
                columns=columns,
            )
        except Exception as exc:
            warnings.append(f"symbol skipped: {symbol_code}: {type(exc).__name__}: {exc}")
            continue
        if not symbol_rows:
            warnings.append(f"symbol skipped: {symbol_code}: no rows")
            continue
        symbols_with_rows.append(symbol_code)
        all_rows.extend(symbol_rows)

    all_rows = sorted(all_rows, key=lambda row: (_date_sort_key(row.get("trade_date")), row.get("stock_code", "")))
    if not all_rows:
        raise D2SampleExportError(
            f"d2 sample export produced no rows after scanning {min(scan_limit, len(candidate_symbols))} symbols."
        )

    exported_symbols = tuple(sorted({row["stock_code"] for row in all_rows if row.get("stock_code")}, key=str.casefold))
    _write_csv_partition(partition_path, rows=all_rows, columns=columns)
    partition_sha256 = _sha256_file(partition_path)
    _write_manifest(
        manifest_path,
        dataset_id=entry.dataset_id,
        start_date=start_date,
        end_date=end_date,
        created_at=created_at or datetime.now(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z"),
        columns=columns,
        row_count=len(all_rows),
        symbol_count=len(exported_symbols),
        partition_name=partition_path.name,
        partition_sha256=partition_sha256,
        notes=(
            "D2 sample snapshot exported for Engine V3 data contract validation.",
            "This sample is not performance proof and is not a full benchmark dataset.",
        ),
    )
    preflight = preflight_snapshot_manifest(manifest_path, expected_dataset_id=entry.dataset_id)
    if not preflight.ready:
        raise D2SampleExportError("exported d2 sample failed preflight: " + "; ".join(preflight.blockers))

    return D2SampleSnapshotExportResult(
        dataset_id=entry.dataset_id,
        target_root=str(target_root),
        manifest_path=str(manifest_path),
        partition_path=str(partition_path),
        symbols=exported_symbols,
        row_count=len(all_rows),
        symbol_count=len(exported_symbols),
        columns=tuple(columns),
        preflight=preflight,
        warnings=tuple(warnings),
    )
