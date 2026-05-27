from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd
from tests_support import build_price_frame

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from projects.factor_research.factorlab.bridge import attach_factor_module, attach_factor_modules, attach_registered_factors
from projects.factor_research.factorlab.registry import FactorRegistry
from projects.factor_research.factorlab.schema import FactorRegistryEntry


def _build_price_frame() -> pd.DataFrame:
    trade_days = pd.bdate_range("2024-01-02", periods=50)
    x = np.arange(len(trade_days), dtype=float)
    close = 10.0 + 0.04 * x + 0.6 * np.sin(x / 4.0)
    open_ = close * (1.0 + 0.001 * np.cos(x / 3.5))
    high = np.maximum(open_, close) * 1.01
    low = np.minimum(open_, close) * 0.99
    volume = 800000 + (x.astype(int) % 10) * 12000
    return build_price_frame(
        trade_days,
        stock_code="300001.SZ",
        open_=open_.round(4),
        high=high.round(4),
        low=low.round(4),
        close=close.round(4),
        volume=volume.astype(int),
    )


def test_attach_factor_module_adds_named_column_without_reordering() -> None:
    df = _build_price_frame()
    out = attach_factor_module(
        df,
        "projects.factor_research.factors.builtin.price_volume_trend",
        output_col="pvt_score",
    )

    assert list(pd.to_datetime(out["trade_date"])) == list(pd.to_datetime(df["trade_date"]))
    assert "pvt_score" in out.columns
    assert int(out["pvt_score"].notna().sum()) > 0


def test_attach_factor_modules_supports_alias_tuples() -> None:
    df = _build_price_frame()
    out = attach_factor_modules(
        df,
        [
            ("trend_a", "projects.factor_research.factors.builtin.price_volume_trend"),
            ("trend_b", "projects.factor_research.factors.builtin.price_volume_trend"),
        ],
    )

    assert "trend_a" in out.columns
    assert "trend_b" in out.columns
    assert out["trend_a"].equals(out["trend_b"])


def test_attach_registered_factors_loads_approved_refs_from_registry() -> None:
    df = _build_price_frame()
    tmp_dir = ROOT / "_pytest_tmp" / "factor_bridge_registry"
    tmp_dir.mkdir(parents=True, exist_ok=True)
    registry = FactorRegistry(tmp_dir / "registry.jsonl", repo_root=ROOT)
    registry.append(
        FactorRegistryEntry(
            created_at="2026-03-20T00:00:00",
            factor_ref="projects.factor_research.factors.builtin.price_volume_trend",
            factor_name="price_volume_trend",
            source_path="",
            code_sha256="",
            summary={},
            passed_quality_gates=True,
        )
    )

    out = attach_registered_factors(df, registry=registry, limit=1)

    assert "approved_factor_1" in out.columns
    assert int(out["approved_factor_1"].notna().sum()) > 0
