# Engine V3 Master Plan (2026-04-11)

## 1. 文档定位

本文件是 V3 的总体规划文档，也是当前 V3 的单点 source of truth。

所有 V3 的架构判断、阶段划分、实施边界与优先级，默认都以本文件为准。

相关配套文档：
- 工作流规则：`projects/engine_v3/docs/ENGINE_V3_CHANGE_WORKFLOW_RULE_2026-04-11.md`
- benchmark 冻结规范：`projects/engine_v3/docs/ENGINE_V3_BENCHMARK_FREEZE_SPEC_2026-04-11.md`
- 详细项目计划：`projects/engine_v3/docs/ENGINE_V3_STANDALONE_PROJECT_PLAN_2026-04-11.md`

## 2. 为什么需要 V3

V1 的强项是完整业务链：
- A 股日频 TopN
- 候补与约束
- T+1 语义
- 诊断与落盘

但 V1 的目标不是“高吞吐搜索内核”。

V2 的强项是执行真实性：
- 订单生命周期
- 账本、保证金、做空、强平
- 结构化 replay 与 shadow diff

但 V2 的目标也不是“高吞吐研究引擎”。

因此，V3 的定位必须明确：

- V3 负责研究吞吐与大规模搜索
- V2 负责执行真实性验证
- V1 作为现行主项目与过渡桥接对象，不再承担未来高性能研究架构的唯一演进路径

## 3. V3 要解决的问题

V3 需要解决以下核心问题：

### P1. 搜索吞吐不足

当前主链更适合完整回测，不适合大规模候选/参数搜索。

### P2. 策略输入形态过于自由

如果继续让 AI 直接生成自由 Python 回测逻辑，会拖死未来高性能引擎的可编译性和可控性。

### P3. 研究与验证没有分层

高吞吐搜索与高真实度执行的目标冲突，不应继续压在同一套主链里。

### P4. 缺少真实 benchmark 作为方向锚点

在没有冻结真实主战场 workload 的情况下，任何性能优化都容易跑偏。

## 4. V3 的目标

### 4.1 总目标

建立一个独立的、benchmark-first 的研究引擎子项目，面向：
- 大规模因子搜索
- 大规模策略搜索
- A 股日频 TopN 研究
- AI 候选批量筛选

### 4.2 具体目标

- 用真实主战场 benchmark 作为唯一性能方向锚点
- 用模板/DSL/IR 约束 AI 策略生成
- 用列式数据与面板数组提升研究吞吐
- 用桥接层把少量候选送入 V2 做执行验证
- 逐步形成“V3 搜索 + V2 验证”的双引擎体系

## 5. 非目标

- 不在早期让 V3 直接替换 V1 主运行链
- 不把 V3 做成第二个 V2
- 不把自由 Python 策略继续当作 V3 的默认输入
- 不在 benchmark 未冻结前先写大规模 kernel

## 6. 目标架构

### 6.1 总体结构

```text
AI Template / DSL
  -> Template Compiler
  -> StrategyIR
  -> Engine V3 Research Request
  -> Engine V3 Research Kernel
  -> Candidate Ranking / Diagnostics
  -> Validation Bridge
  -> Engine V2 Execution Validation
  -> Promotion / Archive / Report
```

### 6.2 分层说明

#### A. Strategy Layer

职责：
- 承载模板、DSL、schema、version
- 约束 AI 输出
- 编译成 `StrategyIR`

要求：
- 默认不接受自由 engine code
- 必须可静态检查
- 必须可版本化

#### B. Data Layer

职责：
- 管理 benchmark 数据快照
- 提供列式读取、切片、字段投影
- 映射到研究内核需要的面板结构

目标：
- Parquet / Arrow 优先
- DuckDB / Polars 切片优先
- 热路径用 ndarray / typed buffer

#### C. Research Kernel Layer

职责：
- 因子、过滤、排序、TopK、候补
- 轻量组合研究
- 指标汇总

边界：
- 为研究吞吐服务
- 不承担 V2 那类复杂执行状态空间

#### D. Validation Bridge Layer

职责：
- 把 `StrategyIR` 或 V3 候选结果送入 V2
- 做 research vs validation 的差异对照

#### E. Benchmark Layer

职责：
- 冻结 workload
- 固定性能口径
- 沉淀 baseline

## 7. 总体实施顺序

### Phase 0 - Freeze Benchmark

先冻结真实 workload、数据快照、指标口径、验收条件。

### Phase 1 - Contracts

定义：
- `StrategyIR`
- `ResearchRequest`
- `ResearchResult`

### Phase 2 - Data Plane

建立列式数据入口和 dataset catalog。

### Phase 3 - Feature / Ranking Kernel

先覆盖最核心、最容易体现吞吐优势的 research kernel。

### Phase 4 - Portfolio Research Kernel

补齐 TopN 研究负载真正需要的组合层。

### Phase 5 - V2 Validation Bridge

把 V3 候选送入 V2 做真实性验证。

### Phase 6 - AI Template Path

让 AI 工作流默认走模板/IR 路线。

### Phase 7 - Replacement Decision

最后才讨论是否替换 V1 的研究型路径。

## 8. 硬性推进要求

V3 必须遵守以下硬约束：

- 每轮实施前先写文档
- 按文档实施
- 随进度回写文档
- 更新 V3 文档索引
- 更新必要的根文档索引
- 完成文档关闭后才能进入下一轮

正式规则单点：
- `projects/engine_v3/docs/ENGINE_V3_CHANGE_WORKFLOW_RULE_2026-04-11.md`

## 9. 当前生效的执行边界

截至 `2026-04-12`，V3 已完成以下初始孵化项：

- benchmark freeze skeleton
- contract design
- dataset catalog skeleton
- benchmark runner dry-run skeleton
- template compiler placeholder
- fixture research execution
- placeholder validation bridge
- local CLI

当前尚未进入、也不应被误判为已完成的事项：

- 真实列式数据面
- 大规模 ranking / panel kernel
- 真实 benchmark execution
- 真实 V2 adapter
- 直接替换 V1
- 把 V2 复杂语义复制到 V3
- 继续扩大自由 Python 策略执行面

当前阶段的正式状态收口文档：

- `projects/engine_v3/docs/ENGINE_V3_INCUBATION_STATUS_2026-04-12.md`

## 10. 当前必读顺序

1. `projects/engine_v3/docs/ENGINE_V3_MASTER_PLAN_2026-04-11.md`
2. `projects/engine_v3/docs/ENGINE_V3_CHANGE_WORKFLOW_RULE_2026-04-11.md`
3. `projects/engine_v3/docs/ENGINE_V3_BENCHMARK_FREEZE_SPEC_2026-04-11.md`
4. 当前轮次实施文档
