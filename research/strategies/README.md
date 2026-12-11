# 策略草稿与实验

本目录直接保存正在迭代的草稿。默认批量发现只取产品库和这里的活动文件。已归组的源码仍可按原模块名检查、编译和回测。发布配置由产品策略库维护。

| 实验 | 内容 |
| --- | --- |
| `m26/`、`w26d02/` | 两轮市场形态与量价研究 |
| `goal_2024_3x3/` | 固定账户设置的 seed 系列 |
| `distinct22/`、`distinct89/`、`reentry22/` | 独立信号与重新入场研究 |
| `fresh_20261028/`、`fresh_20261029/`、`prospective_20260814/` | 以原研究日期区分的候选 |
| `benchmarks/`、`paper_2021_2025/`、`wp45/` | 基准、论文与历史验收策略 |
| `web_sessions/` | 历史 Web 会话草稿 |

其他具名实验直接按目录浏览。模块名在各实验之间应当唯一，产品同名源码优先。新建独立实验可在 scaffold 中指定 `--output research/strategies/<实验>/<名称>.py`。

```powershell
python tools/codex_strategy.py compile --module strategy_library.generated.benchmark_a_share_dual_ma_5_20_20261117
python tools/multi_strategy_backtest.py --dir research/strategies/benchmarks
python tools/syntax_check.py research
```

显式使用 `--dir research/strategies` 可选择全部研究策略。严格独立性检查仍对照历史实验。批量装配源码按实验放在[Strategy Lab 负载目录](../strategy_lab/workloads/)。

`full_quality_gate` 的 `ci` 和 `full` 模式会把历史实验纳入策略面板合同测试。本地运行 `python -m pytest tests/strategies/test_strategy_panel_contract_inventory.py --include-research-experiments` 可以复核相同范围。
