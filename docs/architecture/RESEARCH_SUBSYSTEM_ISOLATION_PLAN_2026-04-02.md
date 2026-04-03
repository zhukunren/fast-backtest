# research 子系统隔离执行计划（2026-04-02）

本文档用于跟踪本轮 `research/` 子系统隔离与边界强化的执行顺序、阶段目标、验收标准与验证记录。

目标：

1. 为 `research/` 提供独立入口，弱化“脚本零散直跑”的使用方式
2. 为 `research/` 提供单独依赖入口，明确其作为独立子系统的安装方式
3. 统一研究运行产物根目录约束，避免继续散落或硬编码 `research/_runs`
4. 补强目录约束与守卫测试，确保 `research/` 与 `app/ai/web/tools/tests` 的边界长期稳定

约束：

- 本轮继续保持“不做兼容壳、不保留旧入口”的原则
- 每完成一个阶段，必须先通过该阶段测试再进入下一阶段
- 每个阶段完成后，必须同步更新本文档中的状态、摘要与验证记录
- `research/` 仍可复用 `backtest/core/config/data/strategies` 的稳定契约，但不应反向渗透应用层与 Web/AI 层

---

## 阶段总览

| 阶段 | 状态 | 目标 | 主要落点 | 进入下一阶段前的验证 |
| --- | --- | --- | --- | --- |
| Phase 0 | completed | 计划落盘并建立记录格式 | `docs/architecture/RESEARCH_SUBSYSTEM_ISOLATION_PLAN_2026-04-02.md` | 文档创建完成 |
| Phase 1 | completed | 提供 research 独立入口与单独 requirements | `research/` `docs/` `tests/` | research CLI / README 回归 |
| Phase 2 | completed | 统一 research 输出根目录约束并增强目录守卫 | `research/` `tests/` | research 边界守卫回归 |
| Phase 3 | completed | 更新文档索引并做最终全链回归 | `docs/` `tests/` | 最终回归 / offline smoke |

---

## Phase 0 - 计划与记录基线

状态：completed

输出：

- 建立本执行计划文档
- 明确本轮聚焦独立入口、单独 requirements、输出根目录约束与目录守卫

验证：

- 无代码测试；以文档落盘为准

---

## Phase 1 - 独立入口与单独 requirements

状态：completed

问题：

- 当前 `research/` 仍以“直接运行某个脚本文件”为主，缺少统一入口
- 子系统虽然已从 `tools/` 中分离，但缺少明确的单独依赖入口与 README 使用姿势

执行项：

1. 新增 `python -m research ...` 独立入口
2. 自动发现可运行的 top-level research entry module
3. 新增 `research/requirements.txt`
4. 更新 `research/README.md` 与文档索引

验收标准：

- 可通过 `python -m research list` 枚举顶层研究入口
- 可通过 `python -m research run <entry>` 统一执行研究脚本
- `research/requirements.txt` 可独立表达 research 子系统安装入口

阶段测试：

```powershell
python -m pytest tests/test_research_subsystem_boundaries.py tests/test_research_search_modules.py -q
```

完成记录：

- 已新增 `research/cli.py` 与 `research/__main__.py`，支持 `python -m research list` / `python -m research run <entry>`
- 已新增 `research/requirements.txt`，作为 research 子系统单独依赖入口
- 已更新 `research/README.md`，补充独立入口与独立安装方式
- 已新增 `tests/test_research_subsystem_boundaries.py`，覆盖 research CLI 发现/运行与 requirements 入口

验证结果：

- `python -m pytest tests/test_research_subsystem_boundaries.py tests/test_research_search_modules.py -q` -> `4 passed`

---

## Phase 2 - 输出根目录约束与目录守卫

状态：completed

问题：

- 少数研究脚本仍硬编码 `ROOT / "research" / "_runs"` 或 `RESEARCH_ROOT / "_runs"`
- 缺少研究域“不得静态 import app/ai/web/tools/tests”这类更强的目录守卫

执行项：

1. 统一研究脚本改用 `core.runtime_layout.get_research_runs_root()`
2. 增加研究域导入边界守卫
3. 增加硬编码 `_runs` 路径守卫

验收标准：

- research 运行输出根目录统一经由 `get_research_runs_root()`
- `research/` 代码不再静态依赖 `app` / `ai` / `web` / `tools` / `tests` / `tests_support`

阶段测试：

```powershell
python -m pytest tests/test_research_subsystem_boundaries.py tests/test_import_boundaries.py tests/test_research_search_modules.py -q
```

完成记录：

- 已将 `research/manual_exhaustive_screen.py`、`research/tighter_loosemom_slot_search.py`、`research/distinct_pyc_scan.py` 中的硬编码研究输出根目录/绝对项目路径改为统一依赖 `core.runtime_layout.get_research_runs_root()` 与相对仓库根路径
- 已在 `tests/test_import_boundaries.py` 增加守卫：`research/` 代码不得静态 import `app` / `ai` / `web` / `tools` / `tests` / `tests_support`
- 已在 `tests/test_research_subsystem_boundaries.py` 增加守卫：research 脚本中不允许再出现硬编码 `research/_runs` 根路径或绝对仓库路径

验证结果：

- `python -m pytest tests/test_research_subsystem_boundaries.py tests/test_import_boundaries.py tests/test_research_search_modules.py -q` -> `15 passed`

---

## Phase 3 - 文档收口与最终验证

状态：completed

执行项：

1. 更新 `docs/README.md`、`docs/architecture/README.md`、`docs/architecture/CURRENT_ARCHITECTURE.md`
2. 完成 research 子系统相关最终回归
3. 完成全链回归与 smoke

验收标准：

- 文档索引与架构文档能准确描述 research 子系统的独立入口与边界
- research 子系统边界守卫与主链回归同时通过

阶段测试：

```powershell
python -m pytest tests/test_research_subsystem_boundaries.py tests/test_import_boundaries.py tests/test_research_search_modules.py tests/test_batch_session_cache.py tests/test_backtest_executor_diagnostics.py tests/test_web_session_exports.py web/tests/test_library_regressions.py -q
python tests/test_no_signals.py
python tests/test_offline_smoke.py
```

完成记录：

- 已更新 `docs/README.md`，补充 `RESEARCH_SUBSYSTEM_ISOLATION_PLAN_2026-04-02.md` 索引，并同步记录 research 子系统的独立 CLI、单独 requirements、输出根入口与静态导入守卫
- 已更新 `docs/architecture/README.md`，将 research 子系统隔离执行文档纳入架构文档主阅读顺序，并补充 research 独立入口与边界说明
- 已更新 `docs/architecture/CURRENT_ARCHITECTURE.md`，把 `python -m research`、`research/requirements.txt`、`core.runtime_layout.get_research_runs_root()` 与 research 静态导入边界写入当前真实架构说明
- 已完成 research 子系统边界守卫、AI/Web 会话边界回归、Web 策略库回归与离线 smoke 验证

验证结果：

- `python -m pytest tests/test_research_subsystem_boundaries.py tests/test_import_boundaries.py tests/test_research_search_modules.py tests/test_batch_session_cache.py tests/test_backtest_executor_diagnostics.py tests/test_web_session_exports.py web/tests/test_library_regressions.py -q` -> `52 passed`
- `python tests/test_no_signals.py` -> `[OK] no_signals fast_pipeline`
- `python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`

---

## 进度日志

| 时间 | 阶段 | 状态变更 | 摘要 | 验证 |
| --- | --- | --- | --- | --- |
| 2026-04-02 | Phase 0 | completed | 创建 research 子系统隔离执行计划，定义独立入口、单独 requirements、输出根约束与目录守卫三阶段实施顺序 | 文档落盘 |
| 2026-04-02 | Phase 1 | completed | `research` 已具备统一 CLI 入口与单独 requirements；README 已补充独立使用方式 | `tests/test_research_subsystem_boundaries.py` `tests/test_research_search_modules.py` |
| 2026-04-02 | Phase 2 | completed | research 输出根目录约束已统一，硬编码路径与跨域静态导入均已加守卫 | `tests/test_research_subsystem_boundaries.py` `tests/test_import_boundaries.py` `tests/test_research_search_modules.py` |
| 2026-04-02 | Phase 3 | completed | 文档索引、当前架构说明与 research 子系统边界口径已完成收口，最终回归与离线 smoke 通过 | `52 passed` + `test_no_signals.py` + `test_offline_smoke.py` |
