from __future__ import annotations

import json
from pathlib import Path

import pytest

import tools.hotpath_smoke as hotpath_smoke


pytestmark = pytest.mark.unit


def test_hotpath_smoke_runs_selected_local_cases() -> None:
    payload = hotpath_smoke.run_hotpath_cases(
        cases=("price_normalize", "price_slice"),
        rows=20,
        repeat=1,
    )

    assert payload["rows"] == 20
    assert set(payload["cases"]) == {"price_normalize", "price_slice"}
    assert payload["cases"]["price_normalize"]["result_rows"] == 20
    assert payload["cases"]["price_slice"]["result_rows"] > 0


def test_hotpath_smoke_main_writes_json_report(tmp_path: Path, capsys) -> None:
    out_path = tmp_path / "hotpath.json"

    rc = hotpath_smoke.main(
        [
            "--case",
            "price_slice",
            "--rows",
            "20",
            "--repeat",
            "1",
            "--json-out",
            str(out_path),
        ]
    )

    payload = json.loads(out_path.read_text(encoding="utf-8"))
    assert rc == 0
    assert set(payload["cases"]) == {"price_slice"}
    assert "price_slice" in capsys.readouterr().out
