# Engine V3 Benchmark Freeze Spec (2026-04-11)

## 1. 目的

本规范用于冻结 V3 的真实主战场 benchmark，避免继续用单票 smoke 或随意挑选的微基准代表未来架构目标。

任何 V3 的性能宣传、架构判断、替换讨论，都必须优先引用本规范下冻结的 workload。

## 2. 冻结原则

- workload 必须来自真实主战场，而不是只为展示性能而构造的最小 case
- 每个 workload 必须同时冻结“输入数据、参数、输出指标、验证指标”
- 必须同时记录 cold / warm、耗时、内存、结果摘要
- 必须可重复运行
- 必须能在同机口径下对比 V1 / V3 /（必要时）V2 validation bridge

## 3. 建议冻结的 workload 组

### W1 - A 股日频 TopN 中等规模研究负载

用途：
- 代表日常策略研究主路径

建议口径：
- 时间范围：近 2~3 年
- 股票池：中等规模可交易 A 股池
- 策略特征：TopN、候补、基础交易成本、基础可交易性约束
- 输出：收益、回撤、换手、候选数、TopN 稳定性

### W2 - A 股日频 TopN 大规模搜索负载

用途：
- 代表未来 V3 最核心的吞吐目标

建议口径：
- 时间范围：3~5 年
- 股票池：更大范围 A 股池
- 策略特征：多组参数/多组候选 score 批量评估
- 输出：候选吞吐、总耗时、峰值内存、结果一致性摘要

### W3 - 带 timing / board / 候补约束的复杂研究负载

用途：
- 防止 V3 只在“纯排序” case 上快，而在真实约束场景失真

建议口径：
- 时间范围：与 W1 相同或略短
- 特征：index timing / board timing / 候补 / 可交易性预检
- 输出：TopN 覆盖率、候补触发率、约束过滤率、结果偏差

### W4 - AI 候选批量筛选负载

用途：
- 对齐项目的真实 AI 工作流

建议口径：
- 任务：同一数据集上批量评估多份模板/IR 候选
- 输出：候选/秒、成功率、失败分类、前 N 名稳定性

## 4. 每个 workload 必须冻结的内容

### 4.1 输入

- workload 名称与版本
- 日期范围
- 股票池定义
- 数据快照路径
- 数据 schema 版本
- 数据 hash / manifest
- 参数配置

### 4.2 输出

- 总耗时（cold / warm）
- 峰值内存
- 候选吞吐
- 最终 summary 指标
- 必要的结果 hash / 摘要签名

### 4.3 语义校验

- 结果是否可重复
- 关键指标是否在容差内
- 与 V1 对照时的允许偏差说明
- 与 V2 validation bridge 对照时的允许偏差说明

## 5. 推荐指标

### 性能指标

- `elapsed_sec_cold`
- `elapsed_sec_warm`
- `peak_rss_mb`
- `bars_processed_per_sec`
- `candidate_evals_per_sec`
- `topn_days_per_sec`

### 语义指标

- `final_net_value`
- `max_drawdown`
- `turnover`
- `signal_days`
- `topn_fill_rate`
- `constraint_reject_rate`

### AI 工作流指标

- `candidate_count`
- `compile_success_rate`
- `research_success_rate`
- `validation_promoted_count`

## 6. 运行口径

- 同一台机器
- 同一 Python 主版本
- 明确记录 CPU / RAM / OS
- 每组 workload 至少区分 cold 与 warm
- warm 至少重复多次并记录 median
- 记录数据快照版本与代码 commit

## 7. 冻结输出物

Phase 0 至少需要：

- `benchmarks/specs/workloads.json`
- `benchmarks/specs/datasets.json`
- `benchmarks/reports/v1_baseline_<date>.json`
- `benchmarks/reports/environment_<date>.json`

## 8. 验收门槛

只有在以下条件满足后，才允许进入 V3 内核阶段：

- 至少 3 组真实 workload 被冻结
- 每组 workload 都有可重复运行命令
- 每组 workload 都有明确指标口径
- 至少 1 组 workload 已完成 V1 baseline 采样

## 9. 当前禁止事项

- 禁止用 `offline_smoke` 单独代表 V3 主战场
- 禁止只看单次运行结果决定架构方向
- 禁止在 benchmark 未冻结前大量实现 research kernel
