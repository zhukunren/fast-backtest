# Engine V2 execution control event metadata split plan

**文档状态**: completed
**创建日期**: 2026-05-03
**适用范围**: `projects/engine_v2/` 独立子项目
**本轮性质**: debt-stop / no-behavior control-order metadata split / rollout remains closed

---

## 1. 背景

前序清债已将 pending-GTC control-order selection、modify handling 与部分 ack event 构造迁入 `src/engine_v2/execution/order_control.py`，但 `src/engine_v2/execution/simulator.py` 仍保留 control terminal rejection、replace / cancel ack event 与 priority metadata 构造。它们属于 control-order metadata glue，不应继续留在 long-only simulator 主文件中。

本轮只做无行为拆分：把这些控制订单事件 / rejection metadata 构造迁回 `order_control.py` 的 `LongOnlyOrderControlMixin`，保持 public API、shadow manifest、execution behavior 与 rollout gate 不变。

---

## 2. 目标

- 将 `_priority_metadata_from_order()` 迁入 `LongOnlyOrderControlMixin`。
- 将 `_build_control_terminal_rejection()` 迁入 `LongOnlyOrderControlMixin`。
- 将 `_build_control_ack_event()` 迁入 `LongOnlyOrderControlMixin`。
- 保持 `LongOnlyNextOpenExecutionPolicy` 与 `LongShortNextOpenExecutionPolicy` 行为不变。
- 继续保持 production / default / Web / AI / main-project surfaces 关闭。

---

## 3. 非目标 / 不做项

- 不修改 pricing、fill quantity、cash / margin、borrow / locate、maintenance closeout 逻辑。
- 不调整 order interaction selection 语义。
- 不新增或修改生产 descriptor，不打开 approval / rollout / default entrypoint。
- 不重写测试断言的业务语义，只补必要导入 / focused 验证。

---

## 4. 涉及文件

- `projects/engine_v2/src/engine_v2/execution/order_control.py`
- `projects/engine_v2/src/engine_v2/execution/simulator.py`
- `projects/engine_v2/tests/test_execution_policy.py`
- `projects/engine_v2/README.md`
- `projects/engine_v2/docs/README.md`
- `projects/engine_v2/docs/ARCHIVE_INDEX.md`
- `projects/engine_v2/docs/ENGINE_V2_CURRENT_STATUS_2026-04-25.md`
- `projects/engine_v2/docs/ENGINE_V2_EXECUTION_CONTROL_EVENT_METADATA_SPLIT_PLAN_2026-05-03.md`

---

## 5. 分步计划

1. 迁移 control event / rejection metadata helper 到 `order_control.py`。
2. 删除 `simulator.py` 中对应方法与不再需要的 import。
3. 运行 focused execution policy tests，确认控制订单行为未漂移。
4. 更新 README / docs 入口与当前状态快照。
5. 记录验证结果并提交。

---

## 6. 实施进度

- [x] 用户同意回到清债。
- [x] 迁移 control event / rejection metadata helper。
- [x] 执行 focused 验证。
- [x] 更新文档入口与当前状态。
- [x] 提交本轮清债。

---

## 7. 验证记录

已执行：

```powershell
python -B -m py_compile src\engine_v2\execution\order_control.py src\engine_v2\execution\simulator.py src\engine_v2\execution\long_short_simulator.py
```

结果：通过，无输出。

```powershell
python -B -c "from pathlib import Path; files=['src/engine_v2/execution/order_control.py','src/engine_v2/execution/simulator.py','src/engine_v2/execution/long_short_simulator.py','src/engine_v2/execution/attempt_orchestration.py','tests/test_execution_policy.py','tests/test_cli_shadow.py']; [compile(Path(f).read_text(encoding='utf-8'), f, 'exec') for f in files]; print('syntax ok')"
```

结果：通过，输出 `syntax ok`。

```powershell
python -B -m pytest tests/test_execution_policy.py -q -p no:cacheprovider --basetemp .tmp_pytest_control_event_metadata_execution
```

结果：`66 passed, 132 warnings in 0.81s`。

```powershell
python -B -m pytest tests/test_cli_shadow.py::test_shadow_suite_manifest_summarizes_coverage_contract -q -p no:cacheprovider --basetemp .tmp_pytest_control_event_metadata_gate
```

结果：`1 passed, 2 warnings in 98.01s`。

---

## 8. 风险与回滚

- 风险集中在 pending-GTC replace / cancel ack event 与 terminal rejection metadata 字段保持一致。
- 回归重点为 `tests/test_execution_policy.py` 中 control-order cases 与 shadow suite manifest。
- 若验证失败，回退本轮 helper 迁移，不改变任何 production / rollout descriptor。

---

## 9. 完成状态

已完成。

- `_priority_metadata_from_order()` 已迁入 `LongOnlyOrderControlMixin`。
- `_build_control_terminal_rejection()` 已迁入 `LongOnlyOrderControlMixin`。
- `_build_control_ack_event()` 已迁入 `LongOnlyOrderControlMixin`。
- `LongOnlyNextOpenExecutionPolicy` 继续通过 mixin 暴露相同 helper surface，`attempt_orchestration.py` 调用点不变。
- `simulator.py` 从约 `910` 行降到约 `749` 行。
- production / default / Web / AI / main-project surfaces 继续关闭。
