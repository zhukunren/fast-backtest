# 结构性技术债处置准则（2026-04-07）

本文件用于正式收口“剩余结构性技术债应该如何处理”这一问题。

它不是新的大重构路线图，也不替代当前生效计划：

- 当前执行约束仍以 `docs/architecture/MAINTAINABILITY_KEEP_DEFER_EXECUTION_PLAN_2026-04-03.md` 为准。
- 技术债真假审计与既有批次记录仍以 `docs/architecture/TECH_DEBT_REMEDIATION_PLAN_2026-04-04.md` 为准。
- 若讨论“替换窗口如何真正落地”，应进一步阅读 `docs/architecture/REPLACEMENT_WINDOW_IMPLEMENTATION_GUIDELINES_2026-04-07.md`。

本文件只回答一件事：

- 在“**不增加系统复杂度**”且“**默认性能余量紧张**”前提下，剩余结构性技术债应该按什么方法处理，哪些可以继续小步推进，哪些应冻结边界，哪些应显式延期，哪些必须等待替换窗口。

---

## 1. 适用范围

本文件面向以下类型的问题：

- 并发与多进程主链复杂度；
- 运行时全局状态与缓存；
- AI 单文件编排债；
- 数据源分叉与 fallback 入口；
- 历史兼容层与模板/验证耦合；
- 无法再通过“简单去重”解决的结构债。

不适用范围：

- 纯测试样板重复；
- 局部文档漂移；
- 单函数级别的低风险 helper 提炼；
- 明确的点状 bug 修复。

---

## 2. 总体原则

### 2.1 不把清债做成二次架构升级

剩余结构债的主要风险，不是“代码不够优雅”，而是很容易在清理过程中引入新的框架层、状态容器、生命周期管理和跨模块协议。

因此后续默认禁止：

- 新增 facade / manager / pipeline / container / plugin 层；
- 为了统一概念而把热路径重新包一层；
- 把单文件 orchestration 直接拆成多级跨文件编排；
- 引入长期常驻的后台清理机制或额外运行时代理对象。

### 2.2 先控制风险，再追求形状整齐

对于结构债，正确目标不是“彻底消灭”，而是按以下顺序处理：

1. 先冻结边界；
2. 再缩小误用面；
3. 最后只在收益仍然明显时做局部收口。

如果一条线已经进入“继续提炼只会增加跳转和认知成本”的阶段，应立即停线归档。

### 2.3 性能与回滚优先级高于形式统一

默认假设：

- 冷启动余量紧张；
- 单次回测时延敏感；
- 热路径额外分层有真实成本；
- Windows 冷启动抖动会放大小改动的 perf 不确定性。

因此所有结构债处理都必须满足：

- 改动可小步回滚；
- 验证命令可以稳定复现；
- `perf_smoke` 不得出现无法解释的持续回归；
- 触碰交易/净值/信号语义时必须保留固定切片核验。

---

## 3. 四类处置方式

## 3.1 A 类：继续单文件内小步收口

适用条件：

- 仍存在清晰、彼此独立、可命名的 orchestration 片段；
- 收口后不会新增系统层级；
- 代码仍保持在同一文件内；
- 有 focused tests 可以冻结边界。

处理方式：

- 把内联编排片段提炼为私有 helper；
- 保持主流程变成“薄 orchestration + 私有 helper”；
- 不改变原有成功/失败/写盘/日志语义。

当前代表对象：

- `ai/iteration_engine.py`

停止信号：

- 开始需要把 helper 提到新模块才能继续；
- 开始引入新的 runtime/service/model 层；
- 开始修改候选生成、回测、质量门槛、成功落盘的行为分工。

## 3.2 B 类：边界冻结，不追求去全局化

适用条件：

- 问题本质是全局状态、共享缓存、fallback 或兼容分支；
- 当前实现虽然不理想，但已被主流程依赖；
- 重构成“更纯粹的架构”会显著增加复杂度。

处理方式：

- 补 reset / clear 入口；
- 补误用守卫；
- 补 targeted tests；
- 补边界文档；
- 严禁继续扩散新的调用方。

当前代表对象：

- `config/app_config.py`
- `core/reset_registry.py`
- `core/market_timing.py`
- `backtest/signal/board_cache.py`
- `web/library.py`
- `backtest/engine_batch.py`
- `backtest/engine_batch_worker.py`

处置目标：

- 不是“让全局状态消失”；
- 而是“让全局状态继续存在但可控、可 reset、可测试、不可继续蔓延”。

## 3.3 C 类：明确停线，保留在 backlog

适用条件：

- 一条主线已经完成最有价值的一轮收口；
- 再往下做开始逼近过度设计；
- 当前收益明显低于新增复杂度与 perf 风险。

处理方式：

- 在执行计划中明确写出停线结论；
- 记录已完成范围、延期范围、停线原因；
- 不再继续以“低风险清债”名义推进这条线。

当前代表对象：

- `backtest/allocation/allocator.py`
- `backtest/netvalue/positions.py`
- `backtest/signal/processor.py`
- `strategies/strategy_loader.py`

这类对象后续只接受两种触发条件：

- 发现具体 bug；
- 出现新的、可证明收益的局部重复边界。

若没有这两类触发，不重开。

## 3.4 D 类：等待替换窗口，不做渐进清理

适用条件：

- 债务已经不是工程整理问题，而是产品语义、运行模式或历史兼容负担；
- 渐进清理无法真正降低复杂度，只会让过渡状态更长；
- 正确解法需要“替换”，而不是“继续修边”。

处理方式：

- 只保留计划与前置研究；
- 不在当前主线中动手重构；
- 等业务/产品/模式边界允许时，按独立替换项目推进。

实施方式补充：

- “替换窗口”不是一句口号，而是需要 V1 baseline、V2 独立孵化、薄 adapter、shadow run、差异归因与单开关回滚共同成立的机制；
- 正式落地方式见 `docs/architecture/REPLACEMENT_WINDOW_IMPLEMENTATION_GUIDELINES_2026-04-07.md`。

当前代表对象：

- `legacy/slot/broker` 三引擎并存
- 策略模板版本协商
- AI 生成链与行为级验证边界重整
- `backtest/portfolio_runner.py` 的大 orchestration 形态
- diagnostics / AI run 目录自动清理机制

---

## 4. 当前建议处理顺序

### 4.1 第一优先级：继续 `ai/iteration_engine.py`，但只做少量后续批次

原因：

- 仍有单文件内、彼此独立、可测试的编排片段可收口；
- 收益主要体现在降低未来修改候选执行链时的阅读成本；
- 目前仍能在不新增层级的前提下推进。

允许动作：

- 继续收口候选执行链中的局部边界；
- 继续冻结失败/成功收尾、日志与 artifact 边界；
- 继续补 focused tests 与文档。

停止条件：

- 一旦需要跨文件拆 `IterationEngine`；
- 一旦需要新建 AI orchestration 层；
- 一旦开始修改生成/回测/质量门槛分工。

### 4.2 第二优先级：并发与 worker 主链只在出现明确触发条件时重开

对象：

- `backtest/engine_batch.py`
- `backtest/engine_batch_worker.py`

重开门槛：

- 真实 bug；
- 并发 fallback 难以定位的问题；
- worker runtime 状态切换错误；
- 共享缓存复用或错误恢复出现明确故障。

没有这些证据时，不主动做结构重排。

若重开，本线采用替换窗口，不继续在现有主函数里堆叠 helper。硬约束：

- 保留 `auto` / `serial` / `loky` / `threading` 四种 batch 运行形态。
- 保留 `legacy` / `slot` / `slot_broker` / `broker` 四种组合引擎入口与语义。
- 2026-05-04 已将 `BatchPlan` / `BatchBackendPolicy` 接入主 runner，以 `BatchWorkerRuntime` 收口 worker 内部状态，并冻结 batch price cache 的 `slice_df()` adapter 契约。
- 结果聚合、交易语义、净值语义和 skip diagnostics 不随调度重写一起改变。

### 4.3 第三优先级：全局缓存与 fallback 面继续以测试/文档围栏管理

对象：

- `config/app_config.py`
- `core/reset_registry.py`
- `core/market_timing.py`
- `backtest/signal/board_cache.py`
- `web/library.py`

处理方式：

- 继续靠 reset、guard、doc 和 targeted tests 约束；
- 不启动“统一缓存框架”或“统一状态容器”项目。

### 4.4 第四优先级：数据源分叉债只做入口边界收口

对象：

- `data/local_source.py`
- `data/market_data.py`
- `data/mysql_support.py`

处理方式：

- 继续收口 query/build/fallback/error/normalize 的边界 helper；
- 不引入 repository / adapter / provider 层；
- 不为了表面统一而增加跳转与依赖链。

### 4.5 长期 backlog：领域级大债等待替换窗口

对象：

- `legacy/slot/broker`
- 模板版本化与生成协议
- 行为级策略验证链重整
- 大范围运行模式统一

当前策略：

- 只保留计划；
- 不以“当前清债批次”方式推进；
- 等替换窗口成熟后独立立项。

---

## 5. 不该做的事

以下动作当前一律视为不合格清债方向：

- 把所有全局 cache 改成统一缓存框架；
- 把 MySQL / local source / trade calendar 统一到新的 repository 层；
- 把 AI client 抽成完整 provider SDK 层；
- 把 allocator / netvalue / signal 深拆成更多子模块；
- 给 diagnostics 增加后台自动清理线程或常驻机制；
- 以“统一命名”或“统一抽象”为由大范围迁移热路径模块。

原因一致：

- 复杂度上升明显；
- 运行时收益不确定；
- 性能余量不足以支撑大范围试错。

---

## 6. 重开结构债的立项门槛

任何已经延期或停线的结构债，如果要重新开启，必须先补一页以内的 mini proposal，至少回答：

1. 当前真实痛点是什么，证据是什么？
2. 为什么现有“单文件内 helper 收口 + guard + doc + test”已经不够？
3. 新抽象层会新增哪些复杂度？
4. 对冷启动、单次回测、热路径会有什么影响？
5. 回滚路径与最小验证命令是什么？

没有这五项，不立项。

---

## 7. 验证要求

### 7.1 默认验证

```powershell
python tests/test_offline_smoke.py
python tools/perf_smoke.py
```

### 7.2 触碰交易/净值/信号语义时追加

```powershell
python tools/check_topn_slice.py --date 2025-05-16 --top 10
```

### 7.3 仅文档与边界说明变更

```powershell
python -m pytest tests/test_documentation_contracts.py -q
```

---

## 8. 当前执行结论

- 当前最值得继续推进的结构债，只剩 `ai/iteration_engine.py` 这一条还能以“单文件内小批次收口”方式继续前进。
- `strategy_loader` 已停线归档；后续不再沿 loader 扩职责。
- `allocator`、`netvalue/positions`、`signal/processor` 已到合适停止点；除非出现具体 bug 或新的明确收益点，否则不重开。
- 并发主链、全局缓存、数据源分叉这几类问题，后续只在“有明确触发条件”时开新线。
- 更大的领域级债，继续保留在计划里，等待替换窗口，而不是伪装成低风险清债继续推进。
