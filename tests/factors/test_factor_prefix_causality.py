from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]


def _run(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "tools/codex_factor.py", *args], cwd=ROOT, check=False, capture_output=True, text=True
    )


def _write_future_looking_factor(root: Path) -> tuple[Path, Path]:
    source = root / "future_leak.py"
    config = root / "future_leak.config.ini"
    source.write_text(
        """
from __future__ import annotations

import numpy as np

from factor_runtime import FactorDefinition, FactorEvaluationSpec
from quant_runtime.features import CustomKernel, FeatureGraph
from quant_runtime.stores import BaseRef, FeatureRef


def _next_return(values, _row_space):
    close = values[\"close\"]
    result = np.full(len(close), np.nan, dtype=float)
    result[:-1] = close[1:] / close[:-1] - 1.0
    return result


def build_factor():
    graph = FeatureGraph()
    close = BaseRef(\"close\")
    factor = graph.add(
        \"custom\",
        (close,),
        output_name=\"factor_value\",
        node_id=\"future_return\",
        custom_kernel=CustomKernel(
            \"future_return\",
            _next_return,
            (close,),
            FeatureRef(\"factor_value\", node_id=\"future_return\"),
        ),
    )
    return graph, FactorDefinition(
        name=\"future_leak\",
        primary=factor,
        evaluation=FactorEvaluationSpec(horizons=(1,), quantiles=2, minimum_breadth=2),
    )


FACTOR_FACTORY = build_factor
""".strip()
        + "\n",
        encoding="utf-8",
    )
    config.write_text(
        """
[factor]
name = future_leak
title = Future leak
family = custom
source_file = future_leak.py
universe_mode = static_snapshot
universe_prefixes =
universe_label = Static universe
start_date =
end_date =
read_lookback = 0
label_tail = 1
observation_time = close
decision_time = next_open
label_price = close
horizons = 1
quantiles = 2
minimum_breadth = 2
direction = 1
preprocessing =
neutralization =
tie_policy = average_rank_stable_bucket
availability_fields =
missing_value_policy = drop
benchmark =
exact_horizon_policy = calendar_exact
missing_horizon_policy = nan
objective_horizon = 1
qualification_thresholds = {\"min_mean_rank_ic\": 0.9}
qualification_comparison = strict
""".strip()
        + "\n",
        encoding="utf-8",
    )
    return source, config


def test_factor_cli_rejects_future_looking_custom_kernel(tmp_path: Path) -> None:
    source, config = _write_future_looking_factor(tmp_path)
    dates = pd.date_range("2024-01-02", periods=5, freq="D")
    growth = {"A": 1.10, "B": 1.07, "C": 1.04, "D": 1.02}
    panel = pd.DataFrame(
        [
            {"trade_date": date, "stock_code": code, "open": multiplier ** (index - 1), "close": multiplier**index}
            for code, multiplier in growth.items()
            for index, date in enumerate(dates)
        ]
    )
    panel_path = tmp_path / "panel.csv"
    output = tmp_path / "output"
    panel.to_csv(panel_path, index=False)

    completed = _run(
        "evaluate",
        "--module",
        str(source),
        "--config",
        str(config),
        "--panel",
        str(panel_path),
        "--output",
        str(output),
    )

    assert completed.returncode == 1, completed.stdout + completed.stderr
    assert json.loads(completed.stdout)["status"] == "Invalid"
    causality = json.loads((output / "causality.json").read_text(encoding="utf-8"))
    assert causality["status"] == "failed"
    assert causality["reason"] == "prefix_mismatch"
