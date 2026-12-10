# M5 五日动量

复用因子库中的 [M5 源码](../../../../web/factor_library/m5/factor.py)和[配置](../../../../web/factor_library/m5/config.ini)。
该因子按过去五个交易日的收盘收益给 `300/301/688` 股票排序，评价期为 1、5、10、20 个交易日。
样本区间和股票清单由切片文件固定。示例使用 2025-03-24 至 2025-07-31 的本地行情，每个前缀各取尾号 `001` 至 `006` 的股票。

从仓库根目录运行。将 `$inputs` 指向存有行情切片 `panel.parquet` 和对应交易日历 `calendar.csv` 的目录。

```powershell
$inputs = 'output/factor_runs/m5_phase1_20261207/input'
$source = 'web/factor_library/m5/factor.py'
$config = 'web/factor_library/m5/config.ini'
$run = 'output/factor_runs/m5'
python -m projects.factor_research check --module $source --config $config
python -m projects.factor_research evaluate --module $source --config $config --panel "$inputs/panel.parquet" --calendar "$inputs/calendar.csv" --output $run
python -m projects.factor_research report $run --output "$run/report.json"
```

用 `python tools/codex_factor.py` 运行相同的三个子命令并指定另一个输出目录，即可对照旧入口。
自动化对照使用固定的合成行情，比较检查结果、运行合同、因果性、指标、报告和 Web 版本产物。

```powershell
python -m pytest tests/factors/test_codex_factor_runtime.py::test_factor_research_m5_matches_legacy_entry -q
```
