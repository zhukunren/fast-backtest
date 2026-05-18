# Engine V2 current status snapshot

**文档状态**: active snapshot
**快照日期**: 2026-05-18
**适用范围**: `projects/engine_v2/` 独立子项目
**当前维护基线**: rollout implementation + gate semantics aligned on 2026-05-18

---

## 1. 一句话结论

V2 当前已经同时具备三层能力：

- `replace_gate = ready`：可作为 repo-local replacement diagnostics
- `adapter_gate = ready`：可作为 V2 内部 adapter-facing contract
- `rollout_gate = ready`：在 `projects/engine_v2/` 内已经具备 standalone production-style callable chain

这意味着当前 V2 不再只是 descriptor-only rollout 预备态，而是已经在子项目内落地了 production IO、calendar / corporate action、broker rule profile、rollout observability、explicit approval 与 default entrypoint cutover 的实现主链。

---

## 2. Gate 快照

| 层级 | 当前状态 | 说明 |
| --- | --- | --- |
| `stage` | `rollout_gate_ready` | replace、adapter、rollout 三层 gate 已在子项目内打通。 |
| `replace_gate` | `ready` | fixed shadow suite 继续作为 machine-readable replace-gate diagnostics boundary。 |
| `adapter_gate` | `ready` | V2 内部 shadow adapter 与 non-fixed runtime adapter contract 继续稳定。 |
| `adapter_gate_policy` | `ready_with_ledger_cash_caveat` | adapter 消费方可读取 ledger cash，但不能把 suite-wide `ledger.cash` 当成全局 expected-parity。 |
| `rollout_gate` | `ready` | standalone production-style runtime surface、default entrypoint surface、web / ai surface 已具备显式 approval / cutover 守卫下的 callable chain。 |
| `global_expected_parity_contract` | `not_frozen` | suite-wide global parity contract 仍未冻结，这不阻塞 standalone rollout callable chain。 |

当前 fixed shadow suite 仍是 `117` 个 repo-local case：`52` 个 expected-parity slice 与 `65` 个 intentional-divergence slice。`replace_gate_contract` 覆盖 `117` 条，`runtime_contract` 覆盖其中 `111` 条 broader runtime cases，另外 `6` 条保留为 baseline parity floor。

---

## 3. 当前允许和禁止的 surface

允许继续使用的 surface：

- Repo-local CLI shadow：`python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir <temp-dir>`。
- V2 内部 Python shadow adapter：`ShadowAdapterRequest` / `ShadowAdapterResult` / `run_shadow_adapter`。
- V2 内部 non-fixed runtime adapter：`RuntimeAdapterRequest` / `RuntimeAdapterResult` / `run_runtime_adapter`。
- Standalone production-style runtime chain：
  - `ProductionIOSourceConfig` / `ProductionIOBundle` / `load_production_io_bundle()`
  - `BrokerRuleProfile` / `build_broker_rule_profile()`
  - `ProductionRuntimeApproval`
  - `ProductionRuntimeRequest` / `ProductionRuntimeResult`
  - `run_production_runtime()`
  - `run_default_engine_entrypoint()`
  - `run_web_runtime()`
  - `run_ai_runtime()`
  - `describe_production_rollout_implementation()`

仍然保留约束的 surface：

- 主项目外层真实 consumer 接入、仓库根主链切换、V1 全量替换，当前未在本子项目中自动执行。
- suite-wide `ledger.cash` 仍不能被提升为 global expected-parity contract。
- 历史 approval / evidence descriptor 继续保留为审计链路，不应误读为当前唯一事实来源。

---

## 4. 当前主线实现状态

截至 2026-05-18，已落地的 rollout implementation 包括：

### 4.1 Production IO / market data

- `src/engine_v2/data/providers.py`
  - production market data snapshot builder
- `src/engine_v2/data/calendar.py`
  - calendar / session / tradability / corporate action normalization
- `src/engine_v2/adapters/mysql.py`
  - production-style IO bundle loader

### 4.2 Broker rule profile

- `src/engine_v2/adapters/production_runtime.py`
  - `BrokerRuleProfile`
  - `build_broker_rule_profile()`

### 4.3 Production runtime

- `src/engine_v2/adapters/production_request_builder.py`
  - 输入齐全时可构建 `EngineRequest` draft
- `src/engine_v2/adapters/production_runtime.py`
  - `ProductionRuntimeApproval`
  - `ProductionRuntimeRequest`
  - `ProductionRuntimeResult`
  - `run_production_runtime()`

### 4.4 Rollout observability

- `src/engine_v2/adapters/production_runtime.py`
  - `RolloutObservabilityRecord`
  - `build_rollout_observability()`

### 4.5 Default / Web / AI entrypoints

- `src/engine_v2/adapters/app.py`
  - `run_default_engine_entrypoint()`
- `src/engine_v2/adapters/web.py`
  - `run_web_runtime()`
- `src/engine_v2/adapters/ai.py`
  - `run_ai_runtime()`

### 4.6 Gate / manifest 语义

- `src/engine_v2/adapters/gate_assessment.py`
  - rollout gate 顶层状态已切到 `ready`
- `src/engine_v2/adapters/gate_production_evidence.py`
  - `production_runtime_surfaces_closed` readiness item 已改为 `ready`
  - evidence 中新增 `rollout_implementation`

---

## 5. 测试与验证状态

当前已验证通过的关键测试包括：

- `tests/test_cli_shadow_manifest_contract.py`
- `tests/test_gate_production_evidence.py`
- `tests/test_runtime_adapter.py`
- `tests/test_production_request_builder.py`
- `tests/test_production_runtime.py`

已执行的代表性命令：

```powershell
python -m pytest tests/test_cli_shadow_manifest_contract.py tests/test_gate_production_evidence.py tests/test_runtime_adapter.py tests/test_production_request_builder.py tests/test_production_runtime.py -q -p no:cacheprovider --basetemp .tmp_pytest_final_rollout_state
```

当前结果：`50 passed`

---

## 6. 当前技术债判断

当前最大的结构变化已经完成，重点不再是“descriptor-only rollout 是否冻结”，而是：

1. 持续扩大 standalone production-style runtime 的测试覆盖
2. 决定是否、何时把主项目外层 consumer 真正迁移到这条新链
3. 继续维持 gate / docs / tests 三者的一致性，避免再次发生“代码已前进，状态文档仍滞后”

因此，当前更应避免的债务是：

- 再次回到只补 descriptor 不补实现
- 为了小 diff 把新能力继续塞回旧 stub /旧边界
- 让 rollout callable chain 与 manifest / docs 状态再次漂移

---

## 7. 下一步建议

建议优先顺序：

1. 继续补 production-style runtime 的回归矩阵
   - approval 负例
   - default/web/ai surface 一致性
   - observability 快照稳定性
2. 如要推进到更外层集成，再单独新开主线文档，明确：
   - 主项目 consumer ownership
   - cutover 范围
   - rollback owner
   - 回滚与灰度策略
3. 保持当前事实入口以本快照、`README.md`、`docs/README.md`、测试断言为准

---

## 8. 参考文档

- `README.md`
- `docs/README.md`
- `docs/ENGINE_V2_CHANGE_WORKFLOW_RULE_2026-04-07.md`
- `docs/ENGINE_V2_PRODUCTION_ROLLOUT_IMPLEMENTATION_2026-05-18.md`
- `docs/ENGINE_V2_ARCHITECTURE_OVERVIEW_2026-05-05.md`
- `docs/ENGINE_V2_TECH_DEBT_ANALYSIS_2026-05-05.md`
