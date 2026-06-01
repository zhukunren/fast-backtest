from __future__ import annotations

import hashlib
import importlib
import json
import os
from dataclasses import replace
from datetime import datetime
from pathlib import Path
from functools import lru_cache
from types import ModuleType
from uuid import uuid4

import numpy as np
import pandas as pd

from config import get_config
from data import get_all_stocks, read_ohlcv_from_mysql
from core.dataframe_utils import (
    normalize_columns,
    parse_trade_date,
    validate_no_duplicate_dates,
    validate_required_columns,
)
from .evaluator import evaluate_factor_panel_splits
from .labels import add_forward_returns
from .neutralizer import neutralize_factor_panel
from .registry import FactorRegistry
from .schema import FactorEvaluationRequest, FactorEvaluationResult, FactorRegistryEntry
from .selector import choose_primary_horizon, estimate_factor_pool_correlation, evaluate_factor_quality_gates


@lru_cache(maxsize=1)
def _load_factors_module():
    return importlib.import_module("projects.factor_research.factors")


@lru_cache(maxsize=None)
def _load_factors_attr(name: str):
    attr = getattr(_load_factors_module(), name, None)
    if not callable(attr):
        raise RuntimeError(f"projects.factor_research.factors.{name} 不可用。")
    return attr

def _json_default(value):
    if isinstance(value, Path):
        return str(value)
    if isinstance(value, pd.Timestamp):
        return value.strftime("%Y-%m-%d")
    if isinstance(value, np.generic):
        return value.item()
    raise TypeError(f"Object of type {type(value).__name__} is not JSON serializable")


def _serialize_frame(df: pd.DataFrame) -> pd.DataFrame:
    out = df.copy()
    for col in out.columns:
        if pd.api.types.is_datetime64_any_dtype(out[col]):
            out[col] = pd.to_datetime(out[col], errors="raise").dt.strftime("%Y-%m-%d")
    return out


def _resolve_factor_n_jobs(cfg, request_n_jobs: int) -> int:
    if int(request_n_jobs or 0) > 0:
        return max(1, int(request_n_jobs))
    env_raw = str(os.environ.get("FACTOR_N_JOBS") or "").strip()
    if env_raw:
        if env_raw.casefold() == "auto":
            return max(1, int(getattr(getattr(cfg, "joblib", None), "n_jobs", 1) or 1))
        try:
            return max(1, int(env_raw))
        except ValueError:
            return 1
    return max(1, int(getattr(getattr(cfg, "joblib", None), "n_jobs", 1) or 1))


def _resolve_preload_prices(request_preload: bool) -> bool:
    env_raw = str(os.environ.get("FACTOR_PRELOAD_PRICES") or "").strip().casefold()
    if env_raw in {"1", "true", "yes", "on"}:
        return True
    if env_raw in {"0", "false", "no", "off"}:
        return False
    return bool(request_preload)


def _resolve_progress(request_progress: bool) -> bool:
    env_raw = str(os.environ.get("FACTOR_PROGRESS") or "").strip().casefold()
    if env_raw in {"1", "true", "yes", "on"}:
        return True
    if env_raw in {"0", "false", "no", "off"}:
        return False
    return bool(request_progress)


def _progress_iter(iterable, *, enabled: bool, total: int | None = None, desc: str = ""):
    if not enabled:
        return iterable
    from tqdm import tqdm

    return tqdm(iterable, total=total, desc=desc or None, unit="stock", dynamic_ncols=True)


def _factor_joblib_backends() -> tuple[str, ...]:
    preferred = str(os.environ.get("FACTOR_JOBLIB_BACKEND") or os.environ.get("JOBLIB_BACKEND") or "").strip().lower()
    if preferred:
        return (preferred,)
    return ("loky", "threading")


def _prepare_factor_price_frame(df: pd.DataFrame) -> pd.DataFrame:
    out = df.copy()
    out = normalize_columns(out)
    out = parse_trade_date(out)
    out = out.sort_values("trade_date", kind="mergesort").reset_index(drop=True)
    validate_no_duplicate_dates(out)
    validate_required_columns(out)
    out["stock_code"] = out["stock_code"].astype(str).str.strip().str.upper()
    return out


def _format_price_cache_date(value: str) -> str:
    return pd.to_datetime(value, errors="raise").strftime("%Y%m%d")


def _build_single_factor_panel(
    *,
    stock_code: str,
    module: ModuleType,
    request: FactorEvaluationRequest,
    cfg,
    stock_info: dict,
    price_cache=None,
) -> tuple[pd.DataFrame | None, dict[str, str] | None]:
    try:
        if price_cache is not None and hasattr(price_cache, "slice_df"):
            price_df = price_cache.slice_df(
                stock_code,
                _format_price_cache_date(request.start_time),
                _format_price_cache_date(request.end_time),
            )
            if price_df is None or price_df.empty:
                raise ValueError(
                    f"price_cache 查询结果为空: symbol_code={stock_code!r} "
                    f"start_date={request.start_time!r} end_date={request.end_time!r}"
                )
        else:
            price_df = read_ohlcv_from_mysql(
                stock_code,
                "stock",
                start_date=request.start_time,
                end_date=request.end_time,
                cfg=cfg,
            )
        price_df = _prepare_factor_price_frame(price_df)
        apply_factor_module = _load_factors_attr("apply_factor_module")
        factor_df = apply_factor_module(module, price_df, factor_col="factor_score")

        merge_keys = ["trade_date"]
        if "stock_code" in factor_df.columns:
            merge_keys.append("stock_code")
        factor_cols: list[str] = []
        for col in factor_df.columns:
            if col in merge_keys:
                continue
            if col == "factor_score" or col not in price_df.columns:
                factor_cols.append(col)
        merged = price_df.merge(
            factor_df.loc[:, [*merge_keys, *factor_cols]],
            on=merge_keys,
            how="left",
            sort=False,
        )

        if "industry_code" not in merged.columns:
            industry_val = (
                stock_info.get("industry_code")
                or stock_info.get("industry")
                or stock_info.get("industry_name")
                or ""
            )
            merged["industry_code"] = str(industry_val or "").strip()
        return merged, None
    except Exception as exc:
        return None, {"stock_code": stock_code, "reason": str(exc)}


class FactorResearchRunner:
    def __init__(self, *, cfg=None, registry: FactorRegistry | None = None) -> None:
        self.cfg = cfg or get_config()
        self.registry = registry or FactorRegistry.from_config(cfg=self.cfg)

    def evaluate(self, request: FactorEvaluationRequest) -> FactorEvaluationResult:
        load_factor = _load_factors_attr("load_factor")
        get_factor_meta = _load_factors_attr("get_factor_meta")
        get_factor_source_path = _load_factors_attr("get_factor_source_path")
        req = self._normalize_request(request)
        module = load_factor(req.factor_ref)
        meta = get_factor_meta(module)
        source_path = get_factor_source_path(module)
        code_sha256 = self._compute_code_sha256(source_path)

        universe_df = self._load_universe(req)
        panel_df, skipped_stocks = self._build_factor_panel(module, req, universe_df)
        if panel_df.empty:
            raise ValueError("因子评估失败: 没有生成任何有效因子面板数据")

        panel_df = add_forward_returns(panel_df, horizons=req.horizons, price_col="close")
        panel_df, size_proxy = self._enrich_panel_exposures(panel_df, universe_df)

        evaluation_factor_col = "factor_score"
        if req.neutralize_size or req.neutralize_industry:
            panel_df = neutralize_factor_panel(
                panel_df,
                factor_col="factor_score",
                output_col="factor_score_neutralized",
                use_size=req.neutralize_size,
                use_industry=req.neutralize_industry,
            )
            evaluation_factor_col = "factor_score_neutralized"

        split_boundaries = self._resolve_split_boundaries(panel_df, req)

        overall_summary, split_summaries, artifact_tables = evaluate_factor_panel_splits(
            panel_df,
            split_boundaries=split_boundaries,
            factor_col=evaluation_factor_col,
            horizons=req.horizons,
            quantiles=req.quantiles,
            min_cross_section_size=req.min_cross_section_size,
            direction=meta.direction,
        )

        primary_horizon = choose_primary_horizon(req.horizons)
        correlation_with_pool = estimate_factor_pool_correlation(
            panel_df,
            registry_entries=self.registry.load_entries(passed_only=True),
            candidate_ref=req.factor_ref,
            factor_col="factor_score",
        )

        summary = {
            "factor_ref": req.factor_ref,
            "factor_name": meta.name,
            "direction": meta.direction,
            "horizons": [int(item) for item in req.horizons],
            "primary_horizon": primary_horizon,
            "source_path": "" if source_path is None else str(source_path),
            "code_sha256": code_sha256,
            "start_time": req.start_time,
            "end_time": req.end_time,
            "train_end_time": split_boundaries["train_end_time"],
            "validation_end_time": split_boundaries["validation_end_time"],
            "quantiles": int(req.quantiles),
            "min_cross_section_size": int(req.min_cross_section_size),
            "max_stocks": int(req.max_stocks),
            "n_jobs": int(req.n_jobs),
            "preload_prices": bool(req.preload_prices),
            "progress": bool(req.progress),
            "row_count": int(len(panel_df)),
            "date_count": int(panel_df["trade_date"].nunique()),
            "stock_count": int(panel_df["stock_code"].nunique()),
            "universe_size": int(len(universe_df)),
            "loaded_stock_count": int(panel_df["stock_code"].nunique()),
            "skipped_stock_count": int(len(skipped_stocks)),
            "skipped_stocks": skipped_stocks,
            "coverage_ratio": float(overall_summary.get("coverage_ratio", 0.0) or 0.0),
            "evaluation_factor_col": evaluation_factor_col,
            "neutralization": {
                "size": bool(req.neutralize_size),
                "industry": bool(req.neutralize_industry),
                "applied": evaluation_factor_col == "factor_score_neutralized",
                "size_proxy": size_proxy,
            },
            "correlation_with_pool": correlation_with_pool,
            "overall": overall_summary,
            "splits": split_summaries,
        }
        quality_gate = evaluate_factor_quality_gates(
            summary,
            min_validation_rankic=self.cfg.factors.min_validation_rankic,
            min_validation_icir=self.cfg.factors.min_validation_icir,
            min_coverage_ratio=self.cfg.factors.min_coverage_ratio,
            max_corr_with_pool=self.cfg.factors.max_corr_with_pool,
        )
        summary["quality_gate"] = quality_gate

        run_dir = self._build_run_dir(req, meta.name)
        artifacts = self._write_artifacts(
            run_dir=run_dir,
            request=req,
            summary=summary,
            panel_df=panel_df,
            source_path=source_path,
            artifact_tables=artifact_tables,
        )

        registry_entry = None
        if req.register:
            registry_entry = FactorRegistryEntry(
                created_at=datetime.now().isoformat(timespec="seconds"),
                factor_ref=req.factor_ref,
                factor_name=meta.name,
                source_path="" if source_path is None else str(source_path),
                code_sha256=code_sha256,
                summary=summary,
                passed_quality_gates=bool(quality_gate["passed"]),
                failures=tuple(str(item) for item in quality_gate["failures"]),
                artifacts={key: str(value) for key, value in artifacts.items()},
            )
            self.registry.append(registry_entry)

        return FactorEvaluationResult(
            summary=summary,
            run_dir=run_dir,
            artifacts=artifacts,
            registry_entry=registry_entry,
        )

    def _normalize_request(self, request: FactorEvaluationRequest) -> FactorEvaluationRequest:
        horizons = tuple(int(item) for item in request.horizons if int(item) > 0) or tuple(self.cfg.factors.horizons)
        quantiles = int(request.quantiles) if int(request.quantiles) > 1 else int(self.cfg.factors.quantiles)
        min_cross_section_size = (
            int(request.min_cross_section_size)
            if int(request.min_cross_section_size) > 1
            else int(self.cfg.factors.min_cross_section_size)
        )
        max_stocks = int(request.max_stocks) if int(request.max_stocks) > 0 else int(self.cfg.factors.max_stocks_per_run)
        output_dir = str(request.output_dir or self.cfg.factors.output_dir).strip() or self.cfg.factors.output_dir
        return replace(
            request,
            horizons=horizons,
            quantiles=quantiles,
            min_cross_section_size=min_cross_section_size,
            max_stocks=max_stocks,
            output_dir=output_dir,
            neutralize_size=bool(request.neutralize_size or self.cfg.factors.neutralize_size),
            neutralize_industry=bool(request.neutralize_industry or self.cfg.factors.neutralize_industry),
            n_jobs=_resolve_factor_n_jobs(self.cfg, request.n_jobs),
            preload_prices=_resolve_preload_prices(request.preload_prices),
            progress=_resolve_progress(request.progress),
        )

    def _build_run_dir(self, request: FactorEvaluationRequest, factor_name: str) -> Path:
        root = Path(request.output_dir)
        if not root.is_absolute():
            root = (self.cfg.paths.repo_root / root).resolve()
        slug = "".join(ch if ch.isalnum() or ch in {"_", "-"} else "_" for ch in factor_name).strip("_") or "factor"
        run_id = datetime.now().strftime("%Y%m%d_%H%M%S") + "_" + uuid4().hex[:8]
        return root / f"{slug}_{run_id}"

    def _load_universe(self, request: FactorEvaluationRequest) -> pd.DataFrame:
        universe_df = get_all_stocks(cfg=self.cfg).copy()
        if universe_df.empty:
            raise ValueError("股票池为空")

        universe_df["stock_code"] = universe_df["stock_code"].astype(str).str.strip().str.upper()
        if "stock_name" in universe_df.columns:
            universe_df["stock_name"] = universe_df["stock_name"].astype(str).fillna("")

        prefixes = tuple(str(item).strip() for item in self.cfg.backtest.universe_prefixes if str(item).strip())
        if prefixes:
            prefix_mask = universe_df["stock_code"].str.split(".", n=1).str[0].str.startswith(prefixes)
            universe_df = universe_df.loc[prefix_mask].copy()
        if self.cfg.backtest.exclude_bj:
            universe_df = universe_df.loc[~universe_df["stock_code"].str.endswith(".BJ")].copy()
        if self.cfg.backtest.exclude_st and "stock_name" in universe_df.columns:
            name_upper = universe_df["stock_name"].astype(str).str.upper()
            universe_df = universe_df.loc[~name_upper.str.contains("ST", regex=False)].copy()

        if request.limit_stock_codes:
            allowed = {str(item).strip().upper() for item in request.limit_stock_codes if str(item).strip()}
            universe_df = universe_df.loc[universe_df["stock_code"].isin(allowed)].copy()

        universe_df = universe_df.sort_values("stock_code", kind="mergesort").reset_index(drop=True)
        if int(request.max_stocks) > 0:
            universe_df = universe_df.head(int(request.max_stocks)).copy()
        return universe_df

    def _prepare_price_frame(self, df: pd.DataFrame) -> pd.DataFrame:
        return _prepare_factor_price_frame(df)

    def _build_factor_panel(
        self,
        module: ModuleType,
        request: FactorEvaluationRequest,
        universe_df: pd.DataFrame,
    ) -> tuple[pd.DataFrame, list[dict[str, str]]]:
        apply_factor_module = _load_factors_attr("apply_factor_module")
        frames: list[pd.DataFrame] = []
        skipped: list[dict[str, str]] = []

        industry_map = universe_df.set_index("stock_code").to_dict(orient="index")
        stock_codes = [str(item) for item in universe_df["stock_code"].tolist()]
        _ = apply_factor_module
        results = self._run_factor_panel_jobs(module, request, stock_codes, industry_map)
        for frame, error in results:
            if frame is not None and not frame.empty:
                frames.append(frame)
            if error is not None:
                skipped.append(error)

        if not frames:
            return pd.DataFrame(), skipped

        panel_df = pd.concat(frames, ignore_index=True)
        panel_df = panel_df.sort_values(["stock_code", "trade_date"], kind="mergesort").reset_index(drop=True)
        return panel_df, skipped

    def _run_factor_panel_jobs(
        self,
        module: ModuleType,
        request: FactorEvaluationRequest,
        stock_codes: list[str],
        industry_map: dict,
    ) -> list[tuple[pd.DataFrame | None, dict[str, str] | None]]:
        n_jobs = max(1, int(request.n_jobs or 1))
        price_cache = self._build_price_cache(request, stock_codes) if request.preload_prices else None

        def _serial() -> list[tuple[pd.DataFrame | None, dict[str, str] | None]]:
            return [
                _build_single_factor_panel(
                    stock_code=stock_code,
                    module=module,
                    request=request,
                    cfg=self.cfg,
                    stock_info=industry_map.get(stock_code, {}),
                    price_cache=price_cache,
                )
                for stock_code in _progress_iter(
                    stock_codes,
                    enabled=bool(request.progress),
                    total=len(stock_codes),
                    desc="Factor panel",
                )
            ]

        try:
            if n_jobs <= 1 or len(stock_codes) <= 1:
                return _serial()

            def _parallel(backend_name: str):
                from joblib import Parallel, delayed

                results = Parallel(
                        n_jobs=n_jobs,
                        backend=backend_name,
                        batch_size=getattr(self.cfg.joblib, "batch_size", "auto"),
                        pre_dispatch="2*n_jobs",
                        return_as="generator",
                    )(
                        delayed(_build_single_factor_panel)(
                            stock_code=stock_code,
                            module=module,
                            request=request,
                            cfg=self.cfg,
                            stock_info=industry_map.get(stock_code, {}),
                            price_cache=price_cache,
                        )
                        for stock_code in stock_codes
                    )
                return list(
                    _progress_iter(
                        results,
                        enabled=bool(request.progress),
                        total=len(stock_codes),
                        desc="Factor panel",
                    )
                )

            last_error: Exception | None = None
            for backend_name in _factor_joblib_backends():
                try:
                    return _parallel(backend_name)
                except Exception as exc:
                    last_error = exc
                    if isinstance(exc, ImportError):
                        raise
            if last_error is not None:
                return _serial()
            return _serial()
        finally:
            if price_cache is not None and hasattr(price_cache, "cleanup"):
                price_cache.cleanup()

    def _build_price_cache(self, request: FactorEvaluationRequest, stock_codes: list[str]):
        from data.shared_price_cache import build_shared_price_frame_cache_from_mysql

        return build_shared_price_frame_cache_from_mysql(
            stock_codes,
            start_date=request.start_time,
            end_date=request.end_time,
            symbol_type="stock",
            cfg=self.cfg,
            allow_missing=True,
            progress_desc="Preload prices",
            show_progress=bool(request.progress),
        )

    def _enrich_panel_exposures(self, panel_df: pd.DataFrame, universe_df: pd.DataFrame) -> tuple[pd.DataFrame, str]:
        out = panel_df.copy()
        size_proxy = "missing"

        for col in ("log_mkt_cap", "total_mv", "circ_mv", "market_cap", "mkt_cap", "float_mv"):
            if col not in out.columns:
                continue
            values = pd.to_numeric(out[col], errors="coerce")
            positive = values.where(values > 0.0)
            if int(positive.notna().sum()) <= 0:
                continue
            out["log_mkt_cap"] = np.log(positive)
            size_proxy = col
            break

        if size_proxy == "missing" and {"close", "volume"}.issubset(out.columns):
            liquidity_proxy = pd.to_numeric(out["close"], errors="coerce") * pd.to_numeric(out["volume"], errors="coerce")
            liquidity_proxy = liquidity_proxy.where(liquidity_proxy > 0.0)
            if int(liquidity_proxy.notna().sum()) > 0:
                out["log_mkt_cap"] = np.log(liquidity_proxy)
                size_proxy = "close_x_volume"

        if "industry_code" not in out.columns and "stock_code" in universe_df.columns:
            attach = universe_df.loc[:, ["stock_code"]].copy()
            if "industry_code" in universe_df.columns:
                attach["industry_code"] = universe_df["industry_code"]
            elif "industry" in universe_df.columns:
                attach["industry_code"] = universe_df["industry"]
            elif "industry_name" in universe_df.columns:
                attach["industry_code"] = universe_df["industry_name"]
            if "industry_code" in attach.columns:
                out = out.merge(attach, on="stock_code", how="left", sort=False)

        if "industry_code" in out.columns:
            out["industry_code"] = out["industry_code"].astype(str).fillna("")
        return out, size_proxy

    def _resolve_split_boundaries(self, panel_df: pd.DataFrame, request: FactorEvaluationRequest) -> dict[str, str]:
        unique_dates = sorted(pd.to_datetime(panel_df["trade_date"], errors="raise").dropna().unique())
        if len(unique_dates) < 6:
            raise ValueError("因子评估日期过少，无法切分 train/validation/test")

        if request.train_end_time:
            train_end = pd.to_datetime(request.train_end_time, errors="raise").normalize()
        else:
            train_idx = max(0, min(len(unique_dates) - 3, int(len(unique_dates) * 0.6) - 1))
            train_end = pd.Timestamp(unique_dates[train_idx]).normalize()

        if request.validation_end_time:
            validation_end = pd.to_datetime(request.validation_end_time, errors="raise").normalize()
        else:
            validation_idx = max(1, min(len(unique_dates) - 2, int(len(unique_dates) * 0.8) - 1))
            validation_end = pd.Timestamp(unique_dates[validation_idx]).normalize()

        if train_end >= validation_end:
            raise ValueError("train_end_time 必须早于 validation_end_time")
        if validation_end >= pd.Timestamp(unique_dates[-1]).normalize():
            raise ValueError("validation_end_time 必须早于样本最后一天，留出 test 区间")

        return {
            "train_end_time": train_end.strftime("%Y-%m-%d"),
            "validation_end_time": validation_end.strftime("%Y-%m-%d"),
        }

    def _split_panel(self, panel_df: pd.DataFrame, split_boundaries: dict[str, str]) -> dict[str, pd.DataFrame]:
        out = panel_df.copy()
        out["trade_date"] = pd.to_datetime(out["trade_date"], errors="raise").dt.normalize()
        train_end = pd.to_datetime(split_boundaries["train_end_time"], errors="raise").normalize()
        validation_end = pd.to_datetime(split_boundaries["validation_end_time"], errors="raise").normalize()

        split_panels = {
            "train": out.loc[out["trade_date"] <= train_end].copy(),
            "validation": out.loc[(out["trade_date"] > train_end) & (out["trade_date"] <= validation_end)].copy(),
            "test": out.loc[out["trade_date"] > validation_end].copy(),
        }
        for split_name, split_df in split_panels.items():
            if split_df.empty:
                raise ValueError(f"{split_name} 切分为空，请调整 train/validation 边界")
        return split_panels

    def _write_artifacts(
        self,
        *,
        run_dir: Path,
        request: FactorEvaluationRequest,
        summary: dict,
        panel_df: pd.DataFrame,
        source_path: Path | None,
        artifact_tables: dict[str, pd.DataFrame],
    ) -> dict[str, Path]:
        run_dir.mkdir(parents=True, exist_ok=True)
        artifacts: dict[str, Path] = {}

        request_path = run_dir / "request.json"
        request_path.write_text(
            json.dumps(request.to_dict(), ensure_ascii=False, indent=2, default=_json_default),
            encoding="utf-8",
        )
        artifacts["request_json"] = request_path

        summary_path = run_dir / "summary.json"
        summary_path.write_text(
            json.dumps(summary, ensure_ascii=False, indent=2, default=_json_default),
            encoding="utf-8",
        )
        artifacts["summary_json"] = summary_path

        panel_path = run_dir / "panel.csv"
        _serialize_frame(panel_df).to_csv(panel_path, index=False, encoding="utf-8-sig")
        artifacts["panel_csv"] = panel_path

        if source_path is not None and source_path.exists():
            source_snapshot_path = run_dir / "factor_source.py"
            source_snapshot_path.write_text(source_path.read_text(encoding="utf-8"), encoding="utf-8")
            artifacts["factor_source_py"] = source_snapshot_path

        for key, table_df in artifact_tables.items():
            if not isinstance(table_df, pd.DataFrame):
                continue
            table_path = run_dir / f"{key}.csv"
            _serialize_frame(table_df).to_csv(table_path, index=False, encoding="utf-8-sig")
            artifacts[f"{key}_csv"] = table_path

        return artifacts

    def _compute_code_sha256(self, source_path: Path | None) -> str:
        if source_path is None or not source_path.exists():
            return ""
        return hashlib.sha256(source_path.read_bytes()).hexdigest()

