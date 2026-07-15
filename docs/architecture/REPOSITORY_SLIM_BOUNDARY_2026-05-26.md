# Repository Slim Boundary

本文档固定当前仓库瘦身边界。主项目目标是日线级 V1 回测小系统，性能优先于抽象。

## 当前结论

- 主项目只保留 V1 引擎和策略库运行链。
- V2 只允许存在于 `projects/engine_v2/`，作为独立项目维护；主项目不得 import、配置或调用 V2 文件。
- `ai/`、`research/`、`projects/factor_research/` 已从主仓库运行面删除。
- Web 子系统只保留策略库、策略详情和策略结果查看，不再承载生成式工作台或 V2 API。
- 活动文档只描述当前事实；历史计划不再作为当前架构入口。

## 保留范围

- `app/`：V1 会话编排、运行摘要、策略校验。
- `backtest/`：V1 批量回测、信号流水线、交易段、净值合并、broker 相关能力。
- `backtest/metrics/`：交易、权益曲线和指标计算。
- `backtest/reporting/`：诊断、benchmark、market state、artifact 写盘和成交账本投影。
- `core/`：无数据访问的基础模型、校验、协议、日志和轻量工具。
- `core/caching/`：进程内缓存与共享行情缓存实现。
- `runtime_lifecycle/`：固定函数清单驱动的显式进程 reset 边界，不提供动态注册表。
- `trading/`：交易规则和市场规则。
- `data/`：行情读取、panel、MySQL 和本地数据适配。
- `strategies/`：V1 策略运行时契约、loader、校验和模板。
- `strategy_library/`：V1 具体策略实现，按 `builtin/generated/custom/validated` 分层。
- `web/`：策略库。
- `tools/strategy_authoring/`：本地策略 authoring 安全校验 helper。
- `docs/`：当前入口、架构、验证和必要运行手册。

## 禁止回潮

- 不新增主项目对 `projects/engine_v2/` 的 import、配置项、API 路由或策略 loader 分支。
- 不恢复 `ai/`、`research/` 或 `projects/factor_research/`。
- 不新增泛化 facade / manager / plugin 层来包装单一调用点。
- 不把缓存职责重新散落到 `core/price_cache.py`、`data/shared_price_cache.py`、`core/runtime_cache.py` 这类平行入口。
- 不把历史计划文档重新列为当前架构入口。

## 稳定化边界

当前瘦身目标是边界清晰和维护成本下降，不继续按文件数硬砍。后续只针对明确痛点做局部重构，候选包括：

- `backtest/orchestration/`、`backtest/decisions/`、`backtest/engines/`、`backtest/result/`：保持当前静态装配和 schema-v2 合同，不恢复旧 runner/result facade。
- `backtest/engine_batch.py`：仅在批量调度测试覆盖充分时拆分调度、预加载和并发策略。

## 验证

结构边界或文档入口改动后至少运行：

```powershell
python -m pytest tests/test_documentation_contracts.py tests/test_import_boundaries.py -q
```

代码或架构改动后还要运行：

```powershell
python tests/test_offline_smoke.py
python tools/perf_smoke.py
python tools/hotpath_smoke.py
```

触及交易、合并、行情切片或策略排序时补充：

```powershell
python tools/check_topn_slice.py --date 2025-05-16 --top 10
```
