# Project 9-Score Readiness

**更新日期**: 2026-07-14

9 分目标不是继续扩大系统，而是把主项目收敛成清晰、快、可验证的小系统。

## 已完成的关键边界

- 主项目只保留 V1 引擎。
- V2 只在 `projects/engine_v2/` 独立维护，不侵入主项目配置、CLI、Web 或策略 loader。
- 研究实验目录已从主项目移除。
- Web 子系统收缩为策略库。
- `core/` 不再承载市场规则、状态机、根级缓存兼容入口或 reset registry。
- 缓存实现集中在 `core.caching`，生命周期显式。
- 进程级 reset 集中在 `runtime_lifecycle`，只用于遗留状态和测试隔离。
- 交易状态机位于 `backtest.trade_state_machine`。
- 市场规则和策略 guardrails 位于 `trading/`。
- session 配置使用 `ContextVar` 隔离，遗留全局 reset 由进程锁串行化。
- `app -> integrations` 反向依赖已删除，实验记录实现归属 `core.experiment_registry`。
- V2 仅支持 standalone `v2`；旧 V1 shadow suite 已归档为非测试文本。V3 同样保持独立。
- CI 依赖由 `constraints-ci.txt` 固定，主门禁运行完整 V1，V2/V3 使用独立 job。
- 受维护源码 Ruff 为零；大小和复杂度审计均为零例外预算。

## 当前验收矩阵

```powershell
python -m pytest -q
python -m ruff check app backtest config core data integrations runtime_lifecycle src strategies strategy_library tests tests_support tools trading web
python -m mypy src/jshs
python tools/audit_maintainability.py
python tools/audit_complexity.py
python tools/perf_smoke.py
python tools/hotpath_smoke.py
python tools/full_quality_gate.py --profile ci

cd projects/engine_v2
python -m pytest -q --basetemp=D:\tmp\engine_v2_final
cd ..\engine_v3
python -m pytest -q --basetemp=D:\tmp\engine_v3_final
```

9 分验收以这组命令的实际结果为准，不以文档声明替代。离线门禁通过表示工程结构、可复现性和回归证据达到目标，不等同于真实资金生产认证。

## 2026-07-14 实测证据与评分

本轮按工程质量口径评为 **9.4/10**：

| 维度 | 得分 | 证据 |
| --- | ---: | --- |
| 架构边界 | 1.8/2.0 | V1 主链单一；V2/V3、public package、integrations 均有单向边界测试 |
| 正确性与回归 | 2.0/2.0 | 本轮 V1 `1289 passed`；V2 `407 passed`；V3 `57 passed` |
| 可复现性 | 1.8/2.0 | session ContextVar、策略参数快照、源码/协议/配置/数据/Git identity、`constraints-ci.txt` |
| 可维护性 | 2.0/2.0 | active Ruff/Mypy 清零；超大文件为 0；复杂度 30 以上热点为 0；两类预算表均为空 |
| 交付与性能 | 1.8/2.0 | CI/full gate、wheel/sdist、installed-wheel smoke、前端 build、perf/hotpath 全通过 |

最终结构化门禁报告：`output/tools/full_quality_gate/final_20260714.json`，状态为 `completed`。关键结果：

- perf comparison median `0.039s`，baseline `0.054s`，20% 容忍度内通过。
- hotpath：price slice、shared slice、normalize、Parquet L2 roundtrip 均在 50% 容忍度内。
- 前端 `vue-tsc -b && vite build` 成功；ECharts vendor chunk 为 611 KB（gzip 200 KB），保留为非阻断优化项。
- `jshs-0.1.0a0` wheel/sdist 内容检查和 installed-wheel 三示例 smoke 通过。

该评分是仓库工程成熟度评分，不评价具体策略收益有效性，也不替代 self-hosted 真实数据长窗口和生产资金风控认证。

## 性能预算

- 每次代码或架构修改必须跑 `python tools/perf_smoke.py`。
- 触及缓存、状态机、行情切片、panel、批量调度、净值、Web 导出时追加 `python tools/hotpath_smoke.py`。
- 长窗口真实回测应使用 `tools/profile_backtest.py` 和 `tools/performance_budget.py` 留结构化证据。

## 剩余风险

- 历史文档和 archive 仍可能保留旧术语；active 文档不再引用它们作为当前事实。
- 真实数据长窗口验收由 `.github/workflows/nightly-long-window.yml` 在带有
  固定数据快照的 self-hosted runner 上执行；该任务不替代 PR 的离线 smoke。
- `projects/engine_v2/` 后续迁出仓库前，应继续保持不引用主项目包。
- 同一进程内的 V1 session 因遗留 reset 语义保持串行；需要并行吞吐时使用多进程 worker。
- 活动源码当前没有大小或复杂度例外；任何新增超限都会直接使审计失败。
- 夜间真实数据门禁依赖 self-hosted runner 和固定数据快照，不能由本地离线 fixture 代替。
