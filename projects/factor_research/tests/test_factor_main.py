from __future__ import annotations

import json
import sys
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import projects.factor_research.main as factor_main


def test_factor_project_main_builds_evaluation_request(monkeypatch, tmp_path, capsys) -> None:
    fake_cfg = SimpleNamespace(
        backtest=SimpleNamespace(start_time="20240101", end_time="20240131"),
        factors=SimpleNamespace(
            horizons=(1, 5),
            quantiles=5,
            min_cross_section_size=10,
            max_stocks_per_run=20,
            output_dir=str(tmp_path / "factor_output"),
        ),
    )
    seen: dict[str, object] = {}

    class _FakeRequest:
        def __init__(self, **kwargs) -> None:
            seen["request_kwargs"] = kwargs

    class _FakeResult:
        summary = {"status": "summary_ok", "rankic_mean": 0.12}

        def to_dict(self) -> dict[str, object]:
            return {"status": "ok", "summary": self.summary}

    class _FakeRunner:
        def __init__(self, *, cfg) -> None:
            seen["runner_cfg"] = cfg

        def evaluate(self, request) -> _FakeResult:
            seen["request_obj"] = request
            return _FakeResult()

    def _parse_horizons(raw: str) -> tuple[int, ...]:
        seen["horizons_raw"] = raw
        return tuple(int(item) for item in raw.split(",") if item)

    monkeypatch.setattr(
        factor_main,
        "_load_factor_eval_deps",
        lambda: (lambda *, reload=False: fake_cfg, _FakeRequest, _FakeRunner, _parse_horizons),
    )

    rc = factor_main.main(
        [
            "--start",
            "20240201",
            "--end",
            "20240229",
            "--train-end",
            "20240212",
            "--validation-end",
            "20240220",
            "--horizons",
            "1,10",
            "--quantiles",
            "7",
            "--min-cross-section-size",
            "12",
            "--max-stocks",
            "30",
            "--n-jobs",
            "2",
            "--preload-prices",
            "--progress",
            "--output-dir",
            str(tmp_path / "custom_output"),
            "--stock",
            "000001.SZ",
            "--stock",
            "000002.SZ",
            "--register",
            "--neutralize-size",
            "--summary-only",
        ]
    )

    assert rc == 0
    assert seen["runner_cfg"] is fake_cfg
    assert seen["horizons_raw"] == "1,10"
    assert seen["request_kwargs"] == {
        "factor_ref": factor_main.DEFAULT_FACTOR_REF,
        "start_time": "20240201",
        "end_time": "20240229",
        "horizons": (1, 10),
        "quantiles": 7,
        "min_cross_section_size": 12,
        "max_stocks": 30,
        "output_dir": str(tmp_path / "custom_output"),
        "register": True,
        "neutralize_size": True,
        "neutralize_industry": False,
        "train_end_time": "20240212",
        "validation_end_time": "20240220",
        "limit_stock_codes": ("000001.SZ", "000002.SZ"),
        "n_jobs": 2,
        "preload_prices": True,
        "progress": True,
    }
    assert "request_obj" in seen
    assert json.loads(capsys.readouterr().out) == {"status": "summary_ok", "rankic_mean": 0.12}
