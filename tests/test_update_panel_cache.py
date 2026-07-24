from __future__ import annotations

from tools import update_panel_cache


def test_update_panel_cache_adds_verify_by_default(monkeypatch) -> None:
    calls: dict[str, list[str]] = {}

    def _fake_build_panel_parquet_main(args: list[str]) -> int:
        calls["args"] = list(args)
        return 0

    monkeypatch.setattr(update_panel_cache, "build_panel_parquet_main", _fake_build_panel_parquet_main)

    rc = update_panel_cache.main([])

    assert rc == 0
    assert calls["args"] == ["--verify"]


def test_update_panel_cache_preserves_explicit_options(monkeypatch) -> None:
    calls: dict[str, list[str]] = {}

    def _fake_build_panel_parquet_main(args: list[str]) -> int:
        calls["args"] = list(args)
        return 0

    monkeypatch.setattr(update_panel_cache, "build_panel_parquet_main", _fake_build_panel_parquet_main)

    rc = update_panel_cache.main(
        [
            "--output=tmp/panel.parquet",
            "--include=000001.SZ",
            "--verify",
            "--dry-run",
        ]
    )

    assert rc == 0
    args = calls["args"]
    assert args.count("--output") == 0
    assert args.count("--verify") == 1
    assert "--output=tmp/panel.parquet" in args
    assert "--include=000001.SZ" in args
    assert "--dry-run" in args
