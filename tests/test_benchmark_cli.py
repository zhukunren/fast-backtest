"""CLI benchmark evidence must distinguish requested and observed workers."""

from __future__ import annotations


def test_benchmark_cli_observes_effective_workers_and_failure(monkeypatch) -> None:
    from types import SimpleNamespace

    from tools import benchmark_parallel as benchmark

    calls = []

    def run(command, **kwargs):
        calls.append((command, kwargs))
        return SimpleNamespace(returncode=0, stdout="requested_workers=24 effective_workers=2", stderr="")

    monkeypatch.setattr(benchmark.subprocess, "run", run)
    sample = benchmark.measure_cli_sample(24, strategy_module="strategy_library.validated.example", timeout=600)
    assert sample["effective_workers"] == [2]
    assert sample["phase"] == "fresh_process"
    assert calls[0][1]["env"]["STRATEGY_MODULE"] == "strategy_library.validated.example"
    assert calls[0][1]["timeout"] == 600
    monkeypatch.setattr(
        benchmark.subprocess, "run", lambda *args, **kwargs: SimpleNamespace(returncode=4, stdout="", stderr="failed")
    )
    assert "wall_sec" not in benchmark.measure_cli_sample(1, strategy_module=benchmark.DEFAULT_STRATEGY, timeout=300)
