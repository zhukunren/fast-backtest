# Core 公共边界与 Schema 分层计划（2026-04-03）

本计划承接 `docs/architecture/STARTUP_IMPORT_AND_BOUNDARY_SLIMMING_PLAN_2026-04-03.md`，只覆盖本轮用户确认继续推进的两项工作：

1. 继续收紧 `core/__init__.py` 一类高扇出入口，避免 package facade 在冷启动时拉起重模块
2. 将 `core.schema` 拆为“轻量契约层”与“DataFrame 规范化层”，去掉 `core.schema` 对 `pandas` 的强耦合

目标：

- `import core` 保持极轻，只有访问公开名时才解析对应实现
- `import core.schema` 只加载 schema 常量、排序契约与轻量 helper，不再导入 `pandas`
- DataFrame 规范化逻辑集中到独立重模块，边界清晰，便于后续继续拆出 price/signal/trade 三条流水线
- 通过测试冻结导入边界，避免后续重构时重新回到 eager import

约束：

- 不为历史导入路径保留兼容壳；仓库内调用点一并迁移
- 每完成一个阶段，先运行该阶段测试，再进入下一阶段
- 每完成一个阶段，都要更新本文档状态与验证结果

---

## 审计结论

本轮开始前的事实：

1. `core/__init__.py`
   - 先前仍 eager import `runtime_cache` / `strategy_spec` / `execution_policy`
   - 已确认为高扇出冷启动热点
2. `core/schema.py`
   - 当前同时承担：
     - schema attrs / sort spec helper / schema contract
     - `normalize_signal_frame` / `normalize_price_frame` / `normalize_trade_output`
   - 顶层直接 `import pandas as pd`
   - `python -X importtime -c "import core.schema"` 当前约 `366ms`
3. 现有调用点已经天然分层：
   - 轻量调用：`backtest/signal/processor.py`、`backtest/portfolio_signals.py`
   - 重量调用：`core/price_cache.py`、`backtest/signal/inputs.py`、`backtest/engine_one_stock.py`、`tests/test_schema.py`、`tests/test_segment_contracts.py`

结论：

- `core.schema` 已经不是一个单一职责模块，应拆分
- 本轮可以直接迁移仓库内调用点，不必保留旧 API 兼容层

---

## 阶段总览

| 阶段 | 状态 | 目标 | 主要落点 | 进入下一阶段前的验证 |
| --- | --- | --- | --- | --- |
| Phase 0 | completed | 落盘计划并冻结拆分边界 | `docs/architecture/CORE_SURFACE_AND_SCHEMA_SPLIT_PLAN_2026-04-03.md` | 文档创建完成 |
| Phase 1 | completed | 将 `core/__init__.py` 改为惰性 facade，去掉高扇出 eager import | `core/__init__.py` `tests/test_import_boundaries.py` | import boundary 回归 |
| Phase 2 | completed | 将 `core.schema` 收敛为轻量契约层，新增独立 DataFrame 规范化模块并迁移调用点 | `core/schema.py` `core/dataframe_schema.py` `core/price_cache.py` `backtest/signal/inputs.py` `backtest/engine_one_stock.py` `tests/` | schema/import 回归 |
| Phase 3 | completed | 同步文档、README、性能基线并做最终回归 | `README.md` `docs/README.md` `docs/architecture/README.md` `docs/architecture/CURRENT_ARCHITECTURE.md` `docs/handbook.md` `docs/validation/pydantic.md` `tools/perf_baseline.json` | 文档/性能/回归验证 |

---

## Phase 0 - 计划与边界冻结

状态：completed

输出：

- 建立本文档
- 明确本轮不保留 `core.schema` 的重函数旧导入接口，仓库内统一迁移到新模块

验证：

- 文档落盘

---

## Phase 1 - `core/__init__.py` 惰性 facade

状态：completed

执行项：

1. 将 `core/__init__.py` 改为 `__getattr__` 惰性导出
2. 保留公共导出名，但不再在 `import core` 时拉起重子模块
3. 增加测试守卫，冻结 `core` 包级 facade 的延迟解析边界

完成记录：

- `core/__init__.py` 已切换到 `__getattr__` / `__dir__` 懒加载模式
- `tests/test_import_boundaries.py` 已新增守卫：
  - `import core` 时不得提前加载 `core.runtime_cache` / `core.strategy_spec` / `core.execution_policy`
  - 访问对应 facade 导出名时，应能正确触发解析
- `python -X importtime -c "import core"` 已降至约 `3.2ms`

阶段测试：

```powershell
python -m pytest tests/test_import_boundaries.py tests/test_runtime_cache_boundaries.py tests/test_returns_calculator.py -q
```

验证结果：

- `29 passed`

---

## Phase 2 - `core.schema` 轻/重分层

状态：completed

执行项：

1. 让 `core/schema.py` 仅保留：
   - schema attrs
   - sort spec helper
   - `SignalSchema`
   - `ensure_required_columns`
2. 新增独立 DataFrame 规范化模块，承接：
   - `normalize_signal_frame`
   - `normalize_signal_frame_strict`
   - `normalize_price_frame`
   - `normalize_trade_output`
3. 迁移仓库内全部重函数调用点到新模块
4. 增加测试守卫，冻结：
   - `import core.schema` 不得加载 `pandas`
   - 规范化逻辑仍保持原有行为

验收标准：

- `import core.schema` 时 `pandas` 不在 `sys.modules`
- 仓库内不再有 `from core.schema import normalize_*`
- 规范化相关测试全部通过

阶段测试：

```powershell
python -m pytest tests/test_import_boundaries.py tests/test_schema.py tests/test_segment_contracts.py tests/test_runtime_cache_boundaries.py tests/test_returns_calculator.py -q
python -X importtime -c "import core.schema"
python -X importtime -c "import core.dataframe_schema"
```

完成记录：

- `core/schema.py` 已缩减为轻量契约层，只保留 attrs、sort helper、`SignalSchema` 与 `ensure_required_columns`
- 新增 `core/dataframe_schema.py`，集中承接 `normalize_signal_frame` / `normalize_signal_frame_strict` / `normalize_price_frame` / `normalize_trade_output`
- `core/price_cache.py`、`backtest/signal/inputs.py`、`backtest/engine_one_stock.py`、`tests/test_schema.py`、`tests/test_segment_contracts.py` 已迁移到 `core.dataframe_schema`
- `tests/test_import_boundaries.py` 已补两类守卫：
  - `import core.schema` 时不得提前加载 `pandas` / `core.validation` / `pydantic` / `core.models`
  - 仓库内不得再从 `core.schema` 导入 DataFrame 重规范化函数
- importtime 改善明显：
  - `import core.schema`：约 `366ms` -> `13ms`
  - `import core.dataframe_schema`：约 `357ms`（重逻辑成本被隔离到新模块）

验证结果：

- `python -m pytest tests/test_import_boundaries.py tests/test_schema.py tests/test_segment_contracts.py tests/test_runtime_cache_boundaries.py tests/test_returns_calculator.py -q` -> `33 passed`
- `python -X importtime -c "import core.schema"` -> `~13ms`
- `python -X importtime -c "import core.dataframe_schema"` -> `~357ms`

---

## Phase 3 - 文档、基线与最终回归

状态：completed

执行项：

1. 更新用户文档与架构文档，明确：
   - `core.schema` 只负责轻量契约
   - DataFrame 规范化入口已迁移到新模块
2. 刷新性能基线
3. 完成最终回归与 smoke

阶段测试：

```powershell
python -m pytest tests/test_import_boundaries.py tests/test_runtime_cache_boundaries.py tests/test_returns_calculator.py tests/test_schema.py tests/test_segment_contracts.py -q
python tests/test_offline_smoke.py
python tools/perf_smoke.py --update-baseline
python tools/perf_smoke.py
```

完成记录：

- 已更新 `README.md`、`docs/README.md`、`docs/architecture/README.md`、`docs/architecture/CURRENT_ARCHITECTURE.md`、`docs/handbook.md`、`docs/validation/pydantic.md`
- 文档现已统一说明：
  - `core.schema` 只承载轻量 attrs / sort helper / `SignalSchema`
  - `core.dataframe_schema` 是唯一 `normalize_*` DataFrame 规范化入口
  - `core.models` 是 Pydantic 模型入口，`core.validation` 只在校验真正开启时装载重型校验链
- 已刷新 `tools/perf_baseline.json`
  - 新 baseline `elapsed_sec=0.5400s`
  - 内层 profile `elapsed_sec=0.1077s`
  - `stage_timings_sec` 继续稳定包含 `backtest_all_stocks / run_signal_pipeline / build_trade_segments / merge_net_value`
- 已完成最终回归、offline smoke 与 perf smoke，确认本轮边界拆分稳定

验证结果：

- `python -m pytest tests/test_import_boundaries.py tests/test_runtime_cache_boundaries.py tests/test_returns_calculator.py tests/test_schema.py tests/test_segment_contracts.py -q` -> `33 passed`
- `python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`
- `python tools/perf_smoke.py --update-baseline` -> `baseline updated`
- `python tools/perf_smoke.py` -> `within tolerance`

---

## 进度日志

| 时间 | 阶段 | 状态变更 | 摘要 | 验证 |
| --- | --- | --- | --- | --- |
| 2026-04-03 | Phase 0 | completed | 创建 Core 公共边界与 Schema 分层计划，冻结“轻量契约层 + DataFrame 重模块”拆分边界 | 文档落盘 |
| 2026-04-03 | Phase 1 | completed | `core/__init__.py` 已改为惰性 facade，并补 import boundary 测试守卫 | `29 passed` |
| 2026-04-03 | Phase 2 | completed | `core.schema` 已拆成轻量契约层 + `core.dataframe_schema` 重模块；仓库内重规范化调用点已全部迁移 | `33 passed` + `import core.schema ~13ms` |
| 2026-04-03 | Phase 3 | completed | 文档索引、架构说明与 Pydantic 文档已同步到新边界；性能基线与最终回归全部通过 | `33 passed` + `offline_smoke/perf_smoke OK` |
