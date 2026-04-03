# 启动链优化与包边界瘦身执行计划（2026-04-03）

本文档用于跟踪本轮两项连续改造：

1. 清理 `backtest/allocation`、`backtest/netvalue` 等包级聚合导入，收口为懒加载边界，降低冷启动成本
2. 削减 `core/schema.py`、`core/validation.py`、`core/models.py` 一带的启动热点，避免在默认关闭校验/JIT时仍付出重型导入成本

目标：

- 让 `import backtest.portfolio_runner` 不再因为 `backtest/allocation/__init__.py`、`backtest/netvalue/__init__.py` 的 eager import 把整条子系统一次性加载进来
- 让 `core.schema` 在默认 `PYDANTIC_VALIDATE=0` 时不再连带导入 `pydantic` 与 `core.models`
- 让 `NET_VALUE_JIT=0` / `STATE_MACHINE_JIT=0` 时，普通回测不再为 numba 路径支付任何额外导入成本
- 保持公开 API 名称不变，但把实现切到延迟解析，便于后续继续拆包和缩短冷启动

约束：

- 不保留只为历史聚合导入副作用存在的兼容壳
- 每完成一个阶段，先通过该阶段测试，再进入下一阶段
- 每个阶段完成后，必须更新本文档

---

## 审计结论

本轮启动热点审计基于以下命令：

```powershell
python -X importtime -c "import backtest.portfolio_runner"
python -X importtime -c "import core.schema"
```

当前主要问题：

1. `backtest/allocation/__init__.py`
   - 当前直接 eager import `allocator`、`segment`、`trade_extraction`
   - `importtime` 显示 `backtest.allocation` 导入耗时约 `167ms`
2. `backtest/netvalue/__init__.py`
   - 当前直接 eager import `merge`、`plot`、`positions`、`result`
   - 这会在非必要场景下提前加载 `positions.py`
3. `core.schema.py`
   - 顶层直接 import `core.validation`
   - `core.validation.py` 又直接 import `pydantic` 与 `core.models`
   - `importtime` 显示 `core.schema` 总导入耗时约 `535ms`，其中 `core.validation` 约 `139ms`，`core.models` 约 `103ms`
4. `core.models.py`
   - 顶层构造大量 Pydantic 模型；在默认关闭校验时，这部分启动成本完全没有必要
5. `backtest/netvalue/positions.py` / `core.trade_state_machine.py` / `core.returns_calculator.py`
   - 本轮前半段已把 JIT 路径改为按需懒加载，证明这条路线有效；当前还需要继续把包级导入与校验导入做同样的“默认不加载”

---

## 阶段总览

| 阶段 | 状态 | 目标 | 主要落点 | 进入下一阶段前的验证 |
| --- | --- | --- | --- | --- |
| Phase 0 | completed | 落盘计划并冻结范围 | `docs/architecture/STARTUP_IMPORT_AND_BOUNDARY_SLIMMING_PLAN_2026-04-03.md` | 文档创建完成 |
| Phase 1 | completed | 将 allocation / netvalue / evaluation 包级导出改为懒加载，减少冷启动装载 | `backtest/allocation/__init__.py` `backtest/netvalue/__init__.py` `backtest/evaluation/__init__.py` `tests/` | import/package 边界回归 |
| Phase 2 | completed | 延迟加载 pydantic validation 链，进一步压缩启动热点 | `core/validation.py` `tests/` | schema/validation 回归 |
| Phase 3 | completed | 刷新基线、同步文档并做最终回归 | `README.md` `docs/README.md` `docs/architecture/README.md` `docs/architecture/CURRENT_ARCHITECTURE.md` `docs/handbook.md` `docs/validation/pydantic.md` `tools/perf_baseline.json` | perf/import 回归 |

---

## Phase 0 - 计划与范围冻结

状态：completed

输出：

- 建立本文档
- 冻结“包级懒加载 + pydantic/validation 启动链优化”的范围

验证：

- 无代码测试；以文档落盘为准

---

## Phase 1 - 包级聚合导入懒加载

状态：completed

问题：

- `backtest/allocation/__init__.py`、`backtest/netvalue/__init__.py`、`backtest/evaluation/__init__.py` 在导入包名时就立即装载重模块
- 这种写法虽然方便，但会把很多非当场需要的实现一起带入启动链，降低 CLI / smoke / AI 批跑的冷启动性能

执行项：

1. 将上述包级 `__init__.py` 改为 `__getattr__` 惰性导出
2. 保持现有公开导出名不变，避免无意义改调用点
3. 增加测试守卫，冻结“包级导出改为懒加载、但 API 名称保持稳定”的边界

验收标准：

- `import backtest.allocation` / `import backtest.netvalue` / `import backtest.evaluation` 不再立即加载对应重子模块
- 通过包级名称访问导出函数/类型时，仍能正常解析
- import boundary 测试可阻止重新回到 eager import

阶段测试：

```powershell
python -m pytest tests/test_import_boundaries.py tests/test_runtime_cache_boundaries.py tests/test_net_value_merge.py tests/test_run_modes.py -q
```

完成记录：

- `backtest/allocation/__init__.py` 已改为 `__getattr__` 惰性导出，保留 `build_trade_segments` / `load_candidate_signals` / `extract_trade_segment` / `build_all_trade_segments` 公开名不变
- `backtest/netvalue/__init__.py` 已改为 `__getattr__` 惰性导出，避免在包导入时立即加载 `merge` / `positions` / `plot`
- `backtest/evaluation/__init__.py` 已改为 `__getattr__` 惰性导出，避免在包导入时立即加载 `assess`
- 已补 `tests/test_import_boundaries.py` 守卫：
  - 纯 `import backtest.allocation|netvalue|evaluation` 时，不得提前加载重子模块
  - 访问包级公开导出名时，仍应正确触发延迟解析
- importtime 观察值已明显下降：
  - `import backtest.allocation` 约 `3.6ms`
  - `import backtest.netvalue` 约 `3.9ms`
  - 相比审计前 `backtest.allocation` 约 `167ms` 的包导入链，冷启动开销已大幅下降

验证结果：

- `python -m pytest tests/test_import_boundaries.py tests/test_runtime_cache_boundaries.py tests/test_net_value_merge.py tests/test_run_modes.py -q` -> `38 passed`

---

## Phase 2 - validation / pydantic 启动链瘦身

状态：completed

问题：

- `core.schema` 当前只要被导入，就会经由 `core.validation` 连带导入 `pydantic` 与 `core.models`
- 但默认情况下 `PYDANTIC_VALIDATE=0`，绝大多数运行根本不会真的执行这些校验
- 这属于典型“功能可选，但成本强制支付”的启动债务

执行项：

1. 让 `core.validation.py` 改为按需导入 `pydantic` 与 `core.models`
2. 如有必要，让 `core.schema.py` 的 validation hook 也改为懒解析
3. 增加守卫测试，冻结“校验关闭时不得触发重型加载器”的边界
4. 用 `importtime` / `perf_smoke` 对比确认收益

验收标准：

- 默认校验关闭时，`import core.schema` 不再触发 pydantic/model 重导入链
- 仍保留校验开启时的正确行为
- importtime 与 perf baseline 有可见改善

阶段测试：

```powershell
python -m pytest tests/test_returns_calculator.py tests/test_runtime_cache_boundaries.py tests/test_import_boundaries.py -q
python -X importtime -c "import core.schema"
python tools/perf_smoke.py --update-baseline
python tools/perf_smoke.py
```

完成记录：

- `core/validation.py` 已删除顶层对 `pydantic` 与 `core.models` 的直接 import，改为在真正执行 `_validate_records()` 时按需解析
- 新增 `_get_pydantic_validation_error_cls()` 与 `_get_model_cls()` 懒加载缓存；默认校验关闭时，`import core.schema` 不再触发 Pydantic 模型链
- 已补 `tests/test_import_boundaries.py` 守卫：
  - 默认 `import core.schema` 时，不得提前加载 `core.models` / `pydantic`
  - 开启 `PYDANTIC_VALIDATE=1` 并实际执行校验后，才应加载 `core.models` / `pydantic`
- importtime 改善明显：
  - 审计前：`import core.schema` 约 `534.8ms`，其中 `core.validation` 约 `139.1ms`，`core.models` 约 `103.5ms`
  - 完成后：`import core.schema` 约 `384.0ms`，其中 `core.validation` 约 `4.6ms`
  - `import backtest.portfolio_runner` 约从 `590.9ms` 降到 `441.1ms`

验证结果：

- `python -m pytest tests/test_returns_calculator.py tests/test_runtime_cache_boundaries.py tests/test_import_boundaries.py -q` -> `27 passed`
- `python -X importtime -c "import core.schema"` -> `core.validation ~4.6ms`
- `python -X importtime -c "import backtest.portfolio_runner"` -> `~441.1ms`

---

## Phase 3 - 基线、文档与最终回归

状态：completed

执行项：

1. 更新 `README.md`、`docs/README.md`、`docs/architecture/README.md`、`docs/architecture/CURRENT_ARCHITECTURE.md`、`docs/handbook.md`
2. 记录新的 artifact / import / validation 启动链口径
3. 刷新性能基线并执行最终回归

阶段测试：

```powershell
python -m pytest tests/test_import_boundaries.py tests/test_runtime_cache_boundaries.py tests/test_net_value_merge.py tests/test_run_modes.py tests/test_returns_calculator.py -q
python tests/test_offline_smoke.py
python tools/perf_smoke.py
```

完成记录：

- 已更新 `README.md`、`docs/README.md`、`docs/architecture/README.md`、`docs/architecture/CURRENT_ARCHITECTURE.md`、`docs/handbook.md`、`docs/validation/pydantic.md`
- 文档现已统一说明：
  - `backtest.allocation` / `backtest.netvalue` / `backtest.evaluation` 包级导出已切为懒加载
  - `core.validation.py` 仅在 `pydantic_validate=1` 且实际执行校验时才加载 `pydantic` / `core.models`
  - 新执行记录位于 `docs/architecture/STARTUP_IMPORT_AND_BOUNDARY_SLIMMING_PLAN_2026-04-03.md`
- 已刷新 `tools/perf_baseline.json`
  - 新 baseline `elapsed_sec=0.5880s`
  - 内层 profile `elapsed_sec=0.1183s`
  - `stage_timings_sec` 继续稳定包含 `backtest_all_stocks / run_signal_pipeline / build_trade_segments / merge_net_value`
- 已完成最终回归与 smoke，确认本轮启动链优化与边界瘦身稳定

验证结果：

- `python -m pytest tests/test_import_boundaries.py tests/test_runtime_cache_boundaries.py tests/test_net_value_merge.py tests/test_run_modes.py tests/test_returns_calculator.py -q` -> `42 passed`
- `python tools/perf_smoke.py --update-baseline` -> `baseline updated`
- `python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`
- `python tools/perf_smoke.py` -> `within tolerance`

---

## 进度日志

| 时间 | 阶段 | 状态变更 | 摘要 | 验证 |
| --- | --- | --- | --- | --- |
| 2026-04-03 | Phase 0 | completed | 创建启动链优化与包边界瘦身计划，冻结懒加载与 validation 启动链优化范围 | 文档落盘 |
| 2026-04-03 | Phase 1 | completed | allocation / netvalue / evaluation 包级导出已切到懒加载；纯包导入不再提前装载重子模块 | `38 passed` |
| 2026-04-03 | Phase 2 | completed | validation 链已改为按需加载；`import core.schema` 不再默认拉起 pydantic/core.models，`portfolio_runner` 冷启动进一步缩短 | `27 passed` + `importtime improved` |
| 2026-04-03 | Phase 3 | completed | 文档与 baseline 已同步刷新，最终回归 / offline smoke / perf smoke 全部通过 | `42 passed` + `offline_smoke/perf_smoke OK` |
