# Agent 指南（去重版）

本文件只保留**代理执行需要的规则与注意事项**，避免与 `docs/handbook.md` 重复。
系统概览与配置细节请优先参考：
- `docs/handbook.md`
- `docs/README.md`（文档索引）

---

## 1. 代码风格与命名

- Python 4 空格缩进，UTF-8 文件
- 避免日志中使用 emoji（Windows 控制台编码风险）
- 使用 `snake_case`；文件名尽量描述性

---

## 2. 确定性要求

- 所有文件列表必须排序：`sorted(os.listdir(...), key=str.casefold)`
- 任何 `shift()`/rolling 之前必须按 `trade_date` 排序
- Codex 策略生产能力优先：模板、具体策略、能力注册/脚手架、策略检查与专项测试不受文件长度、
  圈复杂度、指标数或条件数棘轮限制
- draft 可以把 authoring 或运行问题作为反馈继续迭代，但未来数据、schema、信号归属以及键、行序和
  OHLCV 不变量错误会使本轮回测无效，即使绩效达标也不得保存为合格结果；研究合同只在用户明确要求
  promotion / sealed validation 时进入任务

---

## 3. 测试与回归建议

### 本轮常驻运行时重构的临时执行节奏

- 用户于 2026-09-09 授权代码优先、开发期精简验收；执行入口为
  `docs/architecture/V1_RESIDENT_RUNTIME_LUNA_EXECUTION_PLAN_2026-09-09.md`，按 L00–L21 工作包推进。
- 本轮先运行规划器，但不默认 `--execute`：每任务做 G0 定向验证，真实消费者/策略变更做 G1，
  集成点做 G2 的 27 个 Web 策略 exact 与逐项真实性能非回退。quick 按计划集成点运行，不每个小补丁重复。
- 下述完整作者门禁及完整质量、coverage、类型、前端和 release 验收集中到 L21；只是延后执行，
  不删除或跳过覆盖、不降低门槛、不改变 required CI，也不把未知路径当作免验。
- 旧 R0/R3 的前置性能校准和 1.5x/2.0x 收益闸门不再阻塞编码；缺资源记录待验，不能关闭内存保护或声称通过。
- 金融语义、因果性、输入/输出不变量始终有效。L21 收口后结束本段临时节奏，恢复以下日常规则。

### 日常规则与最终验收要求

- 本地默认先运行 `python tools/verify_changed.py`；它按 `config/change-impact.json` 输出并可执行改动面相关的
  最小充分验证。未知路径 fail closed，不能把未分类改动当作无需验证。
- 修改合并/交易逻辑后，必须提供**可复现验证**
- generated 策略源码的普通迭代以本轮真实目标回测为验证，不要求额外运行性能 smoke
- 修改策略模板、scaffold、authoring capability、策略公共 API、静态检查、Codex 策略工具或作者文档时，
  必须运行 `python tools/llm_authoring_gate.py`。该门禁必须持续覆盖 rule/factor/panel scaffold、六个
  canonical `codex_strategy` 命令、结构化 backtest 产物和 offline 引擎链，不得在未来版本中删除、
  跳过或用单个策略 compile/backtest 替代
- 修改模板、authoring 公共实现、框架代码或架构后必须通过规划器运行本地快速性能诊断：
  ```
  python tools/perf_smoke.py --quick
  ```
- 若改动触及热路径、行情切片、缓存、状态机、净值、批量调度或 panel 路径，还需补充：
  ```
  python tools/hotpath_smoke.py --quick
  ```
- `--quick` 只验证命令和测量链，不构成性能回退证明；canonical baseline 比较由 CI/release 的默认协议完成。
- 推荐固定日期切片对比：
  ```
  python tools/check_topn_slice.py --date 2025-05-16 --top 10
  ```
- 无 DB 时优先跑离线 smoke：
  ```
  python tests/test_offline_smoke.py
  ```

- 完整 `full_quality_gate`、覆盖率、类型、前端全量测试和 release/D4 证据默认在 CI 或正式发布流程运行；
  本地仍可按需显式执行，不能用本地规划器替代 required CI。

---

## 4. 配置与安全

- 秘钥与密码不要提交到 git
- `CLEAR_ALL_TABLES=1` 现仅清理 `config.paths.*` 输出目录内的 CSV/XLSX（更安全）
- `require_next_bar=0` 仅放行缺行情/缺 next_bar（记录告警），但仍会过滤停牌/无量与涨跌停

---

## 5. 文档更新规则

文档变更时需同步更新：
- `docs/README.md`（索引）
- 如涉及使用方式，更新 `README.md`
- 如涉及验证/协议，更新 `docs/validation/pydantic.md`

---

## 6. 快速指引

完整项目与流程说明在：
- `docs/handbook.md`
  - 控制台 TAG 汇总与日志细节说明也在该文档
- 变更到验证命令的路由表在 `docs/CHANGE_RECIPES.md`

Codex 策略研究：

- 用户明确要求批量生成、参数扫描或数万/百万次回测时，先读
  [批量作者合同](projects/strategy_lab/AUTHORING.md)；仓库内子项目
  [Strategy Lab](projects/strategy_lab/README.md) 提供可复用工具、模板、约束和恢复流程。
  普通单策略迭代继续使用下述作者入口，金融语义和不变量要求相同。
- 技能入口 `.agents/skills/strategy-research/SKILL.md` 只负责路由到作者资料。
- 默认流程与停止条件统一维护在 `strategies/templates/README.md`。
- 唯一作者合同为 `strategies/templates/CONTRACT.md`；完整能力目录为 `strategies/templates/CAPABILITIES.md`。
- 选定能力后按需读取同目录 `reference/` 或对应源码，保留本指南第 2 节的金融语义与不变量要求。
