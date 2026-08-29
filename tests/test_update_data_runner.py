from __future__ import annotations

import tools.updata_data as data_entry
import tools.update_data_runner as runner


def test_cli_dry_run_state_is_published_to_data_owner(monkeypatch) -> None:
    seen: dict[str, object] = {}

    def fake_main(**kwargs):
        seen.update(kwargs)

    monkeypatch.setattr(runner, "main", fake_main)
    monkeypatch.setattr(runner, "DRY_RUN", False)
    monkeypatch.setattr(data_entry, "DRY_RUN", False)
    runner.bind_runtime(vars(data_entry))

    assert runner.cli_main(
        [
            "--start-date",
            "20260101",
            "--end-date",
            "20260131",
            "--dry-run",
            "--codes",
            "000001.SZ",
        ]
    ) == 0

    assert seen["code_lists"] == {"stock": ["000001.SZ"]}
    assert runner.DRY_RUN is True
    assert data_entry.DRY_RUN is True


def test_extended_data_specs_use_explicit_api_names() -> None:
    runner.bind_runtime(vars(data_entry))

    specs = runner._stock_extended_specs()

    assert [spec.api_name for spec in specs] == [
        "daily_basic",
        "moneyflow",
        "adj_factor",
        "stk_limit",
        "suspend_d",
        "margin_detail",
        "bak_daily",
    ]
    assert not hasattr(data_entry, "pro")
