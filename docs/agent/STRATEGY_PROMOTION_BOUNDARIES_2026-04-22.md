# 策略目录边界与晋级规则（2026-04-22）

本文件用于把当前阶段的策略目录职责、允许动作与晋级规则明确写成执行清单，避免 Codex 或人工在 `generated / validated / builtin` 三层之间混用。

当前 source of truth 关联文档：

- `docs/agent/README.md`
- `docs/agent/RUNBOOK.md`
- `docs/validation/strategy_validation.md`

## 1. 目录职责

### 1.1 `strategy_library/generated/`

角色：

- agent 默认工作区
- 实验策略、候选策略、迭代中的临时策略

允许动作：

- 新建
- 覆盖
- 重命名
- 删除无效候选
- 反复迭代修改

默认允许来源：

- Codex
- repo-local runtime
- 临时人工实验

禁止假设：

- 不能把 `generated` 视为“已经验真”
- 不能把 `generated` 视为“默认可生产”

### 1.2 `strategy_library/validated/`

角色：

- 通过结构化 validation protocol 的候选策略沉淀区
- 人工 review 前的正式候选池

允许动作：

- 仅在满足晋级门后写入
- 可在人工 review 期间做小范围回修，但应保留来源说明

写入前提：

1. validation 通过
2. 必要 smoke / slice / 回归完成
3. 人工确认允许进入 `validated`

禁止假设：

- `validated` 不等于 builtin
- 进入 `validated` 不意味着已经成为默认生产策略

当前阶段补充：

- `python -m integrations.agent_runtime.cli promote` 现可做 guarded dry run；
- 只有显式 `--approved --execute` 时，才允许把候选复制到 `validated`
- 当前 `promote` plan 已包含 `smoke / topn_slice / regression` checklist，其中 `smoke` 默认 required
- 当前 `promote` 已支持 `evidence_ref` 自动回连 smoke run pack 与 file-based evidence，并会默认扫描 `output/agent_runs/` 与 `output/agent_evidence/` 自动发现证据
- 主项目默认策略入口只能指向 `validated` 或 `builtin`；`generated` 仍是候选工作区，不能作为默认配置入口。

### 1.3 `strategy_library/builtin/`

角色：

- 仓库内生产基线策略
- 用户默认可选的稳定策略集合

允许动作：

- 仅在明确人工批准后写入或更新

写入前提：

1. 策略已在 `generated` 或 `validated` 阶段完成充分验证
2. 人工确认该策略要进入生产基线
3. 如有必要，补对应 README / docs / 使用说明

默认禁止：

- agent 自动把候选直接写入 `builtin`

当前阶段补充：

- `python -m integrations.agent_runtime.cli promote --target builtin` 仅用于 assessment，不执行自动写入

## 2. 当前阶段默认动作矩阵

| 动作 | generated | validated | builtin |
| --- | --- | --- | --- |
| Codex 直接创建 | 允许 | 不允许 | 不允许 |
| Codex 直接覆盖 | 允许 | 原则上不允许，除非任务明确要求 | 不允许 |
| 自动 validation | 允许 | 允许 | 允许 |
| 自动 backtest | 允许 | 允许 | 允许 |
| 自动 promotion | 不适用 | 不允许自动写入 | 不允许自动写入 |
| 人工审核后写入 | 允许 | 允许 | 允许 |

## 3. 当前晋级路径

当前推荐路径固定为：

```text
strategy_library/generated/
  -> validation + smoke + slice/regression
  -> 人工确认
  -> strategy_library/validated/
  -> 进一步人工审查
  -> strategy_library/builtin/
```

说明：

- 当前阶段不允许跳过 `generated` 直接把 agent 产物推进 `builtin`
- 如果某策略只是一次性实验结果，停留在 `generated` 即可

## 4. generated -> validated 的最低门槛

当前建议最低门槛：

1. 结构化 validation 已跑完
2. required case 成功
3. hard gate 通过
4. `python tests/test_offline_smoke.py` 或等价最小 smoke 未暴露结构性问题
5. 若本轮修改涉及 TopN / 排序 / 合并逻辑，已跑：

```powershell
python tools/check_topn_slice.py --date 2025-05-16 --top 10 --json-out output/agent_evidence/topn_slice_2025-05-16.json
```

6. 人工确认该候选值得沉淀到 `validated`

## 5. validated -> builtin 的最低门槛

当前建议最低门槛：

1. 已在 `validated` 中稳定存在
2. 已完成必要回归或业务侧复核
3. 人工明确批准写入 `builtin`
4. 如涉及使用方式变化，已同步更新相关 README / docs

## 6. 当前阶段对 Codex 的明确约束

当前阶段 Codex 默认：

- 可以在 `strategy_library/generated/` 中自由工作
- 可以读取 `strategy_library/validated/` 和 `strategy_library/builtin/` 作为参考
- 不能默认把结果自动推进到 `validated` 或 `builtin`

如果用户明确要求 promotion，仍建议：

1. 先跑 validation
2. 先跑 smoke / slice / 必要回归
3. 先跑 `python -m integrations.agent_runtime.cli promote --module ... --run-ref ...` 做 guarded dry run
4. 输出结果摘要
5. 再等待人工确认

若本轮修改涉及 TopN / 排序 / 合并逻辑，建议同时补：

- `--evidence-ref topn_slice=file:output/agent_evidence/topn_slice_2025-05-16.json`
- 必要时再加 `--require-evidence regression --evidence regression=pass`

补充：

- 若默认目录中已有最近一次 offline smoke / topn_slice / regression 结构化产物，`promote` 当前会自动发现并把来源写回 `evidence_refs` / `auto_discovered_evidence_refs`
- 若希望固定来源或覆盖自动发现结果，仍建议显式传入 `--evidence-ref`

## 7. 生命周期治理补充（2026-05-04）

本轮将策略生命周期治理固定为“目录职责 + evidence + 人工确认”三段式：

- `strategy_library/generated/` 与 `web/strategy_library/` 都不能作为生产基线来源；前者是候选工作区，后者是 Web 展示/缓存空间。
- 默认 `config/config.ini` 不得指向 `strategy_library/generated/`；需要把候选作为默认策略时，先沉淀到 `strategy_library/validated/` 并保留验证记录。
- 备份提交或清债提交默认排除临时生成策略，除非用户明确要求纳入某个具体策略文件。
- promotion 证据必须能回连到结构化产物：至少包含 validation 或 smoke；涉及 TopN、排序、合并、执行语义时必须补 slice 或 curated regression 证据。
- `validated` 只表示候选已通过最低门槛，不等于 `builtin`；进入 `builtin` 仍需要人工批准和必要文档同步。
- 若自动发现到多个 smoke/slice/regression 产物且无法唯一判定，工具应报告歧义，调用方应显式传 `--evidence-ref`，不能静默选择。

## 8. 何时需要更新本文件

只要出现以下任一变化，本文件必须同步更新：

- `generated / validated / builtin` 目录职责变化
- validation gate 变化
- promotion 审批规则变化
- runtime 自动化工具开始支持新的晋级动作

## 9. 当前状态

当前状态（2026-05-04）：

- 阶段：阶段 1 `Codex-native`
- 本文件定位：R2 边界清单 + 生命周期治理补充
- 当前已下沉到：
  - `docs/agent/CLI_CONTRACT.md`
  - `docs/agent/MCP_CONTRACT.md`
  - `integrations/agent_runtime/promote.py`
- 后续阶段 2 仍需继续补：
  - 更细的证据选择优先级与 client/MCP 消费约定
