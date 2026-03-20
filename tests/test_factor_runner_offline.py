from __future__ import annotations

import os
import shutil
import sys
from contextlib import contextmanager
from pathlib import Path
from uuid import uuid4

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def _prepare_sample_data(sample_dir: Path) -> None:
    prices_dir = sample_dir / "prices"
    prices_dir.mkdir(parents=True, exist_ok=True)

    trade_days = pd.bdate_range("2024-01-02", "2024-06-28")
    x = np.arange(len(trade_days), dtype=float)
    specs = [
        ("300001.SZ", "FACTOR_A", "Software"),
        ("300002.SZ", "FACTOR_B", "Software"),
        ("301001.SZ", "FACTOR_C", "Electronics"),
        ("688001.SH", "FACTOR_D", "Biotech"),
        ("688002.SH", "FACTOR_E", "Biotech"),
    ]

    stock_rows: list[dict[str, str]] = []
    for idx, (stock_code, stock_name, industry) in enumerate(specs):
        close = 10.0 + 0.05 * x + 0.55 * np.sin(x / 4.0 + idx * 0.5) + idx * 0.25
        open_ = close * (1.0 + 0.001 * np.cos(x / 3.0 + idx * 0.4))
        high = np.maximum(open_, close) * 1.01
        low = np.minimum(open_, close) * 0.99
        volume = 900000 + idx * 70000 + ((x.astype(int) + idx) % 12) * 11000
        price_df = pd.DataFrame(
            {
                "trade_date": trade_days.strftime("%Y%m%d"),
                "stock_code": stock_code,
                "stock_name": stock_name,
                "open": open_.round(4),
                "high": high.round(4),
                "low": low.round(4),
                "close": close.round(4),
                "volume": volume.astype(int),
            }
        )
        price_df.to_csv(prices_dir / f"{stock_code}.csv", index=False)
        stock_rows.append(
            {
                "stock_code": stock_code,
                "stock_name": stock_name,
                "industry": industry,
            }
        )

    pd.DataFrame(stock_rows).to_csv(sample_dir / "stock_basic.csv", index=False)
    pd.DataFrame({"cal_date": trade_days.strftime("%Y%m%d")}).to_csv(sample_dir / "trade_calendar.csv", index=False)


@contextmanager
def _with_factor_env(sample_dir: Path, output_root: Path):
    keys = [
        "LOCAL_DATA_DIR",
        "FACTOR_OUTPUT_DIR",
        "FACTOR_REGISTRY_PATH",
        "FACTOR_MIN_VALIDATION_RANKIC",
        "FACTOR_MIN_VALIDATION_ICIR",
        "FACTOR_MIN_COVERAGE_RATIO",
        "FACTOR_MAX_CORR_WITH_POOL",
    ]
    old_env = {key: os.environ.get(key) for key in keys}

    os.environ["LOCAL_DATA_DIR"] = str(sample_dir.resolve())
    os.environ["FACTOR_OUTPUT_DIR"] = str((output_root / "factor_output").resolve())
    os.environ["FACTOR_REGISTRY_PATH"] = str((output_root / "factor_output" / "registry.jsonl").resolve())
    os.environ["FACTOR_MIN_VALIDATION_RANKIC"] = "-1.0"
    os.environ["FACTOR_MIN_VALIDATION_ICIR"] = "-1.0"
    os.environ["FACTOR_MIN_COVERAGE_RATIO"] = "0.0"
    os.environ["FACTOR_MAX_CORR_WITH_POOL"] = "1.0"

    from config import get_config

    get_config(reload=True)
    try:
        yield
    finally:
        for key, value in old_env.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
        get_config(reload=True)


def test_factor_runner_offline_generates_artifacts_and_registry() -> None:
    tmp_root = ROOT / "_pytest_tmp" / f"factor_runner_{uuid4().hex}"
    sample_dir = tmp_root / "sample"
    output_root = tmp_root / "artifacts"
    sample_dir.mkdir(parents=True, exist_ok=True)
    output_root.mkdir(parents=True, exist_ok=True)

    try:
        _prepare_sample_data(sample_dir)
        with _with_factor_env(sample_dir, output_root):
            from config import get_config
            from factorlab import FactorEvaluationRequest, FactorResearchRunner

            cfg = get_config(reload=True)
            assert str(cfg.factors.output_dir).strip()

            runner = FactorResearchRunner(cfg=cfg)
            result = runner.evaluate(
                FactorEvaluationRequest(
                    factor_ref="factors.builtin.price_volume_trend",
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
