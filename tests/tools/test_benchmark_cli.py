"""CLI benchmark evidence must distinguish requested and observed workers."""

from __future__ import annotations

import json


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


def test_generic_benchmark_accepts_the_retired_fixed_strategy_preset(monkeypatch, tmp_path):
    from tools import benchmark_parallel as benchmark

    seen = {}

    def measure(threads, *, strategy_module, timeout):
        seen.update(threads=threads, strategy_module=strategy_module, timeout=timeout)
        return [
            {"kernel_threads": n, "median_time_s": seconds, "times": [seconds], "samples": []}
            for n, seconds in ((1, 4.0), (24, 2.0))
        ]

    monkeypatch.setattr(benchmark, "measure_thread_configs", measure)
    output = tmp_path / "benchmark.json"
    owner = "strategy_library.validated.codex_2021_now_star_chinext_3x2"
    assert (
        benchmark.main(
            ["--threads", "1", "24", "--strategy-module", owner, "--timeout", "600", "--json-out", str(output)]
        )
        == 0
    )
    assert seen == {"threads": [1, 24], "strategy_module": owner, "timeout": 600}
    result = json.loads(output.read_text(encoding="utf-8"))
    assert result["strategy_module"] == owner
    assert result["best_config"]["speedup"] == 2.0
