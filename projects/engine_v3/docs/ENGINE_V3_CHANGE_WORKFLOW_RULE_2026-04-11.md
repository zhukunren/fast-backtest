# Engine V3 Change Workflow Rule (2026-04-11)

## 1. 目的

本规则把 V3 的推进方式冻结成硬约束，避免项目在“先改代码、后补文档、边界漂移、索引失效”的模式下继续累积结构债。

从本文件生效起，V3 每一轮实施都必须遵守本文档。

## 2. 硬性规则

### Rule 1 - 先文档，后实施

任何一轮 V3 实施，在动代码、补 benchmark manifest、落 contract、写 bridge 之前，必须先新增或更新对应实施文档。

禁止事项：
- 先写代码，再补计划
- 先试做一半，再倒推文档
- 只在对话里讨论，不把实施边界写入文档

### Rule 2 - 按文档实施

实施时必须明确引用当前轮次的实施文档，并以文档中的：
- 目标
- 范围
- 非目标
- 验收条件
- 风险控制

作为执行边界。

如果实施中发现边界变化，必须先回写文档，再继续修改实现。

### Rule 3 - 随进度回写文档

每一轮实施过程中，必须把以下内容持续回写到对应文档：
- 已完成项
- 未完成项
- 风险/阻塞
- 与原计划相比的偏差
- 当前阶段结论

禁止把文档写成“一次性计划书”然后长期不维护。

### Rule 4 - 更新文档索引

每一轮实施完成后，在进入下一轮之前，必须同步更新：
- `projects/engine_v3/docs/README.md`
- 如有新的 V3 主入口或项目级状态变化，更新 `projects/engine_v3/README.md`
- 如有跨项目定位变化，更新 `docs/README.md`

文档索引必须明确：
- 当前生效的总规划文档
- 当前轮次实施文档
- 当前 benchmark 冻结规范
- 推荐阅读顺序

### Rule 5 - 文档关闭后才能进入下一轮

一轮实施只有在以下条件都满足后，才允许进入下一轮：

- 对应实施文档已回写进度
- `projects/engine_v3/docs/README.md` 已更新
- 必要时 `projects/engine_v3/README.md` / `docs/README.md` 已更新
- 已完成最小自检

未满足以上条件时，不得开启下一轮实施。

## 3. 文档层级

V3 文档按以下层级组织：

### A. 总规划文档

- 单点 source of truth
- 定义 V3 目标、架构、Phase、长期边界

当前文档：
- `projects/engine_v3/docs/ENGINE_V3_MASTER_PLAN_2026-04-11.md`

### B. 规则文档

- 定义 V3 的推进流程与文档治理约束

当前文档：
- `projects/engine_v3/docs/ENGINE_V3_CHANGE_WORKFLOW_RULE_2026-04-11.md`

### C. 规范文档

- 定义当前阶段不可绕过的共性规范

当前文档：
- `projects/engine_v3/docs/ENGINE_V3_BENCHMARK_FREEZE_SPEC_2026-04-11.md`

### D. 轮次实施文档

- 只覆盖单轮主线
- 必须写清楚范围、改动点、验收与回写进度

命名约定：
- `projects/engine_v3/docs/ENGINE_V3_<TOPIC>_PLAN_<date>.md`

## 4. 推荐执行顺序

每轮都遵循：

1. 选择主线主题
2. 新增/更新轮次实施文档
3. 更新 `projects/engine_v3/docs/README.md`
4. 按文档实施
5. 回写进度
6. 更新索引
7. 自检
8. 进入下一轮

## 5. 当前冻结结论

从现在开始，V3 的默认推进顺序固定为：

1. 先看 `ENGINE_V3_MASTER_PLAN_2026-04-11.md`
2. 再看 `ENGINE_V3_CHANGE_WORKFLOW_RULE_2026-04-11.md`
3. 再看 `ENGINE_V3_BENCHMARK_FREEZE_SPEC_2026-04-11.md`
4. 然后才允许写当前轮次的实施文档并开始实现
