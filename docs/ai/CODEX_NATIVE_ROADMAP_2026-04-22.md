# Codex-native Roadmap (2026-04-22)

## 0. 当前实施状态（2026-04-23）

### 0.1 当前阶段

- 当前阶段：阶段 1 `Codex-native`
- 当前批次：R2
- 当前状态：R2 已达到冻结条件，默认进入维护期

### 0.2 当前批次进展

#### 已完成

- [x] 落盘三阶段总规划
- [x] 把总规划加入 `docs/README.md`
- [x] 在 `docs/ai/README.md` 中声明主方向转向 Codex-native
- [x] 建立 `docs/agent/README.md` 作为 agent 化实施索引
- [x] 建立 `docs/agent/CHANGE_WORKFLOW_RULE_2026-04-22.md` 作为当前实施硬规则
- [x] 建立 `docs/agent/RUNBOOK.md`
- [x] 建立 `docs/agent/STRATEGY_PROMOTION_BOUNDARIES_2026-04-22.md`
- [x] 预留 `integrations/agent_runtime/` 命名空间与 `README.md`
- [x] 建立 `integrations/agent_runtime/runtime.py` 最小过渡骨架
- [x] 建立 `integrations/agent_runtime/cli.py` 最小过渡命令面
- [x] 建立 `integrations/agent_runtime/result_pack.py` 最小结果打包骨架
- [x] 建立 `integrations/agent_runtime/memory_store.py` 最小实验记忆骨架
- [x] 完成阶段 1 首轮 dry run，并把缺口回写到 `docs/agent/archive/DRY_RUN_2026-04-22.md`
- [x] 为 `agent_runtime` 增加 `preflight` 与 `offline-smoke` 过渡命令
- [x] 完成 offline-friendly fast path，并验证 `pack` / `record-memory` 成功链路
- [x] 为 `agent_runtime` 增加 `compare-runs` 过渡命令
- [x] 建立 `docs/agent/CLI_CONTRACT.md`
- [x] 预留 `integrations/agent_runtime/mcp_server.py` 过渡骨架
- [x] 建立 `docs/agent/MCP_CONTRACT.md`
- [x] 为 `validate/backtest` 增加结构化 precheck fast-fail 语义
- [x] 为 `validate/backtest` 增加首批 runtime-level `error_code` 分类
- [x] 建立 `integrations/agent_runtime/promote.py` guarded promotion helper
- [x] 为 CLI/MCP 补 `promote` / `promote_candidate` 过渡入口
- [x] 为 promotion 补首批结构化 `smoke / slice / regression` evidence checklist
- [x] 为 promotion 补 `evidence_ref` 自动回连能力，并给 `check_topn_slice` / `run_curated_regression` 补 `--json-out`
- [x] 让 promotion 自动发现默认 smoke / slice / regression 产物，并回写证据来源字段
- [x] 为 promotion 增加关闭默认自动发现的 client/CLI 开关
- [x] 为 promotion 默认自动发现补“多候选不盲选”的歧义防呆
- [x] 落盘 `docs/agent/STAGE_FREEZE_DECISION_2026-04-23.md`

#### 冻结后仅在触发条件下继续

- [ ] 开始把 `integrations/openclaw/` 向通用 `agent_runtime` 方向收口
- [ ] 扩展 `result_pack.py` / `memory_store.py` 到更完整契约
- [ ] 扩展 `mcp_server.py` 到更完整 tool surface
- [ ] 继续扩展真实 validation/backtest 的 runtime-level 错误覆盖面

#### 当前策略

- 当前默认暂停继续扩展 agent 化能力
- 仅保留维护型修复、回归修复与文档同步
- 只有满足 `docs/agent/STAGE_FREEZE_DECISION_2026-04-23.md` 中的触发条件时，才恢复下一轮开发

### 0.3 当前工作流规则

当前 agent 化实施必须遵守：

- `docs/agent/CHANGE_WORKFLOW_RULE_2026-04-22.md`
- `docs/agent/STAGE_FREEZE_DECISION_2026-04-23.md`

即：文档先行、实现对齐规划、每轮结束必须更新索引与进度。

---

## 1. 决策摘要

自 2026-04-22 起，项目的 agent 化主方向调整为：

1. 短期：把仓库做成 `Codex-native`，让 Codex 直接读取完整项目、模板、文档、回测产物与日志，并在明确 guardrails 下完成策略生成与迭代。
2. 中期：补一层项目专用 `MCP/CLI` 工具，把高频动作收口成稳定的 repo-local tool surface，而不是继续堆叠 prompt-only 的 API 入口。
3. 长期：仅在明确出现产品化/多用户/任务队列需求后，再落地 sidecar agent service。

同时明确以下方向约束：

- `ai/` 目录不再作为项目的唯一主策略生成路径；后续定位改为“可复用工具库 + 历史实现参考”。
- 项目不会尝试把完整 Codex 作为一个普通 Python 模块嵌入主回测进程。
- 未来的核心是“Codex + repo-local runtime + structured artifacts + validation gates”，而不是“再做一个只能拿到少量 API 上下文的 AI Web/CLI”。

---

## 2. 背景与问题定义

### 2.1 当前真实有效的工作方式

在实际使用中，效果最好的路径不是：

- 通过稀疏 API 把需求发给 `ai/` 模块；
- 再让一个缺少项目上下文的生成器产出策略代码。

而是：

- Codex 直接阅读完整仓库；
- 理解 `strategies/templates/template.py`、`docs/handbook.md`、`docs/validation/strategy_validation.md`、`backtest/` 主链与输出目录约定；
- 自主修改 `strategies/generated/` 下的策略文件；
- 直接运行回测、读取日志、读回测产物、比对验证结果，再进行下一轮迭代。

### 2.2 当前 `ai/` 模块的核心问题

`ai/` 模块的问题不是“模型名称不够新”，而是工作闭环不完整：

- 看不到完整仓库上下文；
- 不能稳定读取完整回测产物；
- 不能自然跨文件理解模板、执行语义、验证协议与输出结构；
- 缺少稳定的 repo-local tool surface；
- 缺少实验记忆、批次对比、人工审批与晋级边界。

### 2.3 因此需要的不是“更强 API”，而是“更好的工作环境”

本项目未来的重点不是“把更多大模型 API 接到 `ai/` 上”，而是：

- 把仓库整理成 Codex 最容易工作的形态；
- 把高频动作工具化；
- 把回测结果结构化；
- 把策略生成、验证、晋级与实验历史都落到仓库约定内。

---

## 3. 目标与非目标

### 3.1 目标

- 让 Codex 可以在低摩擦前提下完成“读模板 -> 写策略 -> 回测 -> 验证 -> 对比 -> 继续优化”的完整闭环。
- 让高频动作具备稳定命令与稳定 JSON 契约，减少 agent 每轮重复摸索命令的成本。
- 让每轮实验都有结构化留痕，支持下一轮 agent 延续上下文。
- 明确 generated / validated / builtin 的边界，降低 agent 误改主线策略的风险。
- 为后续 MCP、sidecar service、团队协作保留清晰扩展路径。

### 3.2 非目标

- 不在短期内重做一套新的策略回测主引擎。
- 不在短期内继续扩充 `ai/web_*` 为产品化主入口。
- 不在短期内把“完整 Codex”直接 vendoring 进项目主仓库。
- 不在没有明确队列/多用户需求前，提前建设重量级 service / scheduler / database。

---

## 4. 设计原则

### 4.1 Repo-first

仓库本身是唯一事实来源；模板、文档、策略文件、回测产物、验证报告都以 repo 或 repo 输出目录为准。

### 4.2 Tool-thin

项目专用工具层只做薄封装，尽量复用现有稳定入口：

- `app/backtest_session_service.py`
- `app/strategy_validation_service.py`
- `tools/check_topn_slice.py`
- `tests/test_offline_smoke.py`

### 4.3 Generated-only writes

agent 默认只写：

- `strategies/generated/`
- `output/agent_runs/`
- `output/agent_memory/`
- 专用 runtime/adapter 文档与代码目录

未经人工批准，不直接改：

- `strategies/builtin/`
- `strategies/validated/`

### 4.4 Validate-before-promote

任何“晋级到 validated / builtin”的动作，都必须经过：

1. 回测完成；
2. 结构化 validation；
3. 固定 smoke / regression；
4. 人工最终确认。

### 4.5 Artifact-rich

API 返回只做摘要；完整细节仍保留在 repo 输出目录。agent 可先读 compact summary，再决定是否深挖原始 CSV / JSON / log。

### 4.6 Backward-compatible introduction

短中期新增能力应尽量通过外围集成层引入，不扰动 `backtest/` 主链与现有用户命令。

### 4.7 Document-first execution

从本规划落盘后的第一轮实施开始，agent 化相关变更必须遵守：

- 先更新/确认规划与索引；
- 再做实现；
- 每轮结束前必须回写进度与受影响文档。

当前硬规则见：

- `docs/agent/CHANGE_WORKFLOW_RULE_2026-04-22.md`

---

## 5. 三阶段总览

| 阶段 | 推荐时间窗（若从 2026-04-22 开始） | 目标 | 核心产出 |
| --- | --- | --- | --- |
| 阶段 1：Codex-native | 2026-04-22 至 2026-05-08 | 让仓库对 Codex 友好，建立明确操作边界与阅读路径 | 文档、目录约定、工作流约束、输出约定、旧 `ai/` 定位调整 |
| 阶段 2：MCP/CLI 工具 | 2026-05-11 至 2026-06-19 | 把高频动作工具化，沉淀项目专用 runtime | `integrations/agent_runtime/`、CLI、结果打包、实验记忆、MCP 入口 |
| 阶段 3：sidecar service | 2026-06-22 之后，仅在满足触发条件时启动 | 面向多用户/产品化/队列化/治理的服务化编排 | sidecar worker、workspace manager、job queue、artifact store、审批/审计链 |

说明：

- 日期是建议执行窗，不是硬承诺。
- 若阶段 1 的验收门未通过，阶段 2 不启动。
- 若阶段 2 的工具面仍频繁变化，阶段 3 不启动。

---

## 6. 阶段 1：短期，把项目做成 Codex-native

### 6.1 阶段目标

本阶段不追求新平台，而是先解决“Codex 进入仓库后怎样最快读懂、最安全地工作、最稳定地复现”的问题。

### 6.2 阶段范围

#### In scope

- 统一“推荐阅读顺序”和“推荐操作路径”。
- 明确 agent 写入边界、晋级边界、验证边界。
- 明确 `ai/` 目录的定位变化：主路径降级为可复用工具库/历史参考。
- 建立 Codex 友好的输出读取约定：run id、日志、validation 报告、slice 检查入口。
- 梳理 `integrations/openclaw/` 与未来通用 runtime 的关系。

#### Out of scope

- 不在本阶段新增完整 MCP server。
- 不在本阶段建设任务队列/服务端状态管理。
- 不在本阶段重做 Web AI 前端。

### 6.3 工作流目标态

阶段 1 结束后，理想的人工 + Codex 协作路径应固定为：

```text
1. Codex 读取 AGENTS.md + docs/handbook.md + docs/ai/CODEX_NATIVE_ROADMAP_2026-04-22.md
2. Codex 读取 strategies/templates/template.py
3. Codex 在 strategies/generated/ 下创建或修改候选策略
4. Codex 运行固定回测 / validation / smoke / topn slice 命令
5. Codex 读取 output/ 与 validation 报告
6. Codex 继续迭代，直到满足条件或主动停止
7. 人工确认后，才允许进入 validated / builtin
```

### 6.4 核心工作包

#### 工作包 S1-A：文档与阅读路径收口

目标：

- 让 agent 首次进入仓库时能快速知道“先看什么、后看什么、哪里能写、哪里不能写”。

任务：

- 在 `docs/README.md` 中加入 Codex-native 规划入口。
- 在 `docs/ai/README.md` 中增加状态更新，明确当前主方向是 Codex-native，而不是继续增强旧 `ai/` 主入口。
- 必要时补充 `docs/ai/` 下的操作说明与推荐阅读顺序。

交付：

- 文档索引更新；
- 本规划文档成为当前 agent 化方向的总入口。

#### 工作包 S1-B：目录与边界约束收口

目标：

- 降低 agent 误改主线策略、误把实验策略当生产策略的风险。

任务：

- 明确 `strategies/generated/` 为 agent 默认写入目录。
- 明确 `strategies/validated/` 为通过协议验真的候选晋级区。
- 明确 `strategies/builtin/` 仅在人工批准后才允许写入。
- 审视 `integrations/openclaw/`，标记其为未来通用 runtime 的前身，而不是长期的唯一命名。

交付：

- 文档中固定边界定义；
- 后续阶段为 `integrations/agent_runtime/` 重构预留命名空间。

#### 工作包 S1-C：Codex 操作约定标准化

目标：

- 让 Codex 每轮都按同一套顺序工作，而不是临场猜命令。

任务：

- 固定推荐命令顺序：
  - `python tests/test_offline_smoke.py`
  - `python tools/validate_strategy.py --module ...`
  - `python tools/check_topn_slice.py --date 2025-05-16 --top 10`
  - 必要时 `python main.py` 或 repo-local backtest workflow
- 明确“先验证再晋级”的流程。
- 明确“日志、run_meta、validation_report、topn slice”是首批必读产物。

交付：

- Codex 操作清单；
- 后续 CLI/MCP 工具的语义蓝本。

当前进展（2026-04-22）：

- 已落盘 `docs/agent/RUNBOOK.md`
- 已落盘 `docs/agent/STRATEGY_PROMOTION_BOUNDARIES_2026-04-22.md`
- 已完成首轮 dry run，并把 follow-up fast path 验证结果回写到本规划文档

#### 工作包 S1-D：旧 `ai/` 路径降级与复用边界定义

目标：

- 停止继续把 `ai/` 当成唯一主入口，同时保留可复用能力。

任务：

- 文档中明确：
  - `ai/iteration_engine.py` 不再作为项目未来的唯一主策略编排方向；
  - `ai/backtest_executor.py`、`ai/metrics_analyzer.py` 等可复用能力可下沉到后续 runtime；
  - `ai/web_*` 作为历史路径/实验入口保留，但不作为主规划目标。

交付：

- 路径调整说明；
- 为阶段 2 的工具层抽取做边界准备。

当前进展（2026-04-22）：

- 已在 `docs/ai/README.md` 中声明 `ai/` 主方向降级为可复用工具库/历史参考
- 已把更细目录边界同步到 `docs/agent/STRATEGY_PROMOTION_BOUNDARIES_2026-04-22.md`
- 后续仍需继续把迁移边界同步到 `integrations/agent_runtime/README.md`

#### 工作包 S2-A：runtime 核心层

当前进展（2026-04-22）：

- 已建立 `integrations/agent_runtime/runtime.py` 最小过渡骨架
- 当前仍通过 `integrations.openclaw.runtime` 做底层代理
- 当前 `validate/backtest` 已补模块/协议/日期窗口 precheck fast-fail
- 下一步是逐步把 canonical path 从 `openclaw` 迁到 `agent_runtime`

#### 工作包 S2-B：统一 CLI

当前进展（2026-04-22）：

- 已建立 `integrations/agent_runtime/cli.py`
- 当前已支持 `health` / `preflight` / `init-strategy` / `validate` / `backtest` / `offline-smoke` / `compare-runs` / `promote`
- 当前 `backtest` 已支持 `--pack` / `--record-memory`
- 当前 `offline-smoke` 已支持 `--pack` / `--record-memory`
- 当前已建立 `docs/agent/CLI_CONTRACT.md`
- 当前 `validate/backtest` 已补模块/协议/日期窗口的 precheck fast-fail
- 当前 `validate/backtest` 已补首批 runtime-level `error_code`
- 当前 `promote` 已支持 guarded dry run 与显式 approval 执行
- 当前 `promote` 已支持首批 `smoke / topn_slice / regression` evidence checklist
- 当前 `promote` 已支持 `evidence_ref` 自动回连 smoke run pack 与 file-based evidence
- `tools/check_topn_slice.py` 与 `tools/run_curated_regression.py` 已支持 `--json-out`
- 仍属于过渡命令面，后续需要补更广覆盖的 runtime-level 错误语义，以及默认 evidence 选择优先级与 MCP 对应 tool surface

#### 工作包 S2-C：结果打包与摘要层

当前进展（2026-04-22）：

- 已建立 `integrations/agent_runtime/result_pack.py` 最小骨架
- 当前可把 backtest 结果写入 `output/agent_runs/<run_id>/`
- 已验证 failed run 也会落结构化 pack
- 已验证 `offline-smoke --pack` 会在成功 run 上落结构化 pack
- 后续需扩展摘要字段与对比视图

#### 工作包 S2-D：实验记忆层

当前进展（2026-04-22）：

- 已建立 `integrations/agent_runtime/memory_store.py` 最小骨架
- 当前可把实验记录写入 `output/agent_memory/experiments.jsonl`
- 已验证 failed run 会刷新 `best_candidates.json`
- 已验证 `offline-smoke --record-memory` 会在成功 run 上刷新 `best_candidates.json`
- 后续需扩展 best-candidate 策略与更细实验字段

#### 阶段 1 dry run 当前结论

当前进展（2026-04-22）：

- 已完成首轮 dry run，记录见 `docs/agent/archive/DRY_RUN_2026-04-22.md`
- 当前确认可用：
  - `python tests/test_offline_smoke.py`
  - `python -m integrations.agent_runtime.cli health`
  - `python -m integrations.agent_runtime.cli preflight`
  - `python -m integrations.agent_runtime.cli init-strategy --name ...`
  - `python -m integrations.agent_runtime.cli offline-smoke --pack --record-memory`
  - `python -m integrations.agent_runtime.cli compare-runs --run-id ... --run-id ...`
  - `python -m integrations.agent_runtime.cli promote --module ... --run-ref ...`
  - `python tools/check_topn_slice.py --date 2025-05-16 --top 10 --json-out ...`
  - `python tools/run_curated_regression.py --group integration --dry-run --json-out ...`
- 当前已补齐的关键缺口：
  - validation/backtest 之外已有 offline-friendly fast path
  - `pack` / `record-memory` 已完成成功链路验证
  - `compare-runs` 与 guarded promotion 已有统一命令面
  - promotion 已可自动回连 smoke run pack 与 file-based evidence
- 当前剩余优先缺口：
  - MCP tool surface
  - 默认 evidence 自动发现与来源回写字段
  - 真实 validation/backtest 的更细 fast-fail 语义

### 6.5 阶段 1 验收标准

满足以下条件才算阶段 1 通过：

- 新成员或新 agent 只读 `AGENTS.md` + 核心 docs 即可知道推荐工作流。
- 文档中已经明确 generated / validated / builtin 边界。
- 文档中已经明确旧 `ai/` 的定位变化。
- Codex 在不依赖额外私有说明的情况下，能够按标准路径完成一次“生成 -> 回测 -> 验证 -> 判断是否继续”的闭环。

### 6.6 阶段 1 风险与应对

- 风险：文档更新了，但 repo 内高频动作仍太分散。
  - 应对：阶段 2 立即补 CLI/runtime。
- 风险：继续把 `integrations/openclaw/` 当作长期命名，造成语义偏窄。
  - 应对：阶段 2 统一重构为通用 `agent_runtime`。

---

## 7. 阶段 2：中期，补项目专用 MCP/CLI 工具

### 7.1 阶段目标

本阶段的目标不是让 agent 脱离仓库上下文，而是让高频动作具备稳定工具面，减少重复劳动，提高复现与审计能力。

### 7.2 阶段策略

优先级顺序固定为：

1. 先做通用 repo-local runtime；
2. 再做统一 CLI；
3. 再做结果打包与实验记忆；
4. 然后补 MCP；
5. HTTP 只作为兼容或调试辅助，不作为唯一主入口。

### 7.3 目标目录结构

```text
integrations/
  agent_runtime/
    __init__.py
    runtime.py
    cli.py
    models.py
    result_pack.py
    memory_store.py
    promote.py
    guardrails.py
    mcp_server.py
    README.md
output/
  agent_runs/
    <run_id>/
      request.json
      summary.json
      metrics.json
      diagnostics.json
      validation_summary.json
      topn_slice.json
      artifacts_index.json
  agent_memory/
    experiments.jsonl
    best_candidates.json
```

### 7.4 核心工作包

#### 工作包 S2-A：runtime 核心层

目标：

- 把现有 `integrations/openclaw/runtime.py` 泛化为通用 runtime，而不是 OpenClaw 专用 glue。

任务：

- 新建 `integrations/agent_runtime/runtime.py`。
- 抽取并统一以下能力：
  - `health`
  - `init_strategy`
  - `run_backtest`
  - `run_validation`
  - `run_smoke`
  - `check_topn_slice`
  - `pack_run`
  - `promote_candidate`
- `integrations/openclaw/` 保留兼容层，但内部转调新 runtime。

交付：

- `integrations/agent_runtime/runtime.py`
- `integrations/openclaw/*` 兼容适配

#### 工作包 S2-B：统一 CLI

目标：

- 提供机器友好的单点命令入口。

建议命令面：

```powershell
python -m integrations.agent_runtime.cli health
python -m integrations.agent_runtime.cli init-strategy --name demo_alpha
python -m integrations.agent_runtime.cli backtest --module strategies.generated.demo_alpha --start-time 20250102 --end-time 20250331
python -m integrations.agent_runtime.cli validate --module strategies.generated.demo_alpha
python -m integrations.agent_runtime.cli smoke
python -m integrations.agent_runtime.cli topn-slice --date 2025-05-16 --top 10
python -m integrations.agent_runtime.cli pack-run --run-id <run_id>
python -m integrations.agent_runtime.cli compare-runs --run-id <a> --run-id <b>
python -m integrations.agent_runtime.cli promote --module strategies.generated.demo_alpha
```

要求：

- 默认输出 JSON；
- 错误也走结构化字段，不强依赖 stderr 文本解析。

交付：

- `integrations/agent_runtime/cli.py`
- CLI JSON contract 文档

#### 工作包 S2-C：结果打包与摘要层

目标：

- 解决“API 拿到的信息太少”的问题，但不牺牲 agent 深挖原始产物的能力。

任务：

- 新建 `result_pack.py`，把完整回测产物整理为 agent-first 摘要包。
- 每次回测完成后输出：
  - `summary.json`
  - `metrics.json`
  - `diagnostics.json`
  - `validation_summary.json`
  - `topn_slice.json`
  - `artifacts_index.json`
- 首批摘要至少包含：
  - `run_id`
  - `module`
  - `status`
  - `final_net_value`
  - `max_drawdown`
  - `signal_stock_count`
  - `stage_timings_sec`
  - 关键 artifact path

交付：

- `integrations/agent_runtime/result_pack.py`
- `output/agent_runs/<run_id>/...`

#### 工作包 S2-D：实验记忆层

目标：

- 让下一轮 agent 不必重新读完全部产物，先读结构化历史即可恢复实验上下文。

任务：

- 新建 `memory_store.py`
- 维护：
  - `output/agent_memory/experiments.jsonl`
  - `output/agent_memory/best_candidates.json`
- 每次实验至少记录：
  - 需求
  - 模块路径
  - 回测窗口
  - 核心指标
  - validation 结论
  - 失败原因
  - 下一轮建议

交付：

- `integrations/agent_runtime/memory_store.py`
- 实验历史 JSONL 规范

#### 工作包 S2-E：对比与晋级工具

目标：

- 支持 agent 用结构化方式做“本轮 vs 上轮”的判断，并把晋级动作收口。

任务：

- 增加 `compare-runs`
- 增加 `promote_candidate`
- promotion 规则固定为：
  - generated -> validated：需要 validation + smoke + slice check + 人工确认
  - validated -> builtin：需要额外人工审查，不由 agent 自动完成

交付：

- `compare-runs` JSON payload
- `promote.py`

当前进展（2026-04-22）：

- 已建立 `compare-runs` 过渡命令
- 已建立 `promote.py` guarded promotion helper
- 当前会读取 `summary.json` / `metrics.json` / `validation_summary.json` / `artifacts_index.json`
- 当前已返回：
  - `comparability`
  - `deltas`
  - `scorecard`
  - `preferred_run_id`
- `promote` 当前可基于 run pack validation evidence 做 dry run，并在显式 approval 下执行 `generated -> validated`
- `promote` 当前已把 `smoke / topn_slice / regression` checklist 结构化进同一份 plan payload
- `promote` 当前已支持 `evidence_ref` 自动回连 smoke run pack 与 file-based evidence
- `promote` 当前也会自动发现默认 smoke / topn_slice / regression 产物，并区分 `provided_evidence_refs` / `auto_discovered_evidence_refs`
- `promote` 当前也支持显式关闭默认扫描，只保留手动 evidence / evidence_ref
- `promote` 当前在单类 evidence 命中多个候选时不会隐式盲选，而会回写歧义项等待显式 disambiguate
- `builtin` 当前仍保持 manual-only，helper 只返回 assessment，不自动写入
- 后续仍需补更细指标，以及默认 evidence 选择优先级与客户端消费约定

#### 工作包 S2-F：MCP 入口

目标：

- 让 Codex 或其他 agent 通过标准工具协议调用 repo-local runtime。

任务：

- 在 CLI 稳定后新增 `mcp_server.py`
- MCP tool surface 与 CLI 保持一一对应
- MCP 不重复实现业务逻辑，只转调 runtime

建议首批 MCP tools：

- `health`
- `init_strategy`
- `run_backtest`
- `run_validation`
- `pack_run`
- `compare_runs`
- `promote_candidate`

交付：

- `integrations/agent_runtime/mcp_server.py`
- MCP tool contract 文档

当前进展（2026-04-22）：

- 已建立 `integrations/agent_runtime/mcp_server.py` 最小 skeleton
- 已建立 `docs/agent/MCP_CONTRACT.md`
- 当前已支持：
  - `initialize`
  - `tools/list`
  - `tools/call`
- 当前 tool names 已覆盖：
  - `health`
  - `preflight`
  - `init_strategy`
  - `run_validation`
  - `run_backtest`
  - `run_offline_smoke`
  - `compare_runs`
  - `promote_candidate`
- 当前仍是 dependency-light stdio 子集，不宣称已经是完整 MCP SDK server

### 7.5 阶段 2 验收标准

满足以下条件才算阶段 2 通过：

- Codex 可通过统一 CLI 完成策略初始化、回测、验证、打包与对比。
- CLI 与 MCP 至少共享同一套 runtime 核心逻辑，不存在多套业务分支。
- 每次实验都有结构化摘要与实验记忆。
- `integrations/openclaw/` 已降为兼容入口，`integrations/agent_runtime/` 成为 canonical path。

### 7.6 阶段 2 风险与应对

- 风险：过早把 HTTP/MCP 做成主路径，导致 CLI/runtime 反而不稳定。
  - 应对：强制 CLI first，MCP second。
- 风险：摘要包与真实产物漂移。
  - 应对：`artifacts_index.json` 必须回指真实文件路径；必要时加入测试约束。
- 风险：工具过厚，重新复制一套业务逻辑。
  - 应对：runtime 只做薄封装，核心逻辑仍走现有 service / tools。

---

## 8. 阶段 3：长期，有产品化需求时建设 sidecar agent service

### 8.1 启动前提

仅当出现以下至少两项时，才启动阶段 3：

- 多用户同时使用；
- 需要任务排队与后台长任务；
- 需要隔离工作区；
- 需要权限/审批/审计；
- 需要 Web 产品化入口；
- 需要统一实验库与运行状态看板。

否则保持“Codex + repo-local runtime”的轻量模式即可。

### 8.2 阶段目标

把目前的 repo-local 工作方式升级为服务化系统，但仍坚持：

- repo 是核心工作区；
- runtime 是唯一业务入口；
- sidecar service 只做编排、隔离、调度与状态管理。

### 8.3 目标架构

```text
User / Web / CLI / MCP Client
    |
    v
Sidecar Agent Service
    |
    +-- API / MCP Gateway
    +-- Job Queue
    +-- Planner / Session Manager
    +-- Workspace Manager (git worktree / temp workspace)
    +-- Runtime Runner
    +-- Artifact Store
    +-- Experiment Store
    +-- Review / Approval Layer
    |
    v
Repo-local agent_runtime
    |
    +-- backtest session
    +-- validation service
    +-- result pack
    +-- memory store
```

### 8.4 核心工作包

#### 工作包 S3-A：workspace 隔离

目标：

- 不同 agent/job 在独立工作区运行，避免互相污染。

建议方案：

- 优先 `git worktree`
- 其次临时目录 + 文件同步
- 每个任务具备独立输出目录、日志目录与策略生成目录

#### 工作包 S3-B：任务与状态管理

目标：

- 支持异步回测、重试、取消、超时与状态回放。

能力要求：

- job create / start / cancel / retry
- run status / progress / artifact index
- 审批状态与最终结论落盘

#### 工作包 S3-C：审批与治理

目标：

- 建立明确的人机边界，防止 agent 自动把实验代码推进生产。

能力要求：

- generated -> validated 审批
- validated -> builtin 审批
- 审计日志
- 策略来源、修改摘要、验证结论留痕

#### 工作包 S3-D：产品化入口

目标：

- 在需要时提供 Web/UI，但 UI 只消费 runtime/service，不直接绕过流程。

能力要求：

- 任务提交
- 结果浏览
- 回测摘要查看
- validation 报告查看
- 人工审批

### 8.5 阶段 3 验收标准

- 多用户并行任务不互相污染。
- 工作区、产物、审批记录可审计可追踪。
- 所有产品化入口仍通过统一 runtime/service，而不是新增平行执行链。

### 8.6 阶段 3 风险与应对

- 风险：服务层反客为主，重新发明一套业务执行链。
  - 应对：规定 service 只能编排，不能替代 runtime。
- 风险：过早引入数据库、消息队列、权限系统，复杂度失控。
  - 应对：只有在阶段 2 工具面稳定后才启动服务化。

---

## 9. 建议执行批次

若从 2026-04-22 起执行，建议按以下批次推进：

### 批次 R1（2026-04-22 至 2026-04-24）

- 输出本规划文档
- 更新 `docs/README.md`
- 更新 `docs/ai/README.md`
- 明确阶段 1 的文档与边界约束

### 批次 R2（2026-04-25 至 2026-04-29）

- 梳理 generated / validated / builtin 边界
- 固定 Codex 推荐工作流
- 盘点 `integrations/openclaw/` 与 `ai/` 目录的保留/降级边界

### 批次 R3（2026-04-30 至 2026-05-08）

- 阶段 1 dry run：让 Codex 按新文档跑一轮完整闭环
- 记录缺口，生成阶段 2 的实现清单

### 批次 R4（2026-05-11 至 2026-05-20）

- 新建 `integrations/agent_runtime/`
- 迁移/抽象 runtime 核心逻辑
- 保持 `integrations/openclaw/` 兼容

### 批次 R5（2026-05-21 至 2026-05-29）

- 实现统一 CLI
- 固定 JSON contract

### 批次 R6（2026-06-01 至 2026-06-10）

- 实现 `result_pack.py`
- 实现 `memory_store.py`
- 增加 `compare-runs`

### 批次 R7（2026-06-11 至 2026-06-19）

- 实现 MCP server
- 编写 MCP 使用文档
- 完成阶段 2 验收

### 批次 R8（2026-06-22 之后，满足触发条件时）

- 评估 sidecar service 是否值得启动
- 若启动，先做 workspace manager 与 job queue skeleton

---

## 10. 关键验收指标

### 10.1 阶段 1 指标

- 新 agent 首次进入仓库后的“读懂并完成第一次回测闭环”时间显著下降。
- Codex 不再依赖额外口头说明即可找到模板、验证入口与关键输出目录。

### 10.2 阶段 2 指标

- 高于 80% 的高频动作可通过统一 CLI/MCP 完成。
- 每轮实验都能生成结构化结果包与实验记忆。
- agent 对原始 CSV / log 的直接手工探索次数下降，但仍保留深挖能力。

### 10.3 阶段 3 指标

- 多任务并发时，工作区与产物不串扰。
- 审批、晋级、审计链条完整可回放。

---

## 11. 对现有目录的具体处置建议

### 11.1 `ai/`

- 保留：`backtest_executor.py`、`metrics_analyzer.py` 等可复用能力。
- 降级：`iteration_engine.py` 不再作为未来唯一主路径。
- 历史保留：`web_*` / 旧 CLI 作为实验路径，不再作为长期战略中心。

### 11.2 `integrations/openclaw/`

- 短期继续可用；
- 中期迁移为 `integrations/agent_runtime/` 的兼容 facade；
- 长期不再承担“唯一正式命名空间”的角色。

### 11.3 `strategies/templates/`

- 继续作为 agent 生成策略的 canonical template source；
- editable block 机制保持不变；
- 不允许 agent 改交易状态机与执行语义主链。

### 11.4 `output/`

- 保留现有回测输出结构；
- 中期新增 `output/agent_runs/` 与 `output/agent_memory/`，作为结构化 agent 摘要层。

---

## 12. 最终结论

本项目的 agent 化不应继续沿着“更强的 API 包装器”推进，而应沿着：

`Codex-native repo -> repo-local runtime -> MCP/CLI -> sidecar service`

这条路径推进。

其中：

- 短期重点是“把仓库变成 Codex 最擅长操作的形态”；
- 中期重点是“把高频动作做成稳定工具面”；
- 长期重点才是“把单机工作流升级为服务化产品能力”。

这条路线能最大化复用当前已有的模板、回测主链、validation service 与 OpenClaw 适配雏形，同时避免重复建设一个上下文不足、能力受限的新 `ai/` 主入口。
