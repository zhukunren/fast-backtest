# Engine V2 execution attempt orchestration split plan

**文档状态**: completed
**创建日期**: 2026-05-01
**适用范围**: `projects/engine_v2/` 独立子项目
**主线类型**: debt-stop / no-behavior refactor

---

## 1. 背景

上一轮已完成 zero / partial fill rejection builder 拆分，`simulator.py` 与 `long_short_simulator.py` 已进一步降到约 `1.27k` / `0.97k` 行。当前执行层剩余明显重复主要集中在 simulate loop orchestration：

- long-only / long-short `simulate()` 入口都重复做了 prepared orders、control interactions、modify ack、initial rejection、executable order 过滤。
- 两边 per-attempt 前置都重复做了 active modify lineage refresh、remaining quantity 计算、attempt order 构造与 attempt metadata 追加。
- 两边循环结束后都重复做了 pending control terminal rejection / ack 收尾。

这些骨架不承载 fill、funding、borrow、maintenance 具体语义，适合继续做无行为拆分。

---

## 2. 目标

1. 将 simulate 入口准备、per-attempt 前置 lineage/metadata 处理、terminal control-order 收尾拆到独立 orchestration 模块。
2. 保持 `LongOnlyNextOpenExecutionPolicy` 与 `LongShortNextOpenExecutionPolicy` 外部行为不变。
3. 保持 execution targeted tests、manifest gate 与 all-case shadow smoke 不变。
4. 让两个 simulator 主文件进一步收敛为 instrument-specific execution state transition 与 fill semantics。

---

## 3. 本轮范围

- 新增 `src/engine_v2/execution/attempt_orchestration.py`。
- 迁移 shared dataclass / mixin：
  - simulation input preparation
  - runtime attempt state bookkeeping
  - per-attempt preparation
  - terminal pending control rejection finalize
- 调整 `simulator.py`、`long_short_simulator.py` 接入新 mixin。
- 更新当前状态与 docs index。

---

## 4. 非目标 / 不做项

- 不改 candidate bar lookup、fill quantity、orderbook pricing、cash / margin、borrow / locate、maintenance closeout 或 rejection semantics。
- 不改 manifest schema、shadow case、gate policy。
- 不打开 rollout。

---

## 5. 涉及文件

- `src/engine_v2/execution/attempt_orchestration.py`
- `src/engine_v2/execution/simulator.py`
- `src/engine_v2/execution/long_short_simulator.py`
- `docs/ENGINE_V2_EXECUTION_ATTEMPT_ORCHESTRATION_SPLIT_PLAN_2026-05-01.md`
- `README.md`
- `docs/README.md`
- `docs/ENGINE_V2_CURRENT_STATUS_2026-04-25.md`

---

## 6. 分步计划

1. 建立 `attempt_orchestration.py`，迁移 shared orchestration dataclass / mixin。
2. 调整 `simulator.py` 与 `long_short_simulator.py` 接入 mixin，清理重复骨架。
3. 跑 `py_compile`、`tests/test_execution_policy.py`、manifest gate 与 shadow CLI smoke。
4. 更新文档进度、验证记录和完成状态。
5. 提交保存本轮清债。

---

## 7. 实施进度

- [x] 计划文档落盘。
- [x] `attempt_orchestration.py` 拆分完成。
- [x] `simulator.py` / `long_short_simulator.py` 接入 mixin 完成。
- [x] 文档入口更新完成。
- [x] 验证完成。

---

## 8. 验证记录

已完成：

```powershell
New-Item -ItemType Directory -Force .tmp_pycache | Out-Null
$env:PYTHONPYCACHEPREFIX=(Resolve-Path '.tmp_pycache').Path
python -m py_compile src/engine_v2/execution/attempt_orchestration.py src/engine_v2/execution/simulator.py src/engine_v2/execution/long_short_simulator.py tests/test_execution_policy.py tests/test_cli_shadow.py
python -m pytest tests/test_execution_policy.py -q
python -m pytest tests/test_cli_shadow.py::test_shadow_suite_manifest_summarizes_coverage_contract -q -p no:cacheprovider --basetemp=tmp_pytest_attempt_orchestration_gate2
$env:PYTHONPATH=(Resolve-Path 'src').Path
python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir tmp_shadow_smoke_attempt_orchestration_20260501_b
@'
import importlib.util
from pathlib import Path

module_path = Path("tests/test_cli_shadow.py").resolve()
spec = importlib.util.spec_from_file_location("test_cli_shadow_module", module_path)
module = importlib.util.module_from_spec(spec)
assert spec.loader is not None
spec.loader.exec_module(module)
module.test_shadow_suite_manifest_summarizes_coverage_contract(
    Path("tmp_shadow_manifest_attempt_orchestration_manual5")
)
'@ | python -
```

结果：

- `py_compile` 通过。
- `python -m pytest tests/test_execution_policy.py -q -p no:cacheprovider` 通过，`66 passed`。
- `python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir tmp_shadow_smoke_attempt_orchestration_20260501_b` 通过，all-case shadow smoke `unexpected_diffs=0`。
- `tests/test_cli_shadow.py::test_shadow_suite_manifest_summarizes_coverage_contract` 在当前 Windows / sandbox 环境下仍会卡在 pytest tmpdir session cleanup 的 `PermissionError`；已改为直接 import 并调用该测试函数，对 `tmp_shadow_manifest_attempt_orchestration_manual5/shadow_suite_manifest.json` 完成同一组断言，结果通过。

---

## 9. 风险与遗留项

- 新模块会依赖 `_ResolvedOrderAttempt` shape、order-control helper 与 metadata builder；需要避免循环依赖，并保持 attribute contract 不变。
- long-short subclass 仍依赖 long-only mixin surface；本轮只抽 shared orchestration，不重排继承语义。
- 若 shadow smoke 漂移，必须先回到 orchestration split 边界排查，不能顺手改 execution semantics。

---

## 10. 完成状态

已完成，等待提交。
