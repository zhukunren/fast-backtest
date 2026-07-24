# Public Benchmark

`tools/benchmark_public_api.py` records a deterministic local benchmark for the
public `jshs` API.

Run:

```powershell
python tools\benchmark_public_api.py --runs 10 --warmups 2 --repeat-factor 20 --json-out output\public_benchmark.json
```

The benchmark uses synthetic sample OHLCV data from `examples/sample_data`,
expands it deterministically, runs a simple momentum strategy through
`Backtest(strategy, data, broker).run()`, and writes JSON with:

- input row, symbol, and date counts
- warmup and measured run counts
- timing samples and median seconds
- rows per second for the local run
- result metrics from the final run
- Python, platform, `jshs`, `numpy`, and `pandas` versions

This is a reproducibility tool, not a cross-framework performance claim.
Compare results only when the machine, Python version, dependency versions, and
command arguments are recorded together.
