# 急速回测系统补充重构路线图 (P1-P3，基于当前仓库现状)

本文档是对 `docs/architecture/CURRENT_ARCHITECTURE.md` 与
`docs/architecture/REFACTOR_ROADMAP_2026-03-20.md` 的补充说明，
聚焦当前仍值得继续收口的 3 个工程点：

1. `allocator.py` 热路径可读性与约束复用
2. 组合阶段显式结果对象继续替代旧缓存回读路径
3. `legacy/slot/broker` 的执行适配层进一步收口

本文件不是“大重写计划”，也不是当前架构总览。若与当前实现冲突，以
`CURRENT_ARCHITECTURE.md` 为准。

---

## 0. 当前基线与非目标

### 0.1 当前已完成的基础能力

以下内容已在仓库中落地，不应在后续计划中重复当成“待引入”：

- `BacktestContext` 已显式携带 `cfg/spec/execution_policy/risk_cfg/runtime_cache/strategy/logger/run_id`
- `RuntimeCache` 已是依赖注入对象，而不是模块级全局单例
- `PortfolioStageResult` / `PortfolioArtifacts` / `BrokerPortfolioResult` 已作为主链结果契约
- `portfolio_signals.py` 已统一 allocator / broker 的组合信号预处理口径
- `strategies/catalog/` 与 `research/` 的生产/研究边界已经基本建立

### 0.2 本轮非目标

- 不重建一套新的 `pipeline_io.py` 或平行数据容器体系
- 不把 `legacy/slot` 与 `broker` 强行改造成完全相同的底层撮合语义
- 不把研究脚本重新塞回 `strategies/` 生产目录
- 不为“未来可能的插件生态”引入过度抽象

### 0.3 实施原则

- 增量重构，优先收口真实痛点，不做目录大搬迁
- 热路径优先保证可读性与确定性，其次才是抽象完整性
- 新代码优先消费显式返回对象；`RuntimeCache` 只保留执行期价格缓存与输出清理职责
- 所有涉及 rolling / `shift()` 的处理继续保证先按 `trade_date` 排序

---

## P1: allocator 热路径收口与约束复用

状态：`已完成 (当前范围，2026-04-01)`

### 1.1 目标

`backtest/allocation/allocator.py` 仍然是当前最复杂的热路径模块之一。
本阶段目标不是把它做成“通用插件框架”，而是：

- 降低主循环复杂度
- 避免 broker / precheck / allocator 在可成交性判断上继续分叉
- 保持 `legacy/slot` 的现有语义与性能

### 1.2 当前剩余问题

当前仓库里已经存在 `backtest/constraints.py`，其中包含：

- `BaseTradeConstraint`
- `DiversifyConstraint`
- `HardRuleConstraint`
- `is_tradable()`

allocator 已切到约束 fast path，但主循环仍有进一步收口空间，典型表现为：

- 候选选择、segment 边界计算、状态更新仍混在同一层 while/if 分支中
- `group_cap`、`deferred_signals`、槽位顺序控制与主循环深度耦合
- 热路径虽然已复用约束对象，但仍有部分局部重复片段可继续下沉为私有 helper

### 1.3 重构动作

1. 复用并扩展现有 `backtest/constraints.py`
   - 不再新建平行的 `BaseConstraint` 体系
   - 以现有 `HardRuleConstraint` / `DiversifyConstraint` 为基础继续收口
   - 若 allocator 需要极致热路径，优先扩展 `check_meta()` 一类的 fast path，而不是恢复通用对象层层分发

2. 把 allocator 内部逻辑拆成稳定私有辅助函数
   - 槽位处理顺序
   - 递延候选与 relax/strict 回补
   - 分组计数更新
   - segment 写入与空槽位续接

3. 主循环只保留少量可读步骤
   - 读取当日信号与槽位
   - 选择候选
   - 执行约束检查
   - 写入交易段并更新状态

4. 若使用约束列表，必须在循环外完成构建
   - 约束对象/回调在日循环外初始化
   - 热路径内只做局部变量调用，不引入深层 middleware 栈

### 1.4 验收标准

- `legacy/slot` 的交易段结果在语义不变前提下保持一致
- 不引入可观测性能退化
- allocator 新增/保留的回归至少覆盖：
  - `tests/test_trading_allocator_basic.py`
  - `tests/test_allocator_empty_reentry_mode.py`
  - `tests/test_allocator_slot_assignment_mode.py`
  - `tests/test_allocator_group_cap.py`
  - `tests/test_window_end_next_open.py`
  - `tests/test_slot_cash_regressions.py`
- 修改交易/分配逻辑时，追加：

```powershell
python tools/check_topn_slice.py --date 2025-05-16 --top 10
python tests/test_offline_smoke.py
```

### 1.5 本轮已完成

- allocator 的 group-cap 热路径已改为直接复用 `DiversifyConstraint.check_group()`，不再为每个候选构造临时 `current_state` 字典
- allocator 的可成交性判断继续复用 `HardRuleConstraint.check_meta()`，并在热路径内通过局部绑定减少属性查找
- 空槽位续接行写入已提取为私有 helper，减少主循环重复片段
- 修复了 `group_cap` 在 `strict/relax` 路径中的分支错误，恢复现有测试期望的同日分散语义

### 1.6 本轮验证

已执行：

```powershell
python -m pytest -q tests/test_allocator_group_cap.py tests/test_allocator_slot_assignment_mode.py tests/test_allocator_empty_reentry_mode.py tests/test_window_end_next_open.py
python -m pytest -q tests/test_end_to_end_consistency.py tests/test_net_value_merge.py tests/test_slot_cash_regressions.py
python tests/test_offline_smoke.py
```

结果：

- allocator/window 相关回归：`20 passed`
- 端到端/净值/槽位现金相关回归：`12 passed`
- 离线 smoke：`[OK] offline smoke passed`

### 1.7 可选后续优化

- 若后续继续优化 allocator，可优先压平“候选选择 -> segment 边界计算 -> 写入状态”的局部重复逻辑
- 保持前提不变：不为了抽象完整性破坏热路径性能

---

## P2: 显式结果对象优先，继续弱化旧缓存回读职责

状态：`已完成 (当前范围，2026-04-01)`

### 2.1 目标

当前系统已经完成“显式上下文 + 结构化结果对象”的第一阶段改造。
本阶段目标不是“废弃全局单例”，而是继续把主链和调用方从
旧缓存回读路径中解耦。

### 2.2 当前基线

当前已具备的显式契约包括：

- `PreparedPortfolioSignals`
- `PortfolioStageResult`
- `PortfolioArtifacts`
- `BrokerPortfolioResult`
- legacy/slot 的结构化 merge result

这意味着后续新增代码应优先沿这些对象传递数据，而不是再引入一套新的
`MarketDataBundle` / `SignalBundle` / `TradeBundle` 平行模型。

### 2.3 重构动作

1. 新代码优先走显式返回对象
   - `portfolio_runner`、诊断、Web 导出、AI 执行器继续优先消费阶段/运行结果对象
   - `RuntimeCache` 仅保留执行期价格缓存与输出清理职责

2. 避免重新扩大函数入参与对象层级
   - 不恢复 `ctx` 黑箱式隐式读写
   - 也不把每个 DataFrame 都再包一层抽象类
   - 只在确有收益时引入小而明确的结果对象

3. 对热路径阶段补齐“可脱离 app 层”测试
   - 允许直接构造 `cfg/spec/execution_policy/risk_cfg/runtime_cache`
   - 直接驱动 signal -> allocation -> merge / broker
   - 不要求启动完整 CLI / Web 会话层

4. 不再恢复 `core/pipeline_io.py`
   - 当前方向是直接使用显式 `cfg.run.fast_pipeline` 与结构化结果对象
   - 不为“内存/文件双模式”重新加一层历史 facade

### 2.4 验收标准

- 新增逻辑默认通过显式结果对象传递，不新增对旧缓存回读路径的主路径反查依赖
- 关键调用方继续可在不启动 `app` 的情况下完成单测
- 至少覆盖：
  - `tests/test_net_value_merge.py`
  - `tests/test_end_to_end_consistency.py`
  - `tests/test_application_diagnostics.py`
  - `tests/test_backtest_diagnostics.py`
  - `tests/test_backtest_executor_diagnostics.py`
  - `tests/test_web_exporter.py`

### 2.5 本轮已完成

- broker 阶段结果已直接通过 `PortfolioStageResult` 向下游传递，不再为主路径结果拼装额外缓存镜像字段
- assess 主路径在追加 TopN 交易段统计时已优先消费 `artifacts.topn_trade_segments_summary_df`，不再回头读取旧缓存镜像
- assess 结果已直接通过 `PortfolioRunResult.data` 对外暴露，不再把同一份 summary 作为主路径结果额外回写缓存镜像
- `RuntimeCache` 继续保留为执行期价格缓存与输出清理容器，不再承担主路径结果交换职责

---

## P3: 执行适配层收口，而非强行统一引擎语义

状态：`已完成 (当前范围，2026-04-01)`

### 3.1 目标

当前 `portfolio_runner` 已统一组合阶段入口，但内部仍要区分：

- `legacy/slot`: `build_trade_segments()` + `merge_net_value_result_from_trading_dfs()`
- `broker`: `run_broker_portfolio()`

本阶段目标是继续统一“调用协议”和“阶段返回结构”，而不是把三条执行路径
压成同一种底层引擎。

### 3.2 当前边界

当前配置入口已经稳定为：

```ini
[portfolio]
engine = legacy | slot | broker
```

因此本阶段不再新增重复概念，如 `execution_engine`。

### 3.3 重构动作

1. 如有需要，引入轻量执行适配层
   - 适配层统一输入：`topn_df + trade_days + ctx`
   - 统一输出：`PortfolioStageResult`
   - 可考虑命名为：
     - `VectorizedPortfolioAdapter`（legacy/slot）
     - `BrokerPortfolioAdapter`（broker）

2. 保持引擎语义差异显式存在
   - `legacy` 与 `slot` 仍属于向量化/段式组合路径
   - `broker` 仍保留现金账户、订单、成交、滑点与成本语义
   - 不要求两条路径的成交细节完全一致

3. 统一的是阶段结果，不是成本模型
   - 上层 runner / diagnostics / exporter 只依赖 `PortfolioStageResult` 与 `PortfolioArtifacts`
   - 不再要求 broker 与 legacy 输出“完全相同的执行细节”

### 3.4 验收标准

- `portfolio_runner` 的引擎分支只负责选择适配器，不承担结果拼装细节
- `PortfolioStageResult` 保持为 curve / assess / diagnostics / exporter 的统一交换格式
- 至少覆盖：
  - `tests/test_end_to_end_consistency.py`
  - `tests/test_assess_broker_mode.py`
  - `tests/test_broker_edge_regressions.py`
  - `tests/test_broker_same_day_rebuy.py`
  - `tests/test_broker_weighting_merge.py`
  - `tests/test_window_end_next_open.py`

### 3.5 本轮已完成

- `portfolio_runner` 内已引入轻量私有适配层：
  - `_VectorizedStageAdapter`
  - `_BrokerStageAdapter`
- `PortfolioStageRunner` 现在只负责按 `[portfolio].engine` 选择适配器，不再在同一方法内混写 broker / legacy/slot 的阶段编排细节
- 适配层仍然复用现有 `build_trade_segments()`、`merge_net_value_result_from_trading_dfs()`、`run_broker_portfolio()`，没有新增一套平行执行框架
- 当前实现选择“私有轻量适配类”而不是独立大抽象层，以保持 patch 兼容性、测试稳定性与热路径可控性

---

## 4. 目录与边界说明

以下内容在当前仓库里已经有明确方向，后续不建议逆向回退：

- `strategies/` 的正式策略实现继续收口到 `strategies/catalog/`
- 研究脚本继续收口到 `research/`，不新增 `strategies/research/`
- `core/` 继续承载真正跨域复用的通用逻辑，不新增 `strategies/core/` 平行基础层

`tools/` 的进一步分类可以做，但应作为低风险整理项，按需增量推进：

- 新的研究脚本优先放到 `research/`
- `tools/` 保留主程序运维、验证、基线、导图等公共入口
- 若未来再拆 `tools/ops/`、`tools/benchmarks/`，应先以 import 稳定性和调用频率为依据

---

## 5. 推荐执行顺序

本轮执行顺序如下：

1. 先做 P1：allocator 热路径与约束复用
2. 再做 P3：将引擎分支收口到轻量适配层
3. 最后做 P2：继续压缩主路径对旧缓存回读路径的依赖

原因：

- P1 解决当前最难维护的业务热路径
- P3 先收口阶段编排边界，再做 P2 的结果传递清理更稳
- P2 放在最后处理，可以避免在过渡期间出现重复回写

---

## 6. 回归命令基线

每一小步重构后至少执行：

```powershell
python tests/test_offline_smoke.py
python -m pytest tests/test_end_to_end_consistency.py -q
```

若修改交易/合并/执行逻辑，追加：

```powershell
python tools/check_topn_slice.py --date 2025-05-16 --top 10
python -m pytest tests/test_net_value_merge.py tests/test_slot_cash_regressions.py tests/test_assess_broker_mode.py tests/test_broker_edge_regressions.py tests/test_window_end_next_open.py -q
```

如需全量冒烟，执行：

```powershell
python tools/ci_smoke.py
```

本轮实际已执行的核心回归：

```powershell
python -m pytest -q tests/test_allocator_group_cap.py tests/test_allocator_slot_assignment_mode.py tests/test_allocator_empty_reentry_mode.py tests/test_window_end_next_open.py tests/test_run_modes.py tests/test_assess_broker_mode.py tests/test_end_to_end_consistency.py tests/test_net_value_merge.py tests/test_slot_cash_regressions.py tests/test_broker_edge_regressions.py tests/test_web_exporter.py tests/test_backtest_executor_diagnostics.py tests/test_application_assess_summary.py tests/test_application_diagnostics.py
python tests/test_offline_smoke.py
```

结果：

- 组合/分配/assess/broker/exporter/diagnostics 相关回归：`69 passed`
- 离线 smoke：`[OK] offline smoke passed`

补充验证（`2026-04-01`）：

```powershell
python -m pytest -q
python tests/test_offline_smoke.py
python tools/check_topn_slice.py --date 2025-05-16 --top 10
```

结果：

- 全量测试：`260 passed`
- 离线 smoke：`[OK] offline smoke passed`
- `check_topn_slice`：已通过（当前工具会优先按 `paths.signal_data` 自动解析 `merged_signals.csv`，兼容当前仓库的 `output/pipeline/signal_data/` 路径）

---

## 7. 文档同步要求

本文件更新时，同步检查：

- `docs/README.md` 索引与说明
- `docs/architecture/CURRENT_ARCHITECTURE.md` 是否仍与现状一致
- `README.md` 中的配置/运行说明是否受影响

若未来本文件再次与主路线图重复，应优先收敛到
`REFACTOR_ROADMAP_2026-03-20.md`，避免并行维护两份“总路线图”。

---

## 8. 结论

截至 `2026-04-01`，本文档定义的当前范围重构已完成。

已完成的重点包括：

- allocator 热路径复用现有约束 fast path，并修复 group-cap 分支问题
- 组合阶段切到轻量执行适配层
- 主路径继续优先消费 `PortfolioStageResult` / `PortfolioArtifacts` / `PortfolioRunResult`

后续若继续重构，应视为新的低优先级优化批次，而不是本轮未完成事项。
