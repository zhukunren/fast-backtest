from __future__ import annotations

import tools.update_data as data_entry


def test_cli_dry_run_state_is_published_to_data_owner(monkeypatch) -> None:
    seen: dict[str, object] = {}

    def fake_main(**kwargs):
        seen.update(kwargs)

    monkeypatch.setattr(data_entry, "main", fake_main)
    monkeypatch.setattr(data_entry, "DRY_RUN", False)

    assert (
        data_entry.cli_main(["--start-date", "20260101", "--end-date", "20260131", "--dry-run", "--codes", "000001.SZ"])
        == 0
    )

    assert seen["code_lists"] == {"stock": ["000001.SZ"]}
    assert data_entry._gap_runtime().dry_run is True
    assert data_entry.DRY_RUN is True


def test_extended_data_specs_use_explicit_api_names() -> None:
    specs = data_entry._client.stock_extended_specs()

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
    assert not hasattr(data_entry, "bind_runtime")
