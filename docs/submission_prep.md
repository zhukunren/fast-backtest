# 投稿准备

本文档说明如何基于当前仓库生成“论文投稿证据包”，以及还需要补哪些实验材料。

## 快速命令

仅整理现有输出：

```powershell
python tools/build_submission_evidence.py
```

整理现有输出并附带自动检查记录：

```powershell
python tools/build_submission_evidence.py --run-checks
```

默认会在 `output/submission_package/<timestamp>/` 下生成以下文件：

- `submission_evidence.md`：Markdown 摘要，可直接作为论文附录初稿
- `readiness_summary.json`：结构化缺口汇总
- `run_meta_summary.csv`：全部 run_meta 扁平化表
- `latest_strategy_runs.csv`：每个策略最新一次运行
- `check_results.json`：自动检查结果（仅 `--run-checks` 时生成）

## 当前脚本能补齐什么

- 自动汇总 `output/run_meta/` 与 `output/library/*/run_meta/` 的实验元数据
- 识别每个策略最新一次运行，提取收益、回撤、胜率、交易次数、引擎、成本开关、Git 快照
- 读取 `output/multi_strategy/summary.csv` 生成批量策略结果预览
- 检查 benchmark 汇总、AI 迭代档案、perf_smoke 记录是否存在
- 可选运行 `pytest`、`offline_smoke`、跨引擎一致性、`perf_smoke` 并把结果落盘

## 论文章节映射

- 系统实现章节：
  使用 `run_meta_summary.csv`、`latest_strategy_runs.csv`
- 实证结果章节：
  使用 `latest_strategy_runs.csv`、`output/multi_strategy/summary.csv`
- 复现性/工程可信度章节：
  使用 `submission_evidence.md` 中的 Git、配置、自动检查摘要
- 附录：
  使用 `submission_evidence.md`、`check_results.json`

## 仍需人工补齐的高优先级项

脚本只能整理现有证据，不能替代真实实验设计。投稿前通常还要补：

- 文献综述与研究定位
- AI benchmark 正式结果
- 含交易成本的正式实证结果
- `slot` / `broker` 对照结果
- 干净提交下重跑的正式实验
- 样本内/样本外、稳健性、消融实验
- 统计检验与图表整理

## 建议顺序

1. 先运行 `python tools/build_submission_evidence.py --run-checks`
2. 按 `submission_evidence.md` 中的缺口逐项补实验
3. 补完后再次运行脚本，确认缺口数量下降
4. 再开始写论文正文和附录
