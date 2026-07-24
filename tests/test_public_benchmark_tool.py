from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

BENCHMARK_TOOL = ROOT / "tools" / "benchmark_public_api.py"
spec = importlib.util.spec_from_file_location("benchmark_public_api", BENCHMARK_TOOL)
assert spec is not None
assert spec.loader is not None
benchmark_public_api = importlib.util.module_from_spec(spec)
spec.loader.exec_module(benchmark_public_api)


def test_public_benchmark_data_expands_without_duplicate_price_keys() -> None:
    data = benchmark_public_api.build_benchmark_data(
        ROOT / "examples" / "sample_data" / "prices.csv",
        repeat_factor=2,
    )

    assert len(data) > 0
    assert not data.duplicated(["trade_date", "stock_code"]).any()
    assert data["trade_date"].is_monotonic_increasing


def test_public_benchmark_cli_writes_stable_json_schema(tmp_path: Path) -> None:
    output = tmp_path / "benchmark.json"

    exit_code = benchmark_public_api.main(
        [
            "--runs",
            "1",
            "--warmups",
            "0",
            "--repeat-factor",
            "1",
            "--json-out",
            str(output),
        ]
    )

    payload = json.loads(output.read_text(encoding="utf-8"))
    assert exit_code == 0
    assert payload["benchmark"] == "public_api_daily_backtest"
    assert payload["version"] == 1
    assert payload["rows"] > 0
    assert payload["runs"] == 1
    assert payload["warmups"] == 0
    assert payload["timings_sec"]["median"] >= 0.0
    assert "total_return" in payload["result"]
    assert {"python", "platform", "jshs", "numpy", "pandas"} <= set(payload["environment"])
