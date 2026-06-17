from __future__ import annotations

from tools import update_panel_cache


def test_update_panel_cache_adds_daily_defaults(monkeypatch) -> None:
    calls: dict[str, list[str]] = {}

    def _fake_build_panel_parquet_main(args: list[str]) -> int:
        calls["args"] = list(args)
        return 0

    monkeypatch.setattr(update_panel_cache, "build_panel_parquet_main", _fake_build_panel_parquet_main)

    rc = update_panel_cache.main([])

    assert rc == 0
    args = calls["args"]
    assert "--source-table" not in args
    assert args[args.index("--output") + 1] == "data/panel_cache/stock_daily"
    assert args[args.index("--incremental-days") + 1] == "10"
    assert "--partition-by-year" in args
    assert "--verify" in args


def test_update_panel_cache_preserves_explicit_options(monkeypatch) -> None:
    calls: dict[str, list[str]] = {}

    def _fake_build_panel_parquet_main(args: list[str]) -> int:
        calls["args"] = list(args)
        return 0

    monkeypatch.setattr(update_panel_cache, "build_panel_parquet_main", _fake_build_panel_parquet_main)

    rc = update_panel_cache.main(
        [
            "--source-table=custom_daily_all",
            "--source=summary_table",
            "--output=tmp/panel",
            "--incremental-days=3",
            "--partition-by-year",
            "--verify",
            "--dry-run",
        ]
    )

    assert rc == 0
    args = calls["args"]
    assert args.count("--source-table") == 0
    assert args.count("--output") == 0
    assert args.count("--incremental-days") == 0
    assert args.count("--partition-by-year") == 1
    assert args.count("--verify") == 1
    assert "--source-table=custom_daily_all" in args
    assert "--source=summary_table" in args
    assert "--output=tmp/panel" in args
    assert "--incremental-days=3" in args
    assert "--dry-run" in args
