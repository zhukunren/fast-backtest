# Engine V2 Adapter Structure Cleanup Implementation

**文档状态**: active
**创建日期**: 2026-05-18
**主线主题**: adapter 边界收口、规则 runtime 命名同步与 gate 子包拆分

---

## 1. 背景

V2 当前核心结构已经合理：核心 pipeline 位于 `api/runner.py`，领域能力分布在 `domain / execution / portfolio / accounting / analytics / data / strategy / rules`，外部接入集中在 `adapters`。

本轮要处理的是剩余结构漂移：

- `BrokerRuleProfile` 已迁入 `rules/models.py`，但部分文档仍描述为 adapter 侧能力。
- runtime 主路已经是 `CompiledRuleRuntimeBundle`，但部分 manifest / metadata / 测试命名仍保留 `compiled_rule_set`。
- `adapters/` 包同时承载 shadow、production、gate、evidence、web 等入口，长期会继续变胖。

---

## 2. 本轮目标

1. 同步当前事实：
   - `BrokerRuleProfile` 属于 `rules` 领域层。
   - runtime 规则入口命名统一为 `compiled_rule_runtime_bundle`。
2. 拆出 production adapter 子包：
   - 新增 `src/engine_v2/adapters/production/`。
   - 将 production runtime、request builder、IO loader、app/web entrypoint 移入 production 子包。
3. 保持兼容导出：
   - 顶层 `engine_v2.adapters` 继续导出既有 public API。
   - 旧模块路径保留为薄 wrapper，降低当前回归面。
4. 拆出 gate adapter 子包：
   - 新增 `src/engine_v2/adapters/gates/`。
   - 将 gate assessment 与 production gate evidence 移入 gates 子包。

---

## 3. 非目标

- 本轮不拆 shadow 子包。
- 本轮不改变 runtime 行为。
- 本轮不迁移主项目外层 consumer。

---

## 4. 实施顺序

1. 更新文档入口。
2. 同步 `compiled_rule_runtime_bundle` 命名。
3. 建立 `adapters/production/` 子包。
4. 将 production 实现迁入子包，旧模块改为 wrapper。
5. 更新测试断言与 gate evidence 断言。
6. 跑 production runtime、request builder、gate evidence 与 rule productization 回归。
7. 第二阶段拆出 `adapters/gates/` 子包。
8. 更新 gate canonical imports 与文档。
9. 跑 gate / manifest / runtime 回归。

---

## 5. 当前进度

- [x] 建立本实施文档。
- [x] 同步规则 runtime 命名。
- [x] 拆出 production adapter 子包。
- [x] 更新测试。
- [x] 完成 targeted 回归。
- [x] 拆出 gate adapter 子包。
- [x] 完成 gate targeted 回归。

---

## 6. 当前结果

本轮已完成：

- production adapter canonical 路径已迁到 `src/engine_v2/adapters/production/`。
- 旧路径保留为 wrapper：
  - `engine_v2.adapters.production_runtime`
  - `engine_v2.adapters.production_request_builder`
  - `engine_v2.adapters.mysql`
  - `engine_v2.adapters.app`
  - `engine_v2.adapters.web`
- 2026-06-02 后旧生成 surface 已删除，不再保留对应的 adapter 兼容 wrapper。
- `ProductionRolloutImplementation` 入口路径已同步到 production 子包。
- 规则 runtime 入口命名已同步为 `compiled_rule_runtime_bundle`。
- `BrokerRuleProfile` 当前事实已同步为 `rules` 领域层对象。

验证命令：

```powershell
python -m pytest tests/test_production_runtime.py tests/test_production_request_builder.py tests/test_gate_production_evidence.py tests/test_cli_shadow_manifest_contract.py tests/test_runtime_adapter.py -q -p no:cacheprovider --basetemp .tmp_pytest_adapter_structure2
```

当前结果：`57 passed`

---

## 7. 第二阶段目标：Gate 子包

本阶段目标：

- canonical gate assessment 路径迁到 `engine_v2.adapters.gates.assessment`。
- canonical production gate evidence 路径迁到 `engine_v2.adapters.gates.production_evidence`。
- 旧路径保留 wrapper：
  - `engine_v2.adapters.gate_assessment`
  - `engine_v2.adapters.gate_production_evidence`
- 不改变 manifest 字段语义。

验证命令：

```powershell
python -m pytest tests/test_gate_production_evidence.py tests/test_cli_shadow_manifest_contract.py tests/test_cli_shadow_selectors.py tests/test_runtime_adapter.py tests/test_production_runtime.py tests/test_production_request_builder.py -q -p no:cacheprovider --basetemp .tmp_pytest_gate_structure
```

当前结果：`70 passed`
