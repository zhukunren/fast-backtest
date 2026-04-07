# 替换窗口实施准则（2026-04-07）

本文件用于正式回答一个问题：

- 当结构性技术债已经不适合继续以“小步清债”推进时，应该怎样实现“替换窗口”，让新内核可以成熟、对照、灰度、回滚，而不是硬切主链。

它不是当前生效主计划，也不替代现有文档：

- 当前执行约束仍以 `docs/architecture/MAINTAINABILITY_KEEP_DEFER_EXECUTION_PLAN_2026-04-03.md` 为准。
- 结构债总体处置分类仍以 `docs/architecture/STRUCTURAL_TECH_DEBT_HANDLING_GUIDELINES_2026-04-07.md` 为准。
- V2 终局目标以 `projects/engine_v2/docs/ENGINE_V2_REPLACEMENT_PLAN_2026-04-05.md` 为准。
- V2 独立孵化进度以 `projects/engine_v2/docs/ENGINE_V2_STANDALONE_PROJECT_PLAN_2026-04-05.md` 为准。
- V1/V2 差异归因与 baseline 对照以 `projects/engine_v2/docs/ENGINE_V2_V1_BASELINE_DIFF_2026-04-05.md` 为准。

本文件只定义：

- 什么叫“替换窗口”；
- 替换窗口的最小实现机制；
- 在当前仓库中应怎样分阶段打开、验证、灰度和回滚。

---

## 1. 定义

“替换窗口”不是一个发布日期，也不是一个配置开关。

在本项目里，替换窗口是同时满足以下条件的一段机制化过渡期：

1. V1 主链继续稳定提供正式结果；
2. V2 作为独立实现持续成熟；
3. 同一输入能够被 V1 与 V2 并行消费；
4. 差异可以被记录、解释、归类；
5. 任一入口都能单开关回退到 V1。

如果缺少其中任何一项，都不算真正进入替换窗口，只能算“实验分支仍在开发”。

---

## 2. 为什么必须用替换窗口

对当前仓库而言，以下结构债已经不适合继续用“薄 orchestration + helper 收口”处理：

- `legacy / slot / broker` 三引擎并存；
- `backtest/portfolio_runner.py` 的历史主编排形态；
- 以 `signal -> allocation -> netvalue` 为中心的旧事实链；
- AI / Web / app 仍然依赖 V1 结果与 artifact 形状。

这些问题的真正解法是“替换”而不是“继续修边”。

但如果直接切换默认引擎，会立即遇到四类风险：

1. **语义风险**
   - V2 还可能存在 broker/accounting 语义未硬化的区域；
   - 直接切换会把“不成熟”误包装成“新标准”。

2. **诊断风险**
   - 如果没有并行对照，就无法判断差异是 bug、预期升级还是暂未覆盖。

3. **运维风险**
   - 没有单开关回滚时，任何线上/批跑异常都可能变成代码回滚事件。

4. **认知风险**
   - 如果 V2 太早混入主项目入口，团队会误以为“已经可替换”，从而削弱对 baseline 和差异归因的纪律。

因此必须用替换窗口把“开发完成”和“默认切换”之间隔开。

---

## 3. 替换窗口的核心原则

### 3.1 V1 先冻结，再谈替换

没有稳定 V1 baseline，就没有可比较的参照物。

因此替换窗口开启前，必须先冻结：

- offline smoke；
- 固定切片；
- 关键 broker/cash 语义；
- AI/Web 最小入口输出。

### 3.2 V2 必须先独立成熟，不混入主运行时

V2 当前应继续作为独立子项目推进：

- 项目根：`projects/engine_v2/`
- 不把 V2 runtime 混入 `app/ / backtest/ / web/ / ai/` 主链
- 先补 execution / accounting / broker-like cash semantics

这是为了避免把“还在试验的内核”错误宣传成“已经可以接主入口的主链”。

### 3.3 adapter 必须薄，只做翻译

替换窗口期间允许引入 adapter，但 adapter 只能做协议翻译，不得承担领域语义。

允许的 adapter：

- 把主项目入口请求翻译成 V2 `EngineRequest`
- 把 legacy `trade_function(df)` 桥接为 V2 intent
- 把 V2 `RunResult` 派生成当前 app/web/ai 可消费的 reporter/view

禁止的 adapter：

- 在 adapter 里补旧 broker/slot 状态机语义
- 在 adapter 里偷偷做 artifact/结果回退拼装
- 在 adapter 里重新实现一套“兼容型新主链”

### 3.4 先影子运行，再灰度默认

替换窗口的第一阶段必须是并行但不替代：

- V1 仍是正式结果来源；
- V2 只做 shadow run；
- 对照 orders/fills/ledger/curve/assess/rejections；
- 差异全部记录并归因。

只有 shadow 稳定后，才允许入口灰度。

### 3.5 回滚必须是配置切换，不是代码回滚

只要仍在替换窗口内，任何入口回退到 V1 都必须：

- 通过 engine selector 完成；
- 不依赖 git revert；
- 不需要删除 V2 代码；
- 不要求同时回滚文档和脚本。

---

## 4. 当前仓库中的最小实现模型

在本项目里，替换窗口建议采用三档运行模式。

## 4.1 引擎选择档位

### `v1`

- 当前正式主链
- 继续通过现有 V1 入口运行
- 所有正式产物默认来自这里

### `v2_shadow`

- V1 仍然产生正式结果
- 同一输入同时驱动 V2
- V2 结果只用于：
  - 差异对照
  - 诊断归因
  - 基线积累

### `v2`

- 正式由 V2 产生结果
- V1 仍可保留为回滚目标
- 只在 Gate 全部通过后允许作为默认值

---

## 5. 必要构件

要真正实现替换窗口，至少需要以下五类构件。

## 5.1 V1 baseline 冻结

必须具备：

- 固定 smoke；
- 固定 slice；
- 关键资金/成交语义 case；
- app/web/ai 最小输入输出样例。

当前主要载体：

- `projects/engine_v2/docs/ENGINE_V2_V1_BASELINE_DIFF_2026-04-05.md`
- `projects/engine_v2/tests/test_v1_v2_baselines.py`

## 5.2 V2 独立内核

必须具备：

- 独立项目根；
- 独立 tests；
- 独立 contract/execution/accounting/reporter；
- 不依赖 V1 主运行时暗中兜底。

当前主要载体：

- `projects/engine_v2/`
- `projects/engine_v2/docs/ENGINE_V2_STANDALONE_PROJECT_PLAN_2026-04-05.md`

## 5.3 薄 adapter

至少应包含：

- `legacy_signal_adapter`
- 主项目入口到 `EngineRequest` 的请求翻译
- `RunResult -> reporter/view` 的结果翻译

目标是让主项目理解 V2，而不是让 V2 理解整套 V1 历史形状。

## 5.4 差异归因面板

所有 V1/V2 差异必须归类为：

- `expected_parity`
- `intentional_divergence`
- `bug`
- `not_yet_supported`

没有归类的差异，不能带入默认切换讨论。

## 5.5 单开关回滚

必须具备统一 selector。概念上可用：

```text
BACKTEST_ENGINE=v1
BACKTEST_ENGINE=v2_shadow
BACKTEST_ENGINE=v2
```

变量名可以调整，但必须满足：

- CLI / app / web / ai 使用同一语义；
- 切换不会隐式改写其它运行配置；
- 回滚只依赖 selector，不依赖代码回退。

---

## 6. 分阶段实施方式

## Phase A - 冻结 V1 参照物

目标：

- 把“当前系统应该稳定保持什么”写清楚、跑稳定。

动作：

- 冻结 offline smoke baseline；
- 冻结 TopN slice baseline；
- 冻结关键 broker/cash 语义 baseline；
- 明确 app/web/ai 的最小结果形状。

通过条件：

- 任意人可稳定复现这些基线；
- 关键差异不再依赖“记忆”或“口头说明”。

## Phase B - 继续独立孵化 V2

目标：

- 把 V2 做到“足够独立、足够硬”，而不是“能跑几个 happy path”。

动作：

- 继续补 execution/accounting 语义；
- 继续补 richer borrow / queue / closeout / house rules；
- 继续补 V1/V2 baseline cases。

通过条件：

- V2 自身 tests 稳定；
- broker/accounting 语义达到主场景可解释。

## Phase C - 打通 shadow adapter

目标：

- 让主项目输入可以被 V2 消费，但不改变正式产物来源。

动作：

- 实现请求 adapter；
- 实现结果 reporter/adapter；
- 增加 shadow 对照输出与差异记录。

通过条件：

- CLI 至少一条链可以同时驱动 V1 + V2；
- shadow 结果能自动落差异归因。

## Phase D - 入口分层灰度

建议顺序：

1. CLI / tools
2. research/internal runs
3. AI executor
4. Web 单次执行
5. Web 批跑/导出
6. 默认主入口

原因：

- CLI 最容易回滚；
- AI/Web 对 payload 和导出形状更敏感；
- 越靠近用户侧，越应该在后面切。

## Phase E - 默认切换

目标：

- 让 `v2` 成为默认运行模式。

条件：

- Gate 全部通过；
- 回滚开关已验证；
- 主要入口已完成灰度。

## Phase F - 删除旧主链

目标：

- 在默认切换稳定后，逐步删除 V1 专属入口与兼容壳。

注意：

- 删除必须晚于默认切换；
- 不允许“为了看起来干净”提前删回滚路径。

---

## 7. 四个硬 Gate

## Gate A - V2 内核成熟

必须满足：

- `projects/engine_v2/tests` 稳定通过；
- contract/execution/accounting/reporter 已覆盖主场景；
- 当前剩余 broker 级语义达到“主场景可解释”。

## Gate B - 差异透明

必须满足：

- baseline cases 都有归因；
- `expected_parity` case 稳定对齐；
- 没有未解释差异进入灰度。

## Gate C - shadow 稳定

必须满足：

- `v2_shadow` 在一段时间内无 unexplained diff；
- perf 没有不可接受回归；
- 入口级 reporter/payload 已稳定。

## Gate D - 回滚可用

必须满足：

- 所有已接入入口都能单开关切回 V1；
- 不依赖 git revert；
- 文档、验证命令、值班说明齐全。

只有 Gate A-D 全部通过，才允许让 `v2` 成为默认值。

---

## 8. 当前仓库中的推荐顺序

基于当前状态，推荐顺序不是“立刻做主项目 adapter”，而是：

1. 继续推进 `projects/engine_v2/` 内部 execution/accounting 语义；
2. 扩充 `projects/engine_v2/tests/test_v1_v2_baselines.py`；
3. 继续维护 `projects/engine_v2/docs/ENGINE_V2_V1_BASELINE_DIFF_2026-04-05.md`；
4. 先做 CLI shadow adapter；
5. 再评估 app / web / ai adapter；
6. 最后才讨论默认切换。

这与当前文档结论保持一致：

- 现在最有价值的下一步仍是补 broker 级资金语义；
- 不是提前把主项目 adapter 接进来。

---

## 9. 明确不该做的事

在替换窗口开启前或进行中，以下做法默认不合格：

- 把 V2 runtime 混入当前 `backtest/` 主链内部；
- 在没有 shadow 阶段时直接切默认引擎；
- 用 adapter 偷偷补 V1 历史语义；
- 没有 baseline 和差异归因就讨论“已经可以替换”；
- 用 git 回滚代替运行时 selector 回滚；
- 在默认切换前删除 V1 回滚路径。

---

## 10. 当前执行结论

- 当前项目已经具备替换窗口所需的文档骨架，但尚未真正打开替换窗口。
- 当前阶段仍处于“冻结 baseline + 独立孵化 V2 + 继续补 execution/accounting 语义”。
- 真正的替换窗口，应从“CLI 可用的 `v2_shadow` 入口”开始，而不是从“Web/AI 默认切 V2”开始。
- 在那之前，所有“直接接主项目 adapter”的动作都应视为过早集成。
