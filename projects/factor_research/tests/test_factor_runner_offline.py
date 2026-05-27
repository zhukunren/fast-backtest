from __future__ import annotations

import shutil
import sys
import tempfile
from contextlib import contextmanager
from pathlib import Path
from uuid import uuid4

import numpy as np
import pandas as pd
from tests_support import build_price_frame, temporary_env, write_local_market_dataset

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def _prepare_sample_data(sample_dir: Path) -> None:
    trade_days = pd.bdate_range("2024-01-02", "2024-06-28")
    x = np.arange(len(trade_days), dtype=float)
    specs = [
        ("300001.SZ", "FACTOR_A", "Software"),
        ("300002.SZ", "FACTOR_B", "Software"),
        ("301001.SZ", "FACTOR_C", "Electronics"),
        ("688001.SH", "FACTOR_D", "Biotech"),
        ("688002.SH", "FACTOR_E", "Biotech"),
    ]

    price_frames: dict[str, pd.DataFrame] = {}
    stock_rows: list[dict[str, str]] = []
    for idx, (stock_code, stock_name, industry) in enumerate(specs):
        close = 10.0 + 0.05 * x + 0.55 * np.sin(x / 4.0 + idx * 0.5) + idx * 0.25
        open_ = close * (1.0 + 0.001 * np.cos(x / 3.0 + idx * 0.4))
        high = np.maximum(open_, close) * 1.01
        low = np.minimum(open_, close) * 0.99
        volume = 900000 + idx * 70000 + ((x.astype(int) + idx) % 12) * 11000
        price_df = build_price_frame(
            trade_days,
            stock_code=stock_code,
            stock_name=stock_name,
            open_=open_.round(4),
            high=high.round(4),
            low=low.round(4),
            close=close.round(4),
            volume=volume.astype(int),
        )
        close_series = pd.Series(close.round(4))
        price_df["amount"] = (close_series * pd.Series(volume)).round(4)
        price_df["net_mf_amount"] = (100.0 + idx * 10.0 + x * 0.1).round(4)
        price_df["pre_close"] = close_series.shift(1).fillna(close_series.iloc[0]).round(4)
        price_df["pct_chg"] = ((close_series / price_df["pre_close"] - 1.0) * 100.0).round(6)
        price_frames[stock_code] = price_df
        stock_rows.append(
            {
                "stock_code": stock_code,
                "stock_name": stock_name,
                "industry": industry,
            }
        )

    write_local_market_dataset(
        sample_dir,
        price_frames=price_frames,
        stock_rows=stock_rows,
        trade_days=trade_days,
    )


@contextmanager
def _with_factor_env(sample_dir: Path, output_root: Path):
    with temporary_env(
        {
            "LOCAL_DATA_DIR": str(sample_dir.resolve()),
            "FACTOR_OUTPUT_DIR": str((output_root / "factor_output").resolve()),
            "FACTOR_REGISTRY_PATH": str((output_root / "factor_output" / "registry.jsonl").resolve()),
            "FACTOR_MIN_VALIDATION_RANKIC": "-1.0",
            "FACTOR_MIN_VALIDATION_ICIR": "-1.0",
            "FACTOR_MIN_COVERAGE_RATIO": "0.0",
            "FACTOR_MAX_CORR_WITH_POOL": "1.0",
        }
    ):
        yield


def test_factor_runner_offline_generates_artifacts_and_registry() -> None:
    tmp_root = Path(tempfile.gettempdir()) / f"factor_runner_{uuid4().hex}"
    sample_dir = tmp_root / "sample"
    output_root = tmp_root / "artifacts"
    sample_dir.mkdir(parents=True, exist_ok=True)
    output_root.mkdir(parents=True, exist_ok=True)

    try:
        _prepare_sample_data(sample_dir)
        with _with_factor_env(sample_dir, output_root):
            from config import get_config
            from projects.factor_research.factorlab import FactorEvaluationRequest, FactorResearchRunner

            cfg = get_config(reload=True)
            assert str(cfg.factors.output_dir).strip()

            runner = FactorResearchRunner(cfg=cfg)
            result = runner.evaluate(
                FactorEvaluationRequest(
                    factor_ref="projects.factor_research.factors.builtin.price_volume_trend",
                    start_time="20240102",
                    end_time="20240628",
                    horizons=(1, 5),
                    quantiles=3,
                    min_cross_section_size=2,
                    register=True,
                    train_end_time="2024-03-29",
                    validation_end_time="2024-05-15",
                )
            )

            assert result.run_dir.exists()
            assert result.registry_entry is not None
            assert result.summary["stock_count"] == 5
            assert result.summary["splits"]["train"]["row_count"] > 0
            assert result.summary["splits"]["validation"]["row_count"] > 0
            assert result.summary["splits"]["test"]["row_count"] > 0
            assert result.summary["quality_gate"]["checks"]["coverage_ratio"]["value"] >= 0.0
            assert (result.run_dir / "summary.json").exists()
            assert (result.run_dir / "panel.csv").exists()

            registry_path = Path(cfg.factors.registry_path)
            if not registry_path.is_absolute():
                registry_path = (cfg.paths.repo_root / registry_path).resolve()
            assert registry_path.exists()
    finally:
        shutil.rmtree(tmp_root, ignore_errors=True)


def test_factor_runner_preloaded_price_cache_accepts_iso_dates() -> None:
    tmp_root = Path(tempfile.gettempdir()) / f"factor_runner_preload_{uuid4().hex}"
    sample_dir = tmp_root / "sample"
    output_root = tmp_root / "artifacts"
    sample_dir.mkdir(parents=True, exist_ok=True)
    output_root.mkdir(parents=True, exist_ok=True)

    try:
        _prepare_sample_data(sample_dir)
        with _with_factor_env(sample_dir, output_root):
            from config import get_config
            from projects.factor_research.factorlab import FactorEvaluationRequest, FactorResearchRunner

            cfg = get_config(reload=True)
            runner = FactorResearchRunner(cfg=cfg)
            result = runner.evaluate(
                FactorEvaluationRequest(
                    factor_ref="projects.factor_research.factors.builtin.price_volume_trend",
                    start_time="2024-01-02",
                    end_time="2024-06-28",
                    horizons=(1,),
                    quantiles=3,
                    min_cross_section_size=2,
                    max_stocks=2,
                    n_jobs=2,
                    preload_prices=True,
                )
            )

            assert result.summary["stock_count"] == 2
            assert result.summary["preload_prices"] is True
            assert result.summary["n_jobs"] == 2
            assert result.summary["skipped_stock_count"] == 0
    finally:
        shutil.rmtree(tmp_root, ignore_errors=True)
