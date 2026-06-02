# Engine V2 Rule Profile Productization Implementation

**文档状态**: active
**创建日期**: 2026-05-18
**主线主题**: 规则生成产品化 / 模板化第一阶段实现

---

## 1. 背景

V2 已经具备：

- `Strategy` 协议，可承接模板约束下的 Codex/template 策略 authoring
- `BrokerRuleProfile`、`TradabilityGuard`、`ExecutionPolicy`、`AccountingPolicy` 等明确边界，可承接模板约束下的规则生成

早期问题在于：

- 规则参数散落在 execution / accounting / adapter 入口里
- 没有统一的规则模板对象
- 没有统一的规则编译入口
- 没有统一的 schema / semantic / compatibility 校验

因此，本主线的目标是把“规则生成”从理念推进成正式第一阶段实现。

---

## 2. 目标

本阶段目标已经收敛为：

1. 建立 `RuleProfileSpec`
2. 建立 `rules/` 领域层
3. 建立模板、校验、catalog、explain、compiler
4. 让 production runtime / request builder 正式消费规则编译结果
5. 取消散装规则兼容入口，走单一主路

---

## 3. 当前主路

当前最干净的规则主路已经收口为：

```text
RuleProfileSpec
  -> compile_rule_profile()
  -> CompiledRuleRuntimeBundle
  -> ProductionRuntimeRequest(compiled_rules=...)
  -> run_production_runtime()
```

当前已经不再保留作为运行主路的中间层：

- `CompiledRuleSet` 中间态
- `build_compiled_rule_runtime_bundle()` 二次转换
- `ProductionRuntimeRequest` 上的散装兼容字段：
  - `execution_policy`
  - `accounting_policy`
  - `broker_rule_profile`

---

## 4. 当前目录结构

当前已落地：

```text
src/engine_v2/rules/
  __init__.py
  models.py
  schema.py
  validators.py
  compiler.py
  templates.py
  catalog.py
  explain.py
  registry.py
  cli.py
  governance.py
```

职责如下：

- `models.py`
  - `TemplateMetadata`
  - `RuleProfileSpec`
  - `BrokerRuleProfile`
  - `CompiledRuleRuntimeBundle`

- `schema.py`
  - section key 定义
  - 允许值范围
  - runtime mode / timing / tif / order type 枚举约束

- `validators.py`
  - `validate_rule_profile_schema()`
  - `validate_rule_profile_semantics()`
  - `validate_rule_profile_compatibility()`

- `compiler.py`
  - `compile_rule_profile()`
  - `build_broker_rule_profile()`

- `templates.py`
  - `build_cn_a_share_cash_v1_template()`
  - `build_cn_a_share_margin_v1_template()`
  - `build_cn_a_share_margin_short_v1_template()`

- `catalog.py`
  - builtin template catalog
  - `get_builtin_rule_template()`
  - `list_builtin_rule_templates()`
  - `list_builtin_rule_templates_by_status()`
  - `list_publishable_rule_templates()`
  - `resolve_rule_profile_spec()`
  - `build_draft_rule_profile()`
  - `approve_rule_profile()`
  - `deprecate_rule_profile()`
  - `bump_rule_profile_version()`

- `explain.py`
  - `summarize_rule_profile()`
  - `diff_rule_profiles()`

- `serialization.py`
  - `serialize_rule_profile()`
  - `deserialize_rule_profile()`
  - `build_rule_profile_snapshot()`
  - `build_rule_profile_approval_event()`
  - `save_rule_profile()`
  - `load_rule_profile()`
  - `save_rule_profile_snapshot()`
  - `save_rule_profile_event()`
  - `build_rule_storage_layout()`

- `registry.py`
  - `build_rule_registry_index()`
  - `list_rule_versions()`
  - `get_latest_rule_version()`
  - `init_rule_repository()`
  - `load_rule_profile_snapshot()`
  - `load_rule_profile_event()`
  - `load_rule_profile_events()`
  - `build_rule_approval_timeline()`
  - `write_rule_release()`
  - `append_rule_approval_event()`

- `governance.py`
  - `RuleRepositoryActor`
  - `build_rule_repository_actor()`
  - `require_rule_release_allowed()`
  - `require_rule_event_allowed()`

- `cli.py`
  - `init-repo`
  - `release-rule`
  - `list-rules`
  - `show-timeline`

---

## 5. RuleProfileSpec 第一版字段域

当前第一版字段域已经冻结为：

- `metadata`
- `market`
- `execution`
- `tradability`
- `fees_taxes`
- `settlement`
- `margin`
- `short_borrow`
- `order_controls`
- `liquidity`
- `observability`
- `compatibility`

这使得 Codex/template、YAML、UI 都可以只生产结构化规则规格，而不直接改引擎代码。

---

## 6. 模板与编译

### 6.1 已落地模板

当前已落地三类模板：

1. `cn_a_share_cash_v1`
2. `cn_a_share_margin_v1`
3. `cn_a_share_margin_short_v1`

当前状态：

- `cash` 模板：已具备编译与 runtime 回归
- `margin` 模板：已具备编译与 runtime 回归
- `margin_short` 模板：已具备编译与 runtime 回归

### 6.2 编译结果

当前 `compile_rule_profile()` 直接返回：

```python
CompiledRuleRuntimeBundle
```

包含：

- `broker_rule_profile`
- `execution_policy`
- `accounting_policy`
- `tradability_guard`
- `run_spec_overrides`
- `observability_config`
- `template_metadata`
- `validation_summary`
- `audit_manifest`

---

## 7. 运行接线状态

当前规则产品化已经正式接上运行主链：

### 7.1 production runtime

- `ProductionRuntimeRequest` 只接受 `compiled_rules`
- `run_production_runtime()` 只从 `CompiledRuleRuntimeBundle` 解析规则对象
- canonical runtime 路径为 `engine_v2.adapters.production.runtime`

### 7.2 production request builder

- `ProductionRequestDraftInput` 只接受 `compiled_rules`
- draft builder 不再要求手工传 execution/accounting/rule profile 三件套

---

## 8. 校验体系

当前已具备三类校验：

1. **Schema validation**
   - 字段存在
   - section key 合法
   - 枚举值合法
   - 数值范围合法

2. **Semantic validation**
   - GTC / limit 组合约束
   - margin enabled/disabled 约束
   - short_borrow enabled/disabled 约束
   - runtime_mode 与规则能力匹配

3. **Compatibility validation**
   - required columns / fields 约束
   - short borrow 启用时必须声明 borrow 字段

---

## 9. 测试状态

当前已落地的规则产品化测试包括：

- `tests/test_rule_profile_authoring_contract.py`
- `tests/test_rule_profile_approval_flow.py`
- `tests/test_rule_profile_compiler.py`
- `tests/test_rule_profile_cli.py`
- `tests/test_rule_profile_repository.py`
- `tests/test_rule_profile_registry.py`
- `tests/test_rule_profile_serialization.py`
- `tests/test_rule_profile_storage.py`
- `tests/test_rule_profile_templates.py`
- `tests/test_rule_profile_schema.py`
- `tests/test_rule_profile_semantics.py`
- `tests/test_rule_profile_catalog.py`
- `tests/test_rule_profile_explain.py`

并且已与 production runtime / request builder 回归联动验证：

- `tests/test_production_runtime.py`
- `tests/test_production_request_builder.py`

其中 `tests/test_production_runtime.py` 已覆盖：

- `cn_a_share_cash_v1` 的 compiled rule runtime 主路
- `cn_a_share_margin_v1` 的杠杆买入行为
- `cn_a_share_margin_short_v1` 的 short-side 执行主路

代表性验证命令：

```powershell
python -m pytest tests/test_rule_profile_serialization.py tests/test_rule_profile_authoring_contract.py tests/test_rule_profile_approval_flow.py tests/test_rule_profile_catalog.py tests/test_rule_profile_compiler.py tests/test_rule_profile_templates.py tests/test_rule_profile_schema.py tests/test_rule_profile_semantics.py tests/test_rule_profile_explain.py tests/test_production_runtime.py tests/test_production_request_builder.py -q -p no:cacheprovider --basetemp .tmp_pytest_rule_serialization
```

当前结果：`51 passed`

---

## 10. 当前达成情况

当前已经达成：

- 规则领域对象已独立成层
- 模板化规则对象已建立
- 三类模板已落地
- 编译器已建立
- 校验器已建立
- catalog / explain 已建立
- runtime / request builder 已改成单规则入口
- 旧兼容入口已移除
- 内置模板已区分 `approved`
- 已具备 publishable catalog 视图
- authoring 产物已被限制为 `draft`
- runtime 面已对 `draft` / `deprecated` 模板加门禁
- 已具备显式发布流 API：
  - `approve_rule_profile()`
  - `deprecate_rule_profile()`
  - `bump_rule_profile_version()`
  - `list_publishable_rule_templates()`
- 已具备持久化 / 审计 API：
  - `serialize_rule_profile()`
  - `deserialize_rule_profile()`
  - `build_rule_profile_snapshot()`
  - `build_rule_profile_approval_event()`
- 已具备文件层 API：
  - `save_rule_profile()`
  - `load_rule_profile()`
  - `save_rule_profile_snapshot()`
  - `save_rule_profile_event()`
  - `build_rule_storage_layout()`
- 已具备规则仓库查询 API：
  - `build_rule_registry_index()`
  - `list_rule_versions()`
  - `get_latest_rule_version()`
  - `load_rule_profile_snapshot()`
  - `load_rule_profile_event()`
  - `load_rule_profile_events()`
  - `build_rule_approval_timeline()`
- 已具备规则仓库操作 API：
  - `init_rule_repository()`
  - `write_rule_release()`
  - `append_rule_approval_event()`
- 已具备规则仓库治理边界：
  - `rule_reviewer` / `rule_admin` 才能写 release
  - release 对象必须是 `approved`
  - release 与审批事件追加必须显式传入 `actor_role`
  - 审批事件与时间线会记录 `actor_role`
  - `rule_viewer` 不能追加审批事件
- 已具备规则仓库 CLI：
  - `engine-v2-rules init-repo`
  - `engine-v2-rules release-rule --actor-role rule_reviewer|rule_admin`
  - `engine-v2-rules list-rules`
  - `engine-v2-rules show-timeline`

这意味着规则产品化已经从“设计目标”进入“第一阶段可用实现”。

---

## 11. 后续目标

下一阶段建议优先做：

1. 多版本规则仓库约束增强
2. 审批事件聚合与时间线查询增强
3. CLI 到上层管理流的接入
4. 再决定是否做 UI / 管理面 / 审批面

### 11.1 Portfolio Rule Productization Extension

2026-05-20 决策：最终目标不是继续追 V1 数值 parity，而是解决 V1 引擎难修改、交易规则不可产品化的问题。因此规则产品化必须从 broker / execution / accounting 扩展到 portfolio construction。

目标：

- `RuleProfileSpec` 增加 `portfolio` section，让 authoring 流程可以在模板约束下生成组合层交易规则。
- 第一阶段只落地最小但真实的产品闭环：`top_n`、`max_positions`、`sizing_method`、`cash_allocation`、`allow_position_expansion`。
- compiler 必须能把 `portfolio` section 编译成 `PortfolioPolicy`，而不是只编译 broker / execution / accounting。
- 不在 `TopNEqualWeightPortfolioPolicy` 中硬塞 V1 兼容分支；新增 portfolio 规则应通过清晰 policy / wrapper 表达。
- 首个内置模板 `cn_a_share_cash_v1` 使用 `max_positions=top_n`，防止组合现金池模型在无槽位约束时不断扩散持仓。

验收：

- schema validation 拒绝未知 portfolio 字段与非法 `max_positions`。
- compiler runtime bundle 暴露 `portfolio_policy`。
- 当已有持仓数达到 `max_positions` 时，新 long intent 应在 portfolio 阶段被拒绝为 `max_positions_reached`，除非同日先有 exit 释放容量。
- root production request builder 后续只从 compiled bundle 获取 portfolio policy，避免 runtime 手写交易规则。

边界：

- 本阶段不实现完整 V1 legacy slot 资金模型。
- 本阶段不实现 interleaved runner；依赖真实 ledger state 的动态规则仍列为后续目标。

执行结果：

- `RuleProfileSpec` 已新增 `portfolio` section。
- `cn_a_share_cash_v1` / margin long-only 模板已声明 `policy=topn_equal_weight`、`top_n=4`、`max_positions=4`、`sizing_method=equal_weight`、`cash_allocation=buying_power_equal_weight`、`allow_position_expansion=false`。
- `compile_rule_profile()` 已把 long-only portfolio section 编译为 `MaxPositionsPortfolioPolicy(TopNEqualWeightPortfolioPolicy(...))`，并在 audit manifest 中输出 portfolio policy 摘要。
- production runtime 构建 `EngineRequest` 时优先使用 compiled bundle 中的 `portfolio_policy`；long-short 模板暂显式标记为 `portfolio_policy=external`，避免用 long-only policy 吞掉 short-side 订单。
- 新增 `MaxPositionsPortfolioPolicy`，当持仓容量已满时拒绝新开仓并记录 `max_positions_reached`；同日 exit 会释放容量，且 wrapper 保留 inner TopN 生成顺序。

验证：

- `python -m pytest tests\test_rule_profile_serialization.py tests\test_rule_profile_authoring_contract.py tests\test_rule_profile_approval_flow.py tests\test_rule_profile_catalog.py tests\test_rule_profile_compiler.py tests\test_rule_profile_templates.py tests\test_rule_profile_schema.py tests\test_rule_profile_semantics.py tests\test_rule_profile_explain.py tests\test_production_runtime.py tests\test_production_request_builder.py tests\test_portfolio_policy.py -q -p no:cacheprovider` -> `74 passed`。

### 11.2 Slot Capacity Semantics

2026-05-20 继续扩展 portfolio DSL：在 `max_positions` 基础上显式描述 slot capacity，而不是恢复 V1 隐式槽位资金模型。

目标：

- `portfolio.entry_capacity_mode=fixed_slots`：持仓容量按固定 slot 计数。
- `portfolio.replacement_policy=exit_releases_slot`：同日 exit 释放 slot 后才允许新 entry 使用容量。
- orders / rejections metadata 必须输出 slot evidence：`slot_capacity_mode`、`replacement_policy`、`max_positions`、`active_position_count_before`、`available_entry_slots_before`。
- compiler audit manifest 必须暴露这两个字段，供 explain / UI / report 使用。

边界：

- 本阶段只做 slot capacity，不做每个 slot 独立现金桶。
- 不改变当前 buying-power equal-weight sizing。

执行结果：

- `RuleProfileSpec.portfolio` 已新增 `entry_capacity_mode` 与 `replacement_policy`。
- 内置 long-only 模板已设为 `entry_capacity_mode=fixed_slots`、`replacement_policy=exit_releases_slot`。
- `MaxPositionsPortfolioPolicy` 已把 slot capacity evidence 写入订单与拒单 metadata。
- compiler audit manifest 已输出 `entry_capacity_mode` 与 `replacement_policy`。

验证：

- `python -m pytest tests\test_portfolio_policy.py tests\test_rule_profile_schema.py tests\test_rule_profile_templates.py tests\test_rule_profile_compiler.py tests\test_production_request_builder.py -q -p no:cacheprovider` -> `38 passed`。

### 11.3 Compiled Portfolio Policy Entry Surface

2026-05-20 继续收口 runtime 入口：long-only production request builder 不再要求调用方手写 `portfolio_policy`，只要 compiled rule bundle 已提供 portfolio policy，就直接从 bundle 构建 `EngineRequest`。

执行结果：

- `PRODUCTION_REQUEST_REQUIRED_INPUTS` 已收敛为 `run_spec / strategy / market_data / compiled_rules`。
- request builder 使用动态 missing-input 检查：compiled bundle 缺少 `portfolio_policy` 时才要求外部 `portfolio_policy`。
- long-only 模板走 `portfolio_policy_source=compiled_rule_runtime_bundle`。
- long-short 模板仍走 `portfolio_policy=external`，直到 short-side portfolio DSL 完成。

验证：

- `python -m pytest tests\test_production_request_builder.py tests\test_production_runtime.py tests\test_rule_profile_approval_flow.py -q -p no:cacheprovider` -> `23 passed`。

### 11.4 Authoring Draft and Explain Coverage for Portfolio Rules

2026-05-20 继续收口规则 authoring 能力：draft、summary、diff 必须覆盖 portfolio section，否则只能生成 broker/execution 规则，不能生成组合层交易规则。

执行结果：

- `resolve_rule_profile_spec()` 已支持 `portfolio` overrides，authoring draft 可以在模板约束下生成 `top_n` / `max_positions` 等组合规则。
- `summarize_rule_profile()` 已输出 portfolio policy、top_n、max_positions、entry capacity 与 replacement policy。
- `diff_rule_profiles()` 已把 `portfolio` 纳入 section diff。
- authoring draft 仍强制保持 `approval_status=draft`，不能直接绕过审批。

验证：

- `python -m pytest tests\test_rule_profile_authoring_contract.py tests\test_rule_profile_explain.py -q -p no:cacheprovider` -> `7 passed`。

### 11.5 Interleaved Runtime Target for Stateful Portfolio Rules

2026-05-20 规则产品化后续目标：组合规则不能长期停留在“一次性全期 sizing”模型，否则模板化 authoring 即使能生成规则，也无法可靠表达依赖真实成交、资金释放、持仓变化的交易规则。

目标：

- portfolio DSL 后续应能表达依赖真实 ledger state 的规则，例如固定持仓容量、卖出释放容量、回款进入 buying power 后再买入、根据实际持仓数量缩量卖出。
- runtime 需要提供 interleaved 执行边界：当日 intents -> portfolio policy -> execution -> accounting -> 下一交易日 context。
- 首阶段以 `run_backtest_v2_interleaved()` 独立 API 落地，不把日循环混入现有 `run_backtest_v2()`。
- 规则模板仍生成 `RuleProfileSpec` / `CompiledRuleRuntimeBundle`，不让 authoring 流程直接生成 runner 或账本代码。

边界：

- 不恢复 V1 隐式槽位资金桶。
- 不在 portfolio policy 内复制 execution/accounting 的真实账本逻辑。
- 不通过关闭 production guard 让结果表面接近 V1。
- 真正增量执行性能优化后续应通过增量 execution/accounting state 协议解决。

执行结果：

- 首阶段 interleaved runtime 已作为独立 `run_backtest_v2_interleaved()` API 落地。
- 规则模板仍只生成 `RuleProfileSpec` / `CompiledRuleRuntimeBundle`，没有让 authoring 流程生成 runner 或账本代码。
- `PortfolioContext` 已能承载真实 ledger 前缀推导出的 cash / pending proceeds / margin state / existing positions，为后续状态依赖型 portfolio 规则提供运行上下文。

验证：

- `python -m pytest tests\test_interleaved_runner.py tests\test_portfolio_policy.py tests\test_runner_pipeline.py -q -p no:cacheprovider` -> `23 passed`。

---

## 12. 完成判定

本阶段可以视为完成，当且仅当：

- `RuleProfileSpec` 已冻结
- `compile_rule_profile()` 已落地
- 至少三类模板已可编译
- production runtime / request builder 已走单入口
- 测试已覆盖 schema / semantic / compatibility / catalog / explain / runtime 接线
