# Codex 单策略高速迭代实施计划

Status: implemented; manual A/B pending

Date: 2026-07-27

> Historical implementation record. The current authoring contract is defined by
> `.agents/skills/strategy-research/SKILL.md`, `strategies/templates/README.md`, and
> `strategies/API.md`. The former `template_legacy_1268.py` A/B asset is no longer in the
> active tree and is available only from the Git blob recorded below. Do not use the
> historical file list or phase boundaries in this document as current instructions.

本计划只调整 Codex 默认操作合同、策略模板和文档入口，不新增或修改回测框架能力。

## 1. 目标

项目默认生产流程固定为：

```text
创建一个活动策略文件
-> Codex 自由编写或重写策略代码
-> 使用固定条件运行一次高速回测
-> 读取结果
-> 修改同一个文件并再次回测
-> 所有用户指标满足后立即停止并保留源码
```

优质策略命中率低，因此优化目标是目标达成率、达标迭代次数和总耗时，不是首次生成成功率、策略
解释完整度、候选数量或正式研究治理。

## 2. 已批准边界

本轮不修改：

- `tools/codex_strategy.py` 及底层 backtest worker
- `strategies/static_check.py` 及检查 profile
- `strategies/templates/runtime.py`
- `strategies/factory.py`
- `strategies/authoring/capabilities.py`
- `strategies/authoring/scaffold.py` 和 skeleton
- panel、缓存、行情、交易或净值热路径
- campaign、promotion 和 sealed validation 实现

本轮不新增：

- 第二套迭代 CLI 或自动策略修改器
- candidate id、候选池、campaign 状态或迭代数据库
- 源码 hash 要求、每轮变更记录或自动回滚
- 新指标、新目标 DSL、新 summary 格式或 inspect 命令
- editable zone、文件长度、指标数、条件数或复杂度限制

## 3. 默认操作合同

Codex 维护一个 `strategy_library/generated/<name>.py`。首次建立后，以下条件在整个循环中固定：

- 日期范围
- 数据源和股票池
- engine、费用和组合参数
- 指标定义和阈值
- backtest 命令

每轮直接执行：

```powershell
python tools/codex_strategy.py backtest `
  --module strategy_library.generated.<name> `
  --start-time <yyyymmdd> `
  --end-time <yyyymmdd> `
  [固定参数]
```

独立 draft `check` 只用于定向排错。普通策略不要求先运行 scaffold 或查询 capabilities；需要可选市场、
择时、板块、额外字段、风控或 panel 路径时，Codex 才读取对应 capability、recipe 或框架源码。

Codex 先读取本轮明确输出目录中的 `summary.json`，其它静态详情、阶段、净值、TopN、交易、持仓和
日志按需读取。

结果只有三种处理：

1. **无效**：compile、import、loader、runtime、因果性、schema、信号归属、键、行序或 OHLCV
   不变量失败。修复同一个文件，本轮绩效不计入目标判断。
2. **未达标**：回测有效，但至少一个固定指标未满足。Codex 可以自由修改同一个文件并重新回测。
3. **达标**：回测有效且所有用户指标满足。立即停止并保留当前源码和最终结果。

draft AST error 可能不阻断 CLI。未来数据、标准信号归属、schema 或行情不变量 error 仍会使本轮
无效，即使绩效数字已经达到目标。

用户允许在目标窗口反复优化并接受对应幸存者偏差。普通循环不要求机制解释、一次只改一个因素、
样本外声明、promotion 或 sealed holdout。

## 4. 策略责任

策略只产生：

- 因果特征和中间列
- 与输出索引对齐的 `buy_cond`
- 与输出索引对齐的 `sell_cond`
- `sort_spec` 引用的数值优先级列

Codex 可以自由添加导入、常量、函数、类、指标、统计逻辑、模型和项目公开 API 调用。

框架继续负责：

- 标准信号写入和最终校验
- next-bar 和 A 股可交易性
- TopN 分配
- 现金、持仓、费用和组合风控状态
- 净值和回撤

策略不得读取凭据、启动回测工具或复制框架交易状态机。

## 5. 模板设计

新方案使用 `strategies/templates/iterative_template.py`，只保留：

1. 最小责任边界。
2. 当前框架必需 metadata。
3. 自由的 `build_strategy_signals()` 工作区。
4. 可选 market / timing hook 签名。
5. 固定 runtime 和 `Strategy` 装配。

新模板不包含 Alpha 公式、操作流程、promotion、campaign、hash、editable zone 或复杂度预算。

高上下文方案使用 `strategies/templates/template_legacy_1268.py`。该文件保留历史名称，但已在原始
恢复版上校正当前工具、限制、开关和迭代合同；历史版本仍可从 commit/blob 精确恢复。

`template.py` 继续作为当前可运行参考和回归夹具，不进入主要新旧 A/B。

## 6. 新旧 A/B

A 组使用优化后的高上下文长模板，B 组使用简洁渐进披露模板。两组固定：

- Codex 模型和 reasoning 配置
- 基础 commit
- 用户目标
- 数据、日期、股票池、engine、费用和组合参数
- 工具权限
- 停止条件和迭代/时间预算

每组只维护一个策略文件。实验预算覆盖实际生产长度，建议最多 30 至 50 次回测，或使用相同固定
时间预算。达标时提前停止。

核心记录只有：

- 是否达标
- 达标迭代次数
- 达标总耗时
- 有效和无效回测次数
- 未达标时的最佳目标差距
- 最终收益和回撤

syntax、security、loader、signal alignment 等固定失败夹具属于工程回归，不与策略目标 A/B 混合。
源码相似度、候选数量、source hash、策略叙事和 promotion readiness 不是核心指标。

## 7. 实施阶段

### Phase 0：固定资产

- 保留 `iterative_template.py`、优化后的 `template_legacy_1268.py`、原始 legacy blob 和本计划。
- 每次 A/B 开始时冻结两组输入；允许在不同实验批次之间显式升级模板。

### Phase 1：默认操作合同

- 重写 `.agents/skills/strategy-research/SKILL.md`。
- 更新 `AGENTS.md`，generated 策略迭代不要求额外性能 smoke。
- 默认每轮只运行一次 backtest，并先读 summary。
- campaign 和正式验证移出默认阅读路径。

### Phase 2：模板与索引

- 收敛 `iterative_template.py`。
- 更新模板 README、主 README、handbook 和 agent 文档索引。
- 保留现有 scaffold 和 capability 作为可选兼容工具，不重构实现。

### Phase 3：验证和 A/B

- 运行模板 compile、import、static 和现有 authoring 定向测试。
- 运行一次共享模板变更需要的 `perf_smoke.py`；无热路径变更，不运行 hotpath smoke。
- 使用固定条件执行长迭代新旧 A/B。

## 8. 文件范围

计划内文件：

- `AGENTS.md`
- `.agents/skills/strategy-research/SKILL.md`
- `README.md`
- `docs/README.md`
- `docs/handbook.md`
- `docs/agent/README.md`
- `docs/agent/CODEX_ONLY_WORKFLOW.md`
- `docs/validation/pydantic.md`
- `strategies/templates/iterative_template.py`
- `strategies/templates/ITERATIVE_TEMPLATE_DESIGN.md`
- `strategies/templates/README.md`
- `strategies/templates/AI_STRATEGY_CONTRACT.md`
- `strategies/templates/template_legacy_1268.py`，高上下文 A/B 组
- `tests/test_strategy_template_contract.py`

## 9. 完成定义

- 默认指令只维护一个策略文件。
- 每轮默认只有修改和一次 backtest。
- summary 优先，其余证据按需读取。
- 无效、未达标、达标三种分支明确。
- 所有指标达标后立即停止。
- Codex 可以自由重写整个策略模块。
- 新模板不包含具体 Alpha 观点。
- 普通流程不要求 candidate、campaign、hash、promotion 或 sealed validation。
- 现有高级能力可由 Codex 按需发现，没有新增框架能力。
- 新旧模板均保留并可直接用于可重复 A/B。

## 10. 实施验证

2026-07-27 已完成默认流程、模板、索引和合同测试调整。人工长迭代 A/B 作为后续实验，不属于本次
代码实施的完成门禁。

- `iterative_template.py`：compile、import、Ruff 和 draft authoring check 通过。
- 定向回归：`68 passed`，覆盖 authoring、模板合同和审计入口。
- `template_legacy_1268.py` 的原始恢复基线为 1,268 行，Git blob 为
  `fe9eb189cb89a2889a956cc64a71bd2760ccb5f0`；当前高上下文组在该基线上继续优化。
- `python tools/perf_smoke.py`：通过；compare `0.051s`，baseline `0.054s`，RSS `91.3 MiB`。
- 未修改热路径，因此按计划未运行 `hotpath_smoke.py`。
