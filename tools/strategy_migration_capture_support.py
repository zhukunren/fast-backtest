"""Shared validation and serialization helpers for S8 capture tools."""
from __future__ import annotations

import ast
import configparser
import hashlib
import json
import shutil
from pathlib import Path
from typing import Any

import pandas as pd


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_PANEL = ROOT / "data" / "panel_cache" / "stock_daily.parquet"
DEFAULT_STOCK_BASIC = ROOT / "data" / "panel_cache" / "stock_basic.csv"
DEFAULT_TRADE_CALENDAR = ROOT / "data" / "panel_cache" / "trade_calendar.csv"
AVAILABLE_PANEL_FIELDS = {"trade_date", "stock_code", "open", "high", "low", "close", "volume", "amount"}
WEB_SCOPE = "web_strategy_library"
CUSTOM_SCOPE = "custom"


def _relative_path(path: Path) -> str:
    try:
        return path.resolve().relative_to(ROOT).as_posix()
    except ValueError:
        return path.name


def _normalize_scope(value: object) -> str:
    scope = str(value or "unspecified").strip()
    if not scope:
        raise ValueError("matrix scope must be non-empty")
    return scope


def _validate_scope_owners(scope: str, owner_names: list[str]) -> None:
    if scope != WEB_SCOPE:
        return
    out_of_scope = [name for name in owner_names if not name.startswith("web/strategy_library/")]
    if out_of_scope:
        raise ValueError(
            "web_strategy_library scope contains out-of-scope owners: "
            f"{sorted(out_of_scope, key=str.casefold)}"
        )


def _resolve_inventory_scope(source_roots: tuple[str, ...], scope: str | None) -> str:
    normalized_roots = tuple(str(item).replace("\\", "/").strip("/") for item in source_roots)
    return _normalize_scope(scope) if scope is not None else (
        WEB_SCOPE if normalized_roots == ("web/strategy_library",) else CUSTOM_SCOPE
    )


def _repo_relative(repo_root: Path, path: Path) -> str:
    try:
        return path.resolve().relative_to(repo_root.resolve()).as_posix()
    except ValueError as exc:
        raise ValueError(f"path is outside repository root: {path}") from exc


def _has_strategy_class(path: Path) -> bool:
    try:
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    except (OSError, SyntaxError) as exc:
        raise ValueError(f"cannot parse strategy source: {path}: {exc}") from exc
    return any(isinstance(node, ast.ClassDef) and node.name == "Strategy" for node in tree.body)


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _canonical_hash(value: Any) -> str:
    return hashlib.sha256(
        json.dumps(value, ensure_ascii=True, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()


def _records(frame: pd.DataFrame) -> list[dict[str, Any]]:
    value = json.loads(frame.to_json(orient="records", date_format="iso", double_precision=15))
    if not isinstance(value, list):
        raise ValueError("capture frame did not serialize to a list")
    return value


def _module_info(module: str) -> tuple[str, Path]:
    normalized = str(module).strip()
    relative = Path(*normalized.split(".")).with_suffix(".py")
    if not normalized.startswith("strategy_library.") or not (ROOT / relative).is_file():
        raise ValueError(f"local panel capture requires a local strategy_library module: {module}")
    return relative.as_posix(), ROOT / relative


def _source_info(
    module: str,
    *,
    source_path: Path | None,
    owner_name: str | None,
) -> tuple[str, Path, str]:
    if source_path is None:
        owner, path = _module_info(module)
        return owner, path, module
    path = source_path.resolve()
    try:
        owner = owner_name or path.relative_to(ROOT).as_posix()
    except ValueError as exc:
        raise ValueError(f"source path is outside repository: {path}") from exc
    if not path.is_file() or not owner.replace("\\", "/").endswith(".py"):
        raise ValueError(f"strategy source does not exist: {path}")
    return owner.replace("\\", "/"), path, str(path)


def _config_setting(path: Path, section: str, key: str, default: str) -> str:
    parser = configparser.ConfigParser(interpolation=None)
    parser.read(path, encoding="utf-8")
    return parser.get(section, key, fallback=default).strip()


def _load_manifest(panel_path: Path) -> dict[str, Any]:
    manifest_path = panel_path.with_suffix(".manifest.json")
    if not manifest_path.is_file():
        raise ValueError(f"panel manifest missing: {manifest_path}")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if manifest.get("schema_version") != 3 or not manifest.get("dataset_id"):
        raise ValueError("local panel manifest is not schema-v3 with dataset identity")
    if str(manifest.get("file_sha256") or "").strip() != _sha256(panel_path):
        raise ValueError("local panel content hash does not match manifest")
    return manifest


def _read_trade_days(path: Path, start: str, end: str) -> pd.DatetimeIndex:
    frame = pd.read_csv(path, dtype=str)
    if not {"cal_date", "is_open"}.issubset(frame.columns):
        raise ValueError("trade calendar requires cal_date/is_open")
    dates = pd.to_datetime(frame.loc[frame["is_open"].astype(str) == "1", "cal_date"], format="%Y%m%d")
    start_ts = pd.to_datetime(start, format="%Y%m%d")
    end_ts = pd.to_datetime(end, format="%Y%m%d")
    return pd.DatetimeIndex(sorted(set(dates[(dates >= start_ts) & (dates <= end_ts)])))


def _validate_slice(
    panel_path: Path,
    *,
    stock_codes: tuple[str, ...],
    start: str,
    end: str,
    required_fields: tuple[str, ...],
) -> None:
    fields = sorted(set(required_fields) | {"trade_date", "stock_code"}, key=str.casefold)
    frame = pd.read_parquet(
        panel_path,
        columns=fields,
        filters=[
            ("trade_date", ">=", pd.to_datetime(start, format="%Y%m%d")),
            ("trade_date", "<=", pd.to_datetime(end, format="%Y%m%d")),
            ("stock_code", "in", list(stock_codes)),
        ],
    )
    if frame.empty:
        raise ValueError("local panel slice is empty")
    actual_codes = {str(value).strip().upper() for value in frame["stock_code"].dropna()}
    missing_codes = sorted(set(stock_codes) - actual_codes, key=str.casefold)
    if missing_codes:
        raise ValueError(f"local panel slice missing explicit stock codes: {missing_codes}")
    if frame.duplicated(["stock_code", "trade_date"]).any():
        raise ValueError("local panel slice contains duplicate keys")
    missing = sorted(column for column in required_fields if frame[column].isna().any())
    if missing:
        raise ValueError(f"local panel slice has missing required fields: {missing}")


def _unsupported_spec(
    descriptor: object,
    *,
    allow_index: bool = False,
    board_member_path: Path | None = None,
) -> list[str]:
    spec = descriptor.spec
    meta = getattr(descriptor.strategy, "STRATEGY_META", {})
    advanced = getattr(descriptor, "advanced", None)
    reasons = [
        name
        for name, enabled in (
            ("execution_mode", str(meta.get("execution_mode", "panel")).casefold() != "panel"),
            ("use_index_timing", bool(getattr(spec, "use_index_timing", False)) and not allow_index),
            ("use_board_timing", bool(getattr(spec, "use_board_timing", False))),
            (
                "require_board_member",
                bool(getattr(spec, "require_board_member", False)) and board_member_path is None,
            ),
            (
                "advanced_data_inputs",
                bool(
                    advanced is not None
                    and (
                        getattr(advanced, "auxiliary_data", ())
                        or getattr(advanced, "reference_series", ())
                        or getattr(advanced, "cross_section_transforms", ())
                    )
                ),
            ),
        )
        if enabled
    ]
    return reasons


def _market_output_names(spec: object) -> set[str]:
    names: set[str] = set()
    for item in getattr(spec, "market_rank_specs", ()) or ():
        names.update((str(item.rank_col), str(item.pct_col), str(item.count_col)))
    for item in getattr(spec, "market_aggregate_specs", ()) or ():
        names.add(str(item.output_col))
    advanced = getattr(spec, "advanced", None)
    for item in getattr(advanced, "cross_section_transforms", ()) or ():
        names.add(str(getattr(item, "output_col", "")))
    return {name for name in names if name}


def _prepare_auxiliary_data(
    auxiliary_data_dir: Path | None,
    *,
    stock_basic_path: Path,
    trade_calendar_path: Path,
) -> Path | None:
    if auxiliary_data_dir is None:
        return None
    auxiliary_data_dir = auxiliary_data_dir.resolve()
    auxiliary_data_dir.mkdir(parents=True, exist_ok=True)
    for source in (stock_basic_path, trade_calendar_path):
        target = auxiliary_data_dir / source.name
        if not target.is_file():
            shutil.copy2(source, target)
    return auxiliary_data_dir


__all__ = [
    "AVAILABLE_PANEL_FIELDS",
    "CUSTOM_SCOPE",
    "DEFAULT_PANEL",
    "DEFAULT_STOCK_BASIC",
    "DEFAULT_TRADE_CALENDAR",
    "ROOT",
    "WEB_SCOPE",
    "_canonical_hash",
    "_config_setting",
    "_load_manifest",
    "_market_output_names",
    "_has_strategy_class",
    "_normalize_scope",
    "_repo_relative",
    "_relative_path",
    "_resolve_inventory_scope",
    "_prepare_auxiliary_data",
    "_read_trade_days",
    "_records",
    "_sha256",
    "_source_info",
    "_unsupported_spec",
    "_validate_scope_owners",
    "_validate_slice",
]
