from __future__ import annotations

from types import SimpleNamespace

from backtest.allocation.allocator import _should_show_progress


def _make_cfg(*, quiet: bool):
    return SimpleNamespace(run=SimpleNamespace(quiet=quiet))


def test_should_show_progress_disabled_in_quiet_mode(monkeypatch):
    monkeypatch.setattr("backtest.allocation.allocator.sys.stdout.isatty", lambda: True)
    assert _should_show_progress(cfg=_make_cfg(quiet=True), total=10_000) is False


def test_should_show_progress_disabled_for_small_workloads(monkeypatch):
    monkeypatch.setattr("backtest.allocation.allocator.sys.stdout.isatty", lambda: True)
    assert _should_show_progress(cfg=_make_cfg(quiet=False), total=256) is False
    assert _should_show_progress(cfg=_make_cfg(quiet=False), total=128) is False


def test_should_show_progress_requires_tty_for_large_workloads(monkeypatch):
    monkeypatch.setattr("backtest.allocation.allocator.sys.stdout.isatty", lambda: False)
    assert _should_show_progress(cfg=_make_cfg(quiet=False), total=4096) is False

    monkeypatch.setattr("backtest.allocation.allocator.sys.stdout.isatty", lambda: True)
    assert _should_show_progress(cfg=_make_cfg(quiet=False), total=4096) is True
