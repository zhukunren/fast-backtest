# Engine V3 Standalone Project Plan (2026-04-11)

说明：

- 本文档是 V3 的详细项目计划与架构展开文档。
- V3 的总体规划单点以 `projects/engine_v3/docs/ENGINE_V3_MASTER_PLAN_2026-04-11.md` 为准。
- V3 的硬性推进规则以 `projects/engine_v3/docs/ENGINE_V3_CHANGE_WORKFLOW_RULE_2026-04-11.md` 为准。

## 1. 背景

当前 V1 主链擅长 A 股日频 TopN、候补、T+1、涨跌停/停牌约束与诊断落盘，但它的目标是“完整业务链”，不是“极限研究吞吐”。

V2 正在朝“执行真实度 / 订单语义 / 账本可解释性”孵化，也不是高吞吐研究引擎。

因此，V3 不应继续把“高吞吐搜索”和“高真实度执行”挤在一条主链里，而应作为独立项目承担以下职责：

- 为大规模因子搜索、策略搜索、TopN 组合筛选提供高吞吐研究内核
- 把策略输入收口到模板/DSL/IR，避免自由 Python 策略直接绑死执行内核
- 通过 validation bridge 把少量候选送入 V2 做真实性验证

## 2. 目标与非目标

### 2.1 目标

- 冻结一个真实主战场 benchmark 套件，作为后续所有 V3 设计与性能判断基线
- 建立独立的 benchmark-first V3 子项目，不污染 V1 主链
- 设计一套面向高吞吐研究的目标架构：列式数据、面板内核、编译式策略 IR
- 保留 AI 策略工作流，但把生成目标收口为模板/IR，而不是自由回测代码
- 与 V2 形成分层：V3 负责搜索，V2 负责执行验证

### 2.2 非目标

- 不在 Phase 0/1 里让 V3 直接替换 V1
- 不在 Phase 0/1 里复制 V1 全量业务能力
- 不在没有 benchmark 冻结之前先写大量 kernel
- 不在 V3 中继续扩大自由 Python 策略执行面

## 3. 当前冻结的总体策略

### 3.1 架构原则

- `benchmark first`：先冻结真实工作负载与验收口径，再写内核
- `research / validation split`：搜索吞吐与执行真实性分开
- `columnar first`：数据入口尽量列式、批量、可复用
- `array kernel first`：热路径避免回退到逐票 DataFrame 编排
- `IR first`：模板/DSL 编译成统一 `StrategyIR`，而不是让 AI 直接生成内核代码
- `bridge, not replace`：V3 先桥接到 V2 / V1 做验证，不立即替换现有主项目

### 3.2 V3 在总体系里的位置

```text
AI Template / DSL
  -> Template Compiler
  -> StrategyIR
  -> Research Request
  -> Engine V3 Research Kernel
  -> Candidate Ranking / Metrics / Diagnostics
  -> Validation Bridge
  -> Engine V2 Execution Validation
  -> Final Promotion / Report
```

## 4. 目标架构

## 4.1 架构分层

### A. Strategy Layer

- `template/`
  - 受控模板、字段 schema、版本号
- `dsl/`
  - 因子/条件/排序/约束表达式
- `compiler/`
  - 模板或 DSL 编译为 `StrategyIR`

职责：
- 限制 AI 输出形态
- 做未来函数/非法函数/字段合法性检查
- 生成静态可分析的中间表示

### B. Data Layer

- `data/catalog.py`
  - 数据集注册、版本、快照 hash
- `data/loader.py`
  - 列式载入、切片、字段投影
- `data/panel.py`
  - 把列式数据投影到 `date x stock` 面板视图

建议技术方向：
- 原始快照：Parquet / Arrow
- 查询与切片：DuckDB / Polars
- 热路径视图：NumPy ndarray / typed buffer

### C. Research Engine Layer

- `research/features/`
  - 因子与窗口算子
- `research/signals/`
  - 入场/出场/过滤 mask
- `research/ranking/`
  - score、TopK、候补
- `research/portfolio/`
  - 轻量组合更新、基础交易成本、基础约束
- `research/metrics/`
  - 回报、回撤、换手、暴露

职责：
- 面向搜索吞吐
- 保留“足够用于筛选”的约束与成本模型
- 不承担复杂订单语义、保证金细节、house-rule 爆炸状态空间

### D. Benchmark / Evaluation Layer

- `benchmarks/specs/`
  - benchmark manifest / workload specs
- `benchmarks/runner.py`
  - 固定机器口径的 benchmark 驱动
- `benchmarks/reports/`
  - 结果 JSON / markdown 摘要

职责：
- 固定性能口径
- 在 V1 / V3 / V2 bridge 间做 apples-to-apples 对照

### E. Validation Bridge Layer

- `bridges/v2.py`
  - 把 `StrategyIR` 或 V3 候选输出送进 V2
- `bridges/v1.py`
  - 仅用于过渡期对照，不作为长期目标

职责：
- 保证“搜索引擎筛出来的候选”能被真实执行引擎复核
- 把 V3 的吞吐结果与 V2 的真实性结果建立明确边界

## 4.2 目标目录

```text
projects/engine_v3/
  pyproject.toml
  README.md
  docs/
    README.md
    ENGINE_V3_STANDALONE_PROJECT_PLAN_2026-04-11.md
    ENGINE_V3_BENCHMARK_FREEZE_SPEC_2026-04-11.md
  benchmarks/
    README.md
  src/engine_v3/
    __init__.py
  tests/
    README.md
```

后续预计扩展为：

```text
src/engine_v3/
  api/
  template/
  dsl/
  compiler/
  data/
  research/
  metrics/
  benchmarks/
  bridges/
```

## 5. Phase 分解

### Phase 0 - Benchmark Freeze

目标：
- 先冻结真实主战场 benchmark，而不是继续用单票 smoke 代表主战场

交付物：
- benchmark spec 文档
- workload manifest
- 数据快照说明
- 指标口径说明
- V1 基线结果 JSON

退出条件：
- 至少 3 组主战场 workload 被明确冻结
- benchmark 口径可重复运行
- 每组 workload 都有明确的“性能指标 + 语义校验指标”

### Phase 1 - Contracts & Scaffold

目标：
- 建立 V3 的独立项目骨架与最小 API/IR 契约

交付物：
- `StrategyIR`
- `ResearchRequest`
- `ResearchResult`
- benchmark runner skeleton
- dataset catalog skeleton

退出条件：
- 目录结构稳定
- 最小 contract tests 就位
- benchmark runner 能读取 frozen manifest

### Phase 2 - Data Plane

目标：
- 把 benchmark 需要的数据快照转到可高吞吐读取的列式路径

交付物：
- 列式 dataset layout
- loader / projection / panel adapter
- dataset hash / schema/version 管理

退出条件：
- V3 可直接读取 frozen benchmark 数据
- 同 workload 下数据读取时间显著优于 V1 CSV/pandas 分散路径

### Phase 3 - Feature / Ranking Kernel

目标：
- 先把因子、过滤、排序、TopK、候补筛选做成编译式研究核

交付物：
- 基础窗口算子
- 因子表达式编译
- score / rank / topk kernel
- benchmark 对比报告（仅 research layer）

退出条件：
- 在至少一个中等规模 workload 上明显优于 V1
- 指标与基线对齐在可接受容差内

### Phase 4 - Portfolio Research Kernel

目标：
- 在不引入复杂执行语义的前提下，补足“搜索足够需要”的组合层

交付物：
- 轻量调仓模型
- 基础交易成本/滑点
- TopN 轮动 / 候补 / 约束 research kernel

退出条件：
- 主战场 benchmark 的研究型 workload 可由 V3 原生跑通

### Phase 5 - Validation Bridge

目标：
- 让 V3 输出的候选能送到 V2 做执行真实性验证

交付物：
- `StrategyIR -> V2 request` bridge
- 对照报告：V3 research vs V2 validation

退出条件：
- 至少 1 条完整链路可运行：模板 -> IR -> V3 -> V2

### Phase 6 - AI Template Path

目标：
- 把 AI 生成策略默认切到模板/IR 路径

交付物：
- 模板 schema
- compiler validation
- AI prompt / operator guide

退出条件：
- AI 不再需要直接生成自由回测主逻辑就能完成“生成 -> 回测 -> 验证”

### Phase 7 - Replacement Decision

目标：
- 决定 V3 是否替换 V1 的“研究型”路径，而非整仓替换主项目

交付物：
- replace / keep / hybrid decision note
- rollout plan

退出条件：
- benchmark、稳定性、AI 工作流、V2 bridge 全部达到最小门槛

## 6. Benchmark 冻结要求

Phase 0 必须优先遵守：

- 不接受只用单票 smoke 做 V3 目标判断
- 不接受没有数据快照、没有机器口径、没有指标定义的 benchmark
- 不接受“先写内核再找 workload”倒序推进

详细规范见：
- `projects/engine_v3/docs/ENGINE_V3_BENCHMARK_FREEZE_SPEC_2026-04-11.md`

## 7. AI 策略路线

V3 对 AI 的默认要求：

- AI 生成模板 / DSL / 配置，不直接生成自由 engine code
- compiler 负责把模板编译为 `StrategyIR`
- V3 研究引擎与 V2 执行引擎都只消费结构化策略表示

保留兼容策略：
- 历史自由 Python 策略可通过 bridge 继续存在
- 但不作为 V3 的默认高性能路径

## 8. 关键风险与约束

### 风险 A：V3 重新变成“功能欲望清单”

控制：
- 先 benchmark，再 capability
- 每一阶段都要回到 frozen workload 验证

### 风险 B：V3 重复 V2 的职责

控制：
- V3 只做 research throughput
- V2 继续做 execution realism

### 风险 C：AI 模板失控回到自由 Python

控制：
- 模板版本化
- compiler 静态检查
- 默认策略入口只接受模板/IR

### 风险 D：数据层改造过早拖慢推进

控制：
- 先只覆盖 benchmark 需要的最小数据面
- 不一次性搬整个仓库数据接口

## 9. 当前冻结决策

从本计划开始，V3 的冻结决策如下：

- V3 独立放在 `projects/engine_v3/`
- V3 第一优先级是 benchmark freeze
- V3 默认目标架构是 “template/DSL -> StrategyIR -> research kernel -> V2 bridge”
- V3 不直接接入 `main.py`
- V3 不以“全面替换 V1”作为初始目标

## 10. 下一步执行顺序

1. 依据 `ENGINE_V3_BENCHMARK_FREEZE_SPEC_2026-04-11.md` 冻结 workload、数据快照与指标口径
2. 补 `benchmarks/specs/` manifest skeleton
3. 定义 `StrategyIR / ResearchRequest / ResearchResult`
4. 才开始写列式数据层与 research kernel
