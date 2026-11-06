from __future__ import annotations

import pytest

import tools.update_data as data_entry

pytestmark = pytest.mark.unit


def test_cli_overrides_reach_current_storage_and_gap_settings(monkeypatch) -> None:
    observed: dict[str, object] = {}
    monkeypatch.setattr(data_entry, "DRY_RUN", False)
    monkeypatch.setattr(data_entry, "MYSQL_PORT", 3306)

    def fake_main(**kwargs):
        observed["dry_run"] = data_entry._gap_runtime().dry_run
        observed["mysql_port"] = data_entry._storage_settings().mysql_port

    monkeypatch.setattr(data_entry, "main", fake_main)
    data_entry.cli_main(["--start-date", "20260101", "--end-date", "20260131", "--dry-run", "--mysql-port", "3307"])

    assert observed["dry_run"] is data_entry.DRY_RUN is True
    assert observed["mysql_port"] == data_entry.MYSQL_PORT == 3307
