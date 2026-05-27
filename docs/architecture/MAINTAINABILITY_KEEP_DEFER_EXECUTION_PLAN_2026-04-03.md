# 可维护性改造保留/延期执行计划（2026-04-03）

本文件替代 2026-04 那组“大而全”改造规划，作为当前唯一生效的精简执行版本。

核心目标只有一条：

- 在不降低性能的前提下，持续提升可读性、可维护性、可扩展性，为后续重构留出清晰边界。

当前结论：

- 保留低风险、可验证、能直接改善代码理解成本的改造。
- 延期高抽象、高框架化、会明显增加复杂度的改造。
- 热路径与主执行链优先保持稳定，不为“看起来更分层”而新增层级。
- 截至 2026-04-06，本轮低风险技术债清扫已完成尾扫并归档；后续只保留计划跟踪，不再继续做边际收益很低的微型提炼。
- 截至 2026-04-07，`strategies/strategy_loader.py` 这条高风险小批次清债线也已在静态 contract 边界处停线；后续剩余更大债继续保留在计划里，不再沿着 loader 扩职责。
- 当前新的高风险主线已切到 `ai/iteration_engine.py`；继续只做单文件内的候选校验、落盘与诊断编排收口，不新增 AI orchestration 层，也不改变生成/回测/质量门槛语义。
- 剩余结构性技术债的正式处置准则已单独收口到 `docs/architecture/STRUCTURAL_TECH_DEBT_HANDLING_GUIDELINES_2026-04-07.md`；后续任何停线项/延期项若要重开，先以该文档为准。
- 若讨论“等待替换窗口”的事项如何真正落地，请进一步参考 `docs/architecture/REPLACEMENT_WINDOW_IMPLEMENTATION_GUIDELINES_2026-04-07.md`。

---

## 1. 执行原则

1. **性能优先**
   - 默认假设性能余量紧张。
   - 2026-04-03 本地执行 `python tools/perf_smoke.py` 报告 `0.683s`，相对基线 `0.540s` 已超 20% 容差；在基线重新确认前，不引入新的框架层。

2. **渐进式、小步提交**
   - 只做可以独立回滚的小改造。
   - 单次改动优先聚焦一个边界、一类重复逻辑或一个明显的可读性痛点。

3. **保留现有稳定边界**
   - `app/backtest_session_service.py` 继续作为唯一 session orchestrator。
   - `backtest/portfolio_runner.py` 继续作为主回测 orchestration 单点。
   - `backtest/results.py` 继续作为显式结果对象契约中心。

4. **不为抽象而抽象**
   - 没有两个以上真实调用方、没有重复分叉演化、没有明确测试/性能收益时，不新增 facade / manager / pipeline / container / plugin 层。

5. **验证先于宣称**
   - 文档里的每个“已完成”都必须对应可复现验证命令。
   - 若触碰交易/合并语义，必须追加固定切片核验。

---

## 2. 保留执行项

### K1. 结果契约与消费侧可读性收口

保留原因：

- 这是当前最直接影响 `app/`、`web/`、`ai/` 理解成本的区域。
- 现有显式结果对象方向是对的，但消费侧仍有局部回退逻辑和命名理解成本。

保留范围：

- 继续沿用 `BatchBacktestResult` / `SignalPipelineResult` / `PortfolioArtifacts` / `PortfolioRunResult`。
- 允许新增少量私有 helper 或显式访问器，收口重复判空/回退逻辑。
- 允许补文档，明确“哪个结果对象给谁用”。

明确不做：

- 不引入通用 `BacktestResult` 大对象。
- 不把显式结果对象退化成 `dict + _extras + get(key)`。
- 不为了减少字段数而牺牲阶段语义。

建议落点：

- `backtest/results.py`
- `app/run_summary_service.py`
- `app/diagnostics_service.py`
- `web/exporter.py`
- `ai/backtest_executor.py`

完成标准：

- 消费侧不再重复维护同一套 artifacts 判空/回退逻辑。
- 文档能明确说明每类结果对象的职责和消费边界。
- 不破坏现有公开入口与产物结构。

### K2. 配置解析瘦身，但保持当前运行时模型

保留原因：

- `config/sections.py` 体量偏大，维护成本高。
- 这是可读性和局部可测试性问题，适合小步拆分。

保留范围：

- 保留 `AppConfig` dataclass 模型。
- 保留当前 INI + 环境变量覆盖语义。
- 保留 `pydantic_validate=1` 的按需校验链，不把 Pydantic 拉回启动主路径。
- 允许把 `config/sections.py` 进一步拆成若干低风险子模块，或按领域重组内部 helper。

明确不做：

- 不引入 `BaseSettings` 作为默认配置加载主入口。
- 不要求一次性迁移全部配置模型。
- 不新增运行期 DI container。

建议落点：

- `config/app_config.py`
- `config/sections.py`
- `config/parsing.py`
- `config/models.py`

完成标准：

- 配置加载行为保持一致。
- 配置解析代码比当前更容易定位和测试。
- 默认运行时不新增 Pydantic 启动成本。

### K3. 薄 orchestration 继续精修，但禁止新增层级

保留原因：

- `app/` 和 `backtest/` 主编排链仍有局部重复和跳转成本。
- 这类问题适合私有 helper 收口，不需要新的架构模式。

保留范围：

- 只在单文件内部或同目录 helper 内做轻整理。
- 允许提炼私有函数、纯计算 helper、局部 dataclass。
- 允许补针对性守卫测试，冻结当前边界。

明确不做：

- 不引入责任链/管道框架。
- 不把 session 主链切碎成多级 service/factory。
- 不把 `portfolio_runner` 改造成新的调度框架。

建议落点：

- `app/backtest_session_service.py`
- `app/runtime_bootstrap_service.py`
- `backtest/portfolio_runner.py`

完成标准：

- 主入口保持单点可读。
- 局部重复减少，但调用链没有新增跳转层数。
- 热路径计算函数不因“整洁架构”被包更多层。

### K4. 验证与文档索引收口

保留原因：

- 当前仓库文档很多，真正有价值的是“当前真实架构 + 当前执行计划 + 可复现验证命令”。
- 需要减少计划文档本身的维护成本。

保留范围：

- 只维护少量正在生效的计划文档。
- 文档索引聚焦“先看什么、现在哪份文档有效”。
- 每次边界变化同步更新 `docs/README.md`、`docs/architecture/README.md`，必要时更新 `docs/architecture/CURRENT_ARCHITECTURE.md`。

明确不做：

- 不再维护周报式大表格、签字表、庆祝清单。
- 不再拆出多份未来阶段长文档。

完成标准：

- 新人能快速找到当前有效计划。
- 文档数量不再继续膨胀。
- 文档描述与代码边界一致。

---

## 3. 延期项

以下事项统一标记为 `deferred`，当前不进入实施：

### D1. 责任链/通用管道框架

延期原因：

- 与当前“单一 orchestrator + 局部 helper”方向冲突。
- 会增加跳转层级、调试成本和性能风险。

只有在以下条件同时满足时才允许重新评估：

- session 主链再次出现明确的多调用场景；
- 私有 helper 收口已经无法继续降低复杂度；
- 有单独的性能预算和回滚方案。

### D2. Repository + 依赖注入容器

延期原因：

- 当前数据访问点分散范围广，迁移成本高。
- 额外抽象层和 DataFrame 拷贝缓存很容易打到热路径。

重新评估前提：

- 真实出现“生产级双数据源切换”需求；
- 已明确调用面清单；
- 有按模块迁移方案，而不是一次性全域改造。

### D3. AI / Factor / Research / Web 插件化

延期原因：

- 当前仓库并不存在成熟的应用插件生命周期框架。
- 会显著提高系统复杂度和维护成本。

重新评估前提：

- 真的需要第三方扩展或独立发布的插件边界；
- 先有稳定命令、配置、生命周期契约；
- 不是为了“架构更漂亮”而做。

### D4. 事件总线/事件驱动架构

延期原因：

- 当前模块协作关系仍以显式调用链为主。
- 引入事件总线会降低可追踪性，并增加隐式依赖。

重新评估前提：

- 至少存在多个独立订阅者且显式调用链已明显失控；
- 有清晰的同步/异步、失败处理、顺序语义定义；
- 有事件级测试与性能验证方案。

### D5. 全量 Pydantic Settings 化

延期原因：

- 与当前启动链瘦身工作冲突。
- 普通运行默认不应为配置框架化支付额外启动成本。

重新评估前提：

- 当前 dataclass + parser 模型确实无法支撑新增配置复杂度；
- 已证明收益明显高于启动成本与迁移成本。

### D6. 9 个月统一大计划

延期原因：

- 当前仓库更适合短周期、可回滚、低风险计划。
- 长计划在本项目里很容易变成文档负担。

重新评估前提：

- 团队规模、职责分工、交付周期都发生明显变化。

---

## 4. 执行顺序

本轮只保留一个短周期执行序列：

### Phase A. 基线确认与范围冻结（0.5-1 天）

- 记录当前有效计划为本文件。
- 删除已废弃的大规划文档。
- 跑一轮基线验证，确认当前性能与回归状态。

### Phase B. 结果契约/消费侧收口（2-4 天）

- 优先处理 `app/`、`web/`、`ai/` 对结果对象的重复消费逻辑。
- 只做显式契约增强和私有 helper 收口。

### Phase C. 配置解析瘦身（2-4 天）

- 以 `config/sections.py` 为中心做小步拆分或整理。
- 保持外部行为与默认性能不变。

### Phase D. 文档回填与守卫测试（1-2 天）

- 同步索引与必要边界说明。
- 为新收口的边界补最小守卫测试。
- 完成总回归。

总原则：

- 如果 Phase B/C 中任一步出现性能或语义风险，立即停在当前阶段，不继续往后推。

---

## 5. 统一验收命令

默认最小验收：

```powershell
python tests/test_offline_smoke.py
python tools/perf_smoke.py
```

如修改 session / app / web 边界，追加对应 targeted pytest。

如修改交易、合并、信号语义，必须追加：

```powershell
python tools/check_topn_slice.py --date 2025-05-16 --top 10
```

建议按改动范围追加：

```powershell
python -m pytest tests/test_import_boundaries.py -q
python -m pytest tests/test_backtest_session_service.py tests/test_session_override_boundaries.py -q
python -m pytest tests/test_run_modes.py tests/test_assess_broker_mode.py -q
```

当前固定快速回归入口建议分三组维护：

```powershell
python tools/run_curated_regression.py --group unit
python tools/run_curated_regression.py --group integration
python tools/run_curated_regression.py --group e2e
```

样例列表的单点 source of truth 已收口到 `tools/run_curated_regression.py`；如需串行执行三组，可直接运行 `python tools/run_curated_regression.py --group all`，如需查看底层 pytest 命令可加 `--dry-run`。

最终通过条件：

- targeted pytest 通过；
- `python tests/test_offline_smoke.py` 通过；
- 若触碰交易语义，`check_topn_slice.py` 通过；
- `python tools/perf_smoke.py` 不得超出容差，或必须先解释并修复基线差异。

---

## 6. 进入延期项前的门槛

任何延期项如果要重新开启，必须先补一页以内的 mini proposal，至少回答：

1. 当前真实痛点是什么，证据是什么？
2. 为什么现有“薄 orchestration + helper 收口”已经不够？
3. 新抽象层会增加哪些复杂度？
4. 对冷启动、单次回测、热路径会有什么影响？
5. 回滚路径和最小验证命令是什么？

没有这五项，不立项。

补充说明：

- 对于“继续小步收口 / 冻结边界 / 明确停线 / 等待替换窗口”的正式分类，见 `docs/architecture/STRUCTURAL_TECH_DEBT_HANDLING_GUIDELINES_2026-04-07.md`。

---

## 7. 当前状态

- 本文件生效后，2026-04 那组全面改造规划文档全部视为废弃并删除。
- 当前生效策略：继续做，但只做低风险、可验证、性能可守的可维护性改造。

## 8. 进度日志

- 2026-04-03 Batch A completed
  - 已新增 `tests/test_config_sections.py`
  - 已为配置段加载补上 env 覆盖、provider 默认值、路径解析等最小守卫测试

- 2026-04-03 Batch B completed
  - `PortfolioRunResult` 已补充常用读侧访问器，减少 `app/` 与 `ai/` 消费侧直接解包
  - `BacktestDiagnosticsService` / `RunSummaryService` 已切到新的 run-result 访问入口

- 2026-04-03 Batch C completed
  - `web/exporter.py` 已收口交易段与持仓 payload 的重复取数逻辑

- 2026-04-03 Batch D completed
  - `config/sections.py` 已拆成 runtime/integrations/trading 三个内部模块
  - `config/loader_utils.py` 已集中承接通用 loader helper
  - `config/sections.py` 保留稳定 re-export 边界，避免影响外部调用

- 2026-04-03 Batch E completed
  - `app/backtest_session_service.py` 已把 running metadata callback 收口到私有 helper，session 主链更线性
  - `backtest/portfolio_runner.py` 已新增私有 mode-result helper，收口 curve/assess 的 duration/result 构造重复
  - `backtest/portfolio_runner.py` 已把 curve 模式结果摘要日志收口到单点 helper，保持单文件 orchestration 不变

- 2026-04-03 Batch F completed
  - `tests/test_run_modes.py` 已补无 TopN 分支守卫，冻结 curve/assess 在 artifacts-only 路径下不得误触发 portfolio stage
  - `tests/test_config_sections.py` 已补 tushare / factors / portfolio / trade_constraints 守卫测试
  - 本轮 targeted regression：`python -m pytest tests/test_backtest_session_service.py tests/test_session_override_boundaries.py tests/test_run_modes.py tests/test_assess_broker_mode.py tests/test_application_diagnostics.py tests/test_application_assess_summary.py tests/test_config_sections.py tests/test_import_boundaries.py -q` -> `70 passed`

- 2026-04-04 Batch G completed
  - `app/runtime_bootstrap_service.py` 已把 bootstrap 失败态 metadata 回填与 warn summary 收口到私有 helper，减少 config 校验失败与策略加载失败路径的重复
  - `app/runtime_bootstrap_service.py` 已把 run-start banner / universe prefixes 摘要收口到纯 helper，保持 bootstrap 主入口可读
  - 已新增 `tests/test_runtime_bootstrap_service.py`，冻结 config failure / strategy load failure / 空 universe prefixes 三类边界
  - 本轮 targeted regression：`python -m pytest tests/test_runtime_bootstrap_service.py tests/test_backtest_session_service.py tests/test_application_assess_summary.py tests/test_import_boundaries.py -q` -> `37 passed`

- 2026-04-04 Batch H completed
  - `docs/architecture/CURRENT_ARCHITECTURE.md` 已同步到 2026-04-04，补齐 bootstrap 私有 helper、config loader split 与 `portfolio_runner` 新的私有 result/log helper 边界
  - `app/__init__.py` 已改为通过私有 lazy loader 解析 `get_config()` 与 session service，纯 `import app` 不再提前装载 config/session/backtest 链
  - 已新增 `tests/test_app_entrypoint.py` 与 import-boundary 守卫，冻结默认 CLI 入口行为与轻量导入边界

- 2026-04-04 Batch I completed
  - `main.py` 已改为通过私有 lazy loader 在调用时解析 `app.run_application()`，纯 `import main` 不再提前装载 app/config/backtest 链
  - `web/__main__.py` 已改为通过私有 lazy loader 在执行 `python -m web` 时再解析 `web.server.main()`，纯导入入口模块不会提前装载 Flask 服务链
  - 已新增 `tests/test_cli_entrypoints.py`，并在 `tests/test_import_boundaries.py` 补充 `main` / `web.__main__` 轻量导入守卫

- 2026-04-04 Batch J completed
  - `tools/validate_strategy.py` 已改为通过私有 loader 在运行时解析 `config` 与 `StrategyValidationService`
  - `projects/factor_research/factorlab/tools/evaluate_factor.py` 已改为通过私有 loader 在运行时解析 `config` 与 `factorlab` 依赖；`projects/factor_research/tools/evaluate_factor.py` 仅作为因子项目内兼容转发
  - `tools/check_topn_slice.py` 已把 pandas 装载延后到实际执行路径，纯导入脚本保持轻量
  - 已新增 `tests/test_tool_entrypoints.py`，并在 `tests/test_import_boundaries.py` 补充 tool 入口轻量导入守卫

- 2026-04-04 Batch K completed
  - `PortfolioArtifacts` / `PortfolioRunResult` 已补充 `signal_input_report_df_or_none()`、`topn_df_or_none()`、`candidate_df_or_none()`、`portfolio_orders_df_or_none()`、`portfolio_fills_df_or_none()` 等常用读侧访问器，继续保持嵌套结果契约，但减少消费侧重复解包
  - `config/loader_utils.py:pick_env_aliases()` 已统一承接 `OFFSET_DAYS/LOOKBACK_DAYS` 与 `TUSHARE_TOKEN/TS_TOKEN` 的 env alias 优先级，保持现有 dataclass + INI 加载模型不变
  - `pytest.ini` 已新增 `unit` / `integration` / `e2e` / `slow` marker，并为代表性测试文件补充最小分层标记；当前测试目录结构不动
  - 本轮 targeted regression：`python -m pytest tests/test_config_sections.py tests/test_runtime_bootstrap_service.py tests/test_backtest_session_service.py tests/test_runtime_cache_boundaries.py tests/test_run_modes.py tests/test_offline_smoke_baseline.py tests/test_import_boundaries.py tests/test_app_entrypoint.py tests/test_cli_entrypoints.py tests/test_tool_entrypoints.py tests/test_check_topn_slice.py -q` -> `78 passed`
  - marker sanity：`python -m pytest tests/test_config_sections.py tests/test_app_entrypoint.py tests/test_cli_entrypoints.py tests/test_tool_entrypoints.py tests/test_check_topn_slice.py tests/test_runtime_bootstrap_service.py -m unit -q` -> `22 passed`
  - e2e smoke：`python -m pytest tests/test_e2e_smoke_single_mode.py -m e2e -q` -> `1 passed`
  - 必跑验证：`python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`；`python tools/perf_smoke.py` -> `elapsed=0.477s`，在 `baseline=0.540s`、`tol=20%` 容差内通过

- 2026-04-04 Batch L completed
  - `PortfolioRunResult` 已补充 `artifacts_or_none()`；`app/diagnostics/`、`app/run_summary_support.py`、`ai/backtest_executor.py` 与 `web/execution.py` 已统一通过 `merged_df_or_none()` / `artifacts_or_none()` 读取显式结果
  - 本轮 app/web/ai 扫描后，剩余 `execution.artifacts` 读取只存在于 `web.library` 对 `WebExecutionResult` 的消费，不再直接穿透 `PortfolioRunResult.artifacts`
  - 已新增 `tests/test_web_execution.py`，冻结 Web 共享执行链在“显式 artifacts 成功”与“缺失 artifacts 快速失败”两类边界
  - 本轮 targeted regression：`python -m pytest tests/test_runtime_cache_boundaries.py tests/test_application_diagnostics.py tests/test_backtest_executor_diagnostics.py tests/test_web_execution.py tests/test_web_session_exports.py tests/test_run_modes.py -q` -> `32 passed`
  - 必跑验证：`python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`；`python tools/perf_smoke.py` -> `elapsed=0.519s`，在 `baseline=0.540s`、`tol=20%` 容差内通过

- 2026-04-04 Batch M completed
  - 扫描 `tools/`、`tests_support/`、`research/` 后，未发现新的 `PortfolioRunResult` 裸字段消费点；本轮重点改为补 consumer-layer 守卫，防止未来回退
  - `tests/test_runtime_cache_boundaries.py` 已新增 consumer 层文本守卫：`app/`、`ai/`、`web/`、`tools/`、`tests_support/`、`research/` 不得直接读取裸 `result.data` / `result.artifacts`
  - `tests/test_config_sections.py` 已补 `LOOKBACK_DAYS` fallback、自定义 `tushare.token_env/token_env_alt` 别名优先级、`joblib` env override 等低风险配置守卫
  - 已为 `tests/test_application_diagnostics.py`、`tests/test_assess_broker_mode.py`、`tests/test_backtest_diagnostics.py`、`tests/test_backtest_executor_diagnostics.py`、`tests/test_web_session_exports.py` 补充 `unit/integration` marker，继续做最小分层，不移动目录
  - 本轮 targeted regression：`python -m pytest tests/test_config_sections.py tests/test_runtime_cache_boundaries.py tests/test_application_diagnostics.py tests/test_assess_broker_mode.py tests/test_backtest_diagnostics.py tests/test_backtest_executor_diagnostics.py tests/test_web_session_exports.py -q` -> `45 passed`
  - marker sanity：`python -m pytest tests/test_config_sections.py tests/test_backtest_diagnostics.py -m unit -q` -> `15 passed`；`python -m pytest tests/test_application_diagnostics.py tests/test_assess_broker_mode.py tests/test_backtest_executor_diagnostics.py tests/test_web_session_exports.py -m integration -q` -> `20 passed`
  - 必跑验证：`python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`；`python tools/perf_smoke.py` -> `elapsed=0.493s`，在 `baseline=0.540s`、`tol=20%` 容差内通过

- 2026-04-04 Batch N completed
  - `tests/test_run_modes.py`、`tests/test_assess_broker_mode.py`、`tests/test_offline_smoke.py`、`tests/test_offline_smoke_baseline.py`、`tests/test_e2e_smoke_single_mode.py` 已优先改用 `merged_df_or_none()` / `summary_df_or_none()` / `artifacts_or_none()`，减少测试侧继续示范裸 `result.data`
  - `config/sections_runtime.py` 已增加私有 `_pick_auto_or_int()` helper，收口 `build_joblib()` 中的 `auto/int` 解析重复逻辑，保持现有 dataclass + env 语义不变
  - 已新增 `tests/test_perf_smoke_tool.py`，冻结 `tools/perf_smoke.py` 在存在 structured profile 时优先使用 `profile.elapsed_sec` 做 baseline 比较的行为
  - 本轮 targeted regression：`python -m pytest tests/test_perf_smoke_tool.py tests/test_run_modes.py tests/test_assess_broker_mode.py tests/test_offline_smoke_baseline.py tests/test_config_sections.py tests/test_runtime_cache_boundaries.py -q` -> `47 passed`
  - e2e smoke：`python -m pytest tests/test_offline_smoke.py tests/test_e2e_smoke_single_mode.py -m e2e -q` -> `1 passed`
  - 必跑验证：`python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`；`python tools/perf_smoke.py` -> `elapsed=0.669s`, `compare=0.111s`, 使用 `profile.elapsed_sec` 与 baseline `0.108s` 比较后在 `20%` 容差内通过

- 2026-04-04 Batch O completed
  - `app/session_metadata.py` 已新增 `read_session_meta_extra()` / `read_session_meta_status()` / `read_session_meta_reason()`，统一 session metadata 中 `extra.status` / `extra.reason` 的只读解析；`web/execution.py`、`ai/backtest_executor.py` 与 `app/strategy_validation/runner.py` 不再各自手写失败原因展开逻辑
  - `app/diagnostics/multi_start.py` 已新增 `resolve_multi_start_report_kwargs()`，统一多起始点 diagnostics 参数展开；`app` 与 `ai` 诊断链不再双份维护 `multi_start_*` / `robust_*` kwargs
  - 已补 `tests/test_backtest_session_metadata.py`、`tests/test_application_diagnostics.py`、`tests/test_backtest_executor_diagnostics.py`、`tests/test_web_execution.py`、`tests/test_strategy_validation_service.py`，冻结 metadata 失败原因读取与 multi-start diagnostics kwargs 收口边界
  - 本轮 targeted regression：`python -m pytest tests/test_backtest_session_metadata.py tests/test_application_diagnostics.py tests/test_backtest_executor_diagnostics.py tests/test_web_execution.py tests/test_strategy_validation_service.py -q` -> `20 passed`
  - 共享边界回归：`python -m pytest tests/test_runtime_cache_boundaries.py tests/test_run_modes.py -q` -> `21 passed`
  - 必跑验证：`python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`；`python tools/perf_smoke.py` -> `elapsed=0.640s`, `compare=0.113s`，使用 `profile.elapsed_sec` 与 baseline `0.108s` 比较后在 `20%` 容差内通过

- 2026-04-04 Batch P completed
  - `ai/web_jobs.py` 已新增私有 job-state helper，统一 `running/error/done` 状态、progress payload 与 error message/log 写入；`run_backtest_job()` 与 `run_vip_job()` 不再双份维护相同的错误收尾代码
  - `config/loader_utils.py` 已新增 `split_csv_items()`；`config/sections_runtime.py` 与 `config/sections_integrations.py` 继续复用 shared loader helper，统一 CSV 拆分、env 文本读取与 factors/tushare/ai 的低风险解析逻辑
  - 已新增 `tests/test_ai_web_jobs.py`，并在 `tests/test_config_sections.py` 补充 universe prefixes 与 factors env bool/float override 守卫
  - 本轮 targeted regression：`python -m pytest tests/test_ai_web_jobs.py tests/test_config_sections.py tests/test_web_execution.py tests/test_backtest_executor_diagnostics.py tests/test_runtime_cache_boundaries.py tests/test_tool_entrypoints.py -q` -> `39 passed`
  - 必跑验证：`python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`；`python tools/perf_smoke.py` -> `elapsed=0.713s`, `compare=0.122s`，使用 `profile.elapsed_sec` 与 baseline `0.108s` 比较后在 `20%` 容差内通过

- 2026-04-04 Batch Q completed
  - `web/run_result_payloads.py` 已新增批跑/策略库共享结果 payload helper；`web/backtest_runner.py` 与 `web/library.py` 不再重复维护失败态结果字典骨架与 duration 回填逻辑
  - `config/sections_runtime.py` 已继续向 shared text/path helper 靠拢；`build_paths()` 与 `build_backtest()` 不再分散手写 `pick_env(...).strip()`，保持现有 dataclass + INI + env 语义不变
  - 已在 `tests/test_web_session_exports.py` 补充 Web 批跑异常结果形状与策略库缺失 module 的 payload 守卫
  - 本轮 targeted regression：`python -m pytest tests/test_web_session_exports.py tests/test_web_execution.py tests/test_config_sections.py tests/test_import_boundaries.py tests/test_runtime_cache_boundaries.py -q` -> `67 passed`
  - 必跑验证：`python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`；`python tools/perf_smoke.py` -> `elapsed=0.702s`, `compare=0.127s`，使用 `profile.elapsed_sec` 与 baseline `0.108s` 比较后在 `20%` 容差内通过

- 2026-04-04 Batch R completed
  - `web/progress_state.py` 已新增 Web 后台任务共享 progress-state helper；`web/backtest_runner.py` 与 `web/library.py` 不再分别维护启动/快照/完成态 elapsed 计算逻辑
  - `config/sections_trading.py` 已在文件内收口 section 级 pick helper，减少 `transaction_cost` / `portfolio` / `trade_constraints` loader 中的重复 `pick_*` 调用样板
  - 已新增 `tests/test_web_progress_state.py`，并在 `tests/test_config_sections.py` 补充 `transaction_cost` env override 守卫
  - 本轮 targeted regression：`python -m pytest tests/test_web_progress_state.py tests/test_config_sections.py tests/test_web_session_exports.py web/tests/test_library_regressions.py tests/test_import_boundaries.py -q` -> `62 passed`
  - 必跑验证：`python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`；`python tools/perf_smoke.py` -> `elapsed=0.702s`, `compare=0.127s`，使用 `profile.elapsed_sec` 与 baseline `0.108s` 比较后在 `20%` 容差内通过

- 2026-04-04 Batch S completed
  - `config/sections_runtime.py` 已继续在 `build_backtest()` / `build_run()` / `build_performance()` 内收口 section 级 `text_/bool_/int_/float_` helper，减少重复 `pick_*` 样板，同时保持现有 dataclass + INI + env 语义不变
  - `config/sections_integrations.py` 已在 `build_mysql()` / `build_tushare()` / `build_ai()` / `build_diagnostics()` / `build_factors()` 内补齐同类 section helper；custom env alias、数值 clamp 与 provider 默认值逻辑保持原状
  - `tests/test_config_sections.py` 已补 `build_ai()` custom api key env、`build_performance()` env override 与 `build_diagnostics()` env + minimum/clamp 守卫
  - 本轮 targeted regression：`python -m pytest tests/test_config_sections.py tests/test_import_boundaries.py tests/test_tool_entrypoints.py tests/test_runtime_cache_boundaries.py -q` -> `64 passed`
  - 必跑验证：`python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`；`python tools/perf_smoke.py` -> `elapsed=0.607s`, `compare=0.103s`，使用 `profile.elapsed_sec` 与 baseline `0.108s` 比较后在 `20%` 容差内通过

- 2026-04-04 Batch T completed
  - `config/overrides.py` 已新增私有 path/tuple/grouping helper；`apply_config_overrides()` 不再把路径解析、tuple 拆分与 key 校验逻辑混在主循环里，保持现有 dataclass 覆盖语义不变
  - `config/sections_runtime.py` 已把 `build_strategy()` 也收口到 section 级文本 helper，补齐 runtime loader 内最后一个裸 `pick_text()` 热点
  - 已新增 `tests/test_config_overrides.py`，并在 `tests/test_config_sections.py` 补 `build_strategy()` env override 守卫
  - 本轮 targeted regression：`python -m pytest tests/test_config_sections.py tests/test_config_overrides.py web/tests/test_library_regressions.py tests/test_tool_entrypoints.py tests/test_import_boundaries.py tests/test_runtime_cache_boundaries.py -q` -> `74 passed`
  - 必跑验证：`python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`；`python tools/perf_smoke.py` -> `elapsed=0.523s`, `compare=0.095s`，使用 `profile.elapsed_sec` 与 baseline `0.108s` 比较后在 `20%` 容差内通过

- 2026-04-04 Batch U completed
  - `config/app_config.py` 已新增私有 config root / candidate path / section spec helper；`load_config()` / `_load_sections()` 不再把路径候选、section 编排与 `tushare <- backtest` 依赖展开混在单个函数里，保持原有加载顺序与异常语义不变
  - 已新增 `tests/test_app_config.py`，冻结 config candidate 路径顺序、section 级错误包装、`tushare` 复用 `backtest` 配置对象，以及 `get_config()` cache/reload 行为
  - 本轮 targeted regression：`python -m pytest tests/test_app_config.py tests/test_config_sections.py tests/test_config_overrides.py web/tests/test_library_regressions.py tests/test_tool_entrypoints.py tests/test_import_boundaries.py tests/test_runtime_cache_boundaries.py -q` -> `78 passed`
  - 必跑验证：`python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`；`python tools/perf_smoke.py` -> `elapsed=0.495s`, `compare=0.091s`，使用 `profile.elapsed_sec` 与 baseline `0.108s` 比较后在 `20%` 容差内通过

- 2026-04-04 Batch V completed
  - `config/models.py` 已补显式 `__all__`，冻结 config dataclass 的包级导出集合；`config/__init__.py` 现直接复用 model export 列表组装 `__all__`，减少 package re-export 重复维护
  - 已新增 `tests/test_config_package_exports.py`，冻结 `config` 包对 dataclass 模型与 runtime entrypoint 的稳定导出边界
  - 本轮 targeted regression：`python -m pytest tests/test_config_package_exports.py tests/test_app_config.py tests/test_config_sections.py tests/test_config_overrides.py tests/test_ai_client_factory.py tests/test_import_boundaries.py tests/test_tool_entrypoints.py tests/test_runtime_cache_boundaries.py -q` -> `78 passed`
  - 必跑验证：`python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`；`python tools/perf_smoke.py` -> `elapsed=0.514s`, `compare=0.093s`，使用 `profile.elapsed_sec` 与 baseline `0.108s` 比较后在 `20%` 容差内通过

- 2026-04-04 Batch W completed
  - `config/parsing.py` 已把 int/float 共用的文本规范化与数值解析收口到私有 helper，并把 `resolve_path()` 改成显式处理 blank path，而不是继续依赖 `Path('') -> '.'` 的隐式行为；对外错误语义保持不变
  - 已新增 `tests/test_config_helper_utils.py`，冻结 parse helper、env alias、CSV trim 与 path resolve 的当前行为
  - 本轮 targeted regression：`python -m pytest tests/test_config_helper_utils.py tests/test_config_package_exports.py tests/test_app_config.py tests/test_config_sections.py tests/test_config_overrides.py tests/test_ai_client_factory.py tests/test_import_boundaries.py tests/test_tool_entrypoints.py tests/test_runtime_cache_boundaries.py -q` -> `82 passed`
  - 必跑验证：`python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`；`python tools/perf_smoke.py` -> `elapsed=0.507s`, `compare=0.091s`，使用 `profile.elapsed_sec` 与 baseline `0.108s` 比较后在 `20%` 容差内通过

- 2026-04-04 Batch X completed
  - `config/loader_utils.py` 已把 `pick_int()` / `pick_float()` 共用的 bounds clamp 收口到私有 helper；`config/app_config.py` 也已清掉不再需要的模型导入，降低入口文件阅读噪声
  - `tests/test_config_helper_utils.py` 已补 `pick_raw()` / `pick_bool()` / `pick_int()` / `pick_float()` 的 env 与 bounds 守卫；`tests/test_ai_client_factory.py` 已改为依赖公开 `config.AIConfig` 边界，而不是继续直连 `config.app_config`
  - 本轮 targeted regression：`python -m pytest tests/test_config_helper_utils.py tests/test_config_package_exports.py tests/test_app_config.py tests/test_config_sections.py tests/test_config_overrides.py tests/test_ai_client_factory.py tests/test_import_boundaries.py tests/test_tool_entrypoints.py tests/test_runtime_cache_boundaries.py -q` -> `83 passed`
  - 必跑验证：`python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`；`python tools/perf_smoke.py` -> `elapsed=0.494s`, `compare=0.090s`，使用 `profile.elapsed_sec` 与 baseline `0.108s` 比较后在 `20%` 容差内通过

- 2026-04-04 Batch Y completed
  - 测试分层开始做 marker 渐进收口：`tests/test_ai_client_factory.py`、`tests/test_application_assess_summary.py`、`tests/test_config_validation.py` 已标记为 `unit`；`tests/test_strategy_validation_service.py`、`tests/test_web_exporter.py` 与 `web/tests/test_library_regressions.py` 已标记为 `integration`
  - 已新增 `tests/test_pytest_marker_contracts.py`，冻结上述样例模块以及 `tests/test_offline_smoke.py`、`tests/test_e2e_smoke_single_mode.py` 的 primary marker，避免回归入口再次漂移
  - 文档已补推荐入口：`python -m pytest -m unit -q`、`python -m pytest -m integration -q`、`python -m pytest -m e2e -q`
  - 本轮 targeted regression：`python -m pytest tests/test_pytest_marker_contracts.py tests/test_ai_client_factory.py tests/test_application_assess_summary.py tests/test_config_validation.py tests/test_strategy_validation_service.py tests/test_web_exporter.py web/tests/test_library_regressions.py tests/test_import_boundaries.py tests/test_tool_entrypoints.py -q` -> `69 passed`
  - marker 回归入口：`python -m pytest tests/test_ai_client_factory.py tests/test_application_assess_summary.py tests/test_config_validation.py -m unit -q` -> `14 passed`；`python -m pytest tests/test_strategy_validation_service.py tests/test_web_exporter.py web/tests/test_library_regressions.py -m integration -q` -> `12 passed`
  - 必跑验证：`python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`；`python tools/perf_smoke.py` -> `elapsed=0.500s`, `compare=0.090s`，使用 `profile.elapsed_sec` 与 baseline `0.108s` 比较后在 `20%` 容差内通过

- 2026-04-04 Batch Z completed
  - marker 覆盖已继续扩到导入边界、runtime contract、app diagnostics、AI executor 与 Web execution/export 边界：`tests/test_runtime_cache_boundaries.py`、`tests/test_import_boundaries.py`、`tests/test_application_diagnostics.py`、`tests/test_backtest_executor_diagnostics.py`、`tests/test_web_session_exports.py` 已冻结为 `integration`；`tests/test_tool_entrypoints.py` 与 `tests/test_web_execution.py` 已冻结为 `unit`
  - `tests/test_pytest_marker_contracts.py` 已扩展覆盖上述模块，进一步收紧 unit/integration/e2e 的样例边界
  - 本轮 targeted regression：`python -m pytest tests/test_pytest_marker_contracts.py tests/test_runtime_cache_boundaries.py tests/test_import_boundaries.py tests/test_tool_entrypoints.py tests/test_application_diagnostics.py tests/test_backtest_executor_diagnostics.py tests/test_web_execution.py tests/test_web_session_exports.py -q` -> `79 passed`
  - marker 回归入口：`python -m pytest tests/test_tool_entrypoints.py tests/test_web_execution.py -m unit -q` -> `6 passed`；`python -m pytest tests/test_runtime_cache_boundaries.py tests/test_import_boundaries.py tests/test_application_diagnostics.py tests/test_backtest_executor_diagnostics.py tests/test_web_session_exports.py -m integration -q` -> `58 passed`
  - 必跑验证：`python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`；`python tools/perf_smoke.py` -> `elapsed=0.512s`, `compare=0.094s`，使用 `profile.elapsed_sec` 与 baseline `0.108s` 比较后在 `20%` 容差内通过

- 2026-04-04 Batch AA completed
  - marker 覆盖已继续扩到 backtest 主链核心样例：`tests/test_state_machine.py`、`tests/test_signal_precheck.py`、`tests/test_broker_portfolio_allocator.py`、`tests/test_broker_slippage_cost.py`、`tests/test_engine_metrics_summary_only.py`、`tests/test_engine_one_stock.py` 已冻结为 `unit`；`tests/test_signal_processor_topn.py`、`tests/test_net_value_merge.py`、`tests/test_broker_plan.py`、`tests/test_topn_trade_segments_summary.py` 已冻结为 `integration`
  - `tests/test_pytest_marker_contracts.py` 已同步扩展上述核心样例，继续用小批量文本守卫固定回归入口，不做测试目录迁移
  - `docs/README.md`、`docs/architecture/README.md` 与 `docs/architecture/CURRENT_ARCHITECTURE.md` 已补固定快速回归清单，并把覆盖范围说明扩展到 state machine / broker / net value / TopN pipeline 等核心边界
  - 本轮 targeted regression：`python -m pytest tests/test_pytest_marker_contracts.py tests/test_state_machine.py tests/test_signal_precheck.py tests/test_broker_portfolio_allocator.py tests/test_broker_slippage_cost.py tests/test_engine_metrics_summary_only.py tests/test_engine_one_stock.py tests/test_signal_processor_topn.py tests/test_net_value_merge.py tests/test_broker_plan.py tests/test_topn_trade_segments_summary.py -q` -> `55 passed`
  - marker 回归入口：`python -m pytest tests/test_ai_client_factory.py tests/test_application_assess_summary.py tests/test_config_validation.py tests/test_tool_entrypoints.py tests/test_web_execution.py tests/test_state_machine.py tests/test_signal_precheck.py tests/test_broker_portfolio_allocator.py tests/test_broker_slippage_cost.py tests/test_engine_metrics_summary_only.py tests/test_engine_one_stock.py -m unit -q` -> `30 passed`；`python -m pytest tests/test_strategy_validation_service.py tests/test_web_exporter.py web/tests/test_library_regressions.py tests/test_import_boundaries.py tests/test_runtime_cache_boundaries.py tests/test_application_diagnostics.py tests/test_backtest_executor_diagnostics.py tests/test_web_session_exports.py tests/test_signal_processor_topn.py tests/test_net_value_merge.py tests/test_broker_plan.py tests/test_topn_trade_segments_summary.py -m integration -q` -> `90 passed`
  - 必跑验证：`python -m pytest tests/test_offline_smoke.py tests/test_e2e_smoke_single_mode.py -m e2e -q` -> `1 passed`；`python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`；`python tools/perf_smoke.py` -> `elapsed=0.512s`, `compare=0.090s`，使用 `profile.elapsed_sec` 与 baseline `0.108s` 比较后在 `20%` 容差内通过

- 2026-04-04 Batch AB completed
  - marker 覆盖已继续扩到第二批 backtest 核心样例：`tests/test_engine_helpers_copy_on_write.py` 已冻结为 `unit`；`tests/test_topn_signal_segments.py` 与 `tests/test_broker_edge_regressions.py` 已冻结为 `integration`
  - `tests/test_pytest_marker_contracts.py` 已同步扩展上述样例，继续用小批量文本守卫冻结 engine copy-on-write、TopN signal segments 与 broker edge regression 的 primary marker
  - `docs/README.md`、`docs/architecture/README.md`、`docs/architecture/CURRENT_ARCHITECTURE.md` 与本文件中的固定快速回归清单已同步纳入上述模块，保持文档、守卫与实际入口一致
  - 本轮 targeted regression：`python -m pytest tests/test_pytest_marker_contracts.py tests/test_topn_signal_segments.py tests/test_broker_edge_regressions.py tests/test_engine_helpers_copy_on_write.py -q` -> `50 passed`
  - marker 回归入口：`python -m pytest tests/test_ai_client_factory.py tests/test_application_assess_summary.py tests/test_config_validation.py tests/test_tool_entrypoints.py tests/test_web_execution.py tests/test_state_machine.py tests/test_signal_precheck.py tests/test_broker_portfolio_allocator.py tests/test_broker_slippage_cost.py tests/test_engine_metrics_summary_only.py tests/test_engine_one_stock.py tests/test_engine_helpers_copy_on_write.py -m unit -q` -> `32 passed`；`python -m pytest tests/test_strategy_validation_service.py tests/test_web_exporter.py web/tests/test_library_regressions.py tests/test_import_boundaries.py tests/test_runtime_cache_boundaries.py tests/test_application_diagnostics.py tests/test_backtest_executor_diagnostics.py tests/test_web_session_exports.py tests/test_signal_processor_topn.py tests/test_topn_signal_segments.py tests/test_net_value_merge.py tests/test_broker_plan.py tests/test_broker_edge_regressions.py tests/test_topn_trade_segments_summary.py -m integration -q` -> `110 passed`
  - 必跑验证：`python -m pytest tests/test_offline_smoke.py tests/test_e2e_smoke_single_mode.py -m e2e -q` -> `1 passed`；`python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`；`python tools/perf_smoke.py` -> `elapsed=0.666s`, `compare=0.101s`，使用 `profile.elapsed_sec` 与 baseline `0.108s` 比较后在 `20%` 容差内通过

- 2026-04-04 Batch AC completed
  - marker 覆盖已继续扩到底层 contract 与 broker 场景样例：`tests/test_signal_payload_extra_columns.py`、`tests/test_segment_contracts.py`、`tests/test_segment_order.py`、`tests/test_trade_return_consistency.py` 已冻结为 `unit`；`tests/test_broker_same_day_rebuy.py` 已冻结为 `integration`
  - `tests/test_segment_order.py` 与 `tests/test_trade_return_consistency.py` 已补最小 pytest 包装入口，避免这两类 main-only 脚本继续游离在固定回归入口之外，同时保持原脚本自运行方式不变
  - `tests/test_pytest_marker_contracts.py`、`docs/README.md`、`docs/architecture/README.md`、`docs/architecture/CURRENT_ARCHITECTURE.md` 与本文件中的固定快速回归清单已同步纳入上述模块，继续保持守卫、文档与回归入口一致
  - 本轮 targeted regression：`python -m pytest tests/test_pytest_marker_contracts.py tests/test_signal_payload_extra_columns.py tests/test_segment_contracts.py tests/test_segment_order.py tests/test_broker_same_day_rebuy.py tests/test_trade_return_consistency.py -q` -> `40 passed`
  - marker 回归入口：`python -m pytest tests/test_ai_client_factory.py tests/test_application_assess_summary.py tests/test_config_validation.py tests/test_tool_entrypoints.py tests/test_web_execution.py tests/test_state_machine.py tests/test_signal_precheck.py tests/test_signal_payload_extra_columns.py tests/test_segment_contracts.py tests/test_segment_order.py tests/test_trade_return_consistency.py tests/test_broker_portfolio_allocator.py tests/test_broker_slippage_cost.py tests/test_engine_metrics_summary_only.py tests/test_engine_one_stock.py tests/test_engine_helpers_copy_on_write.py -m unit -q` -> `38 passed`；`python -m pytest tests/test_strategy_validation_service.py tests/test_web_exporter.py web/tests/test_library_regressions.py tests/test_import_boundaries.py tests/test_runtime_cache_boundaries.py tests/test_application_diagnostics.py tests/test_backtest_executor_diagnostics.py tests/test_web_session_exports.py tests/test_signal_processor_topn.py tests/test_topn_signal_segments.py tests/test_net_value_merge.py tests/test_broker_plan.py tests/test_broker_same_day_rebuy.py tests/test_broker_edge_regressions.py tests/test_topn_trade_segments_summary.py -m integration -q` -> `111 passed`
  - 必跑验证：`python -m pytest tests/test_offline_smoke.py tests/test_e2e_smoke_single_mode.py -m e2e -q` -> `1 passed`；`python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`；`python tools/perf_smoke.py` -> `elapsed=0.544s`, `compare=0.097s`，使用 `profile.elapsed_sec` 与 baseline `0.108s` 比较后在 `20%` 容差内通过

- 2026-04-04 Batch AD completed
  - marker 覆盖已补齐这条主线剩余的核心样例：`tests/test_net_value_positions_next_open.py` 与 `tests/test_net_value_positions_close_jit.py` 已冻结为 `unit`；`tests/test_no_signals.py`、`tests/test_trading_allocator_basic.py` 与 `tests/test_broker_weighting_merge.py` 已冻结为 `integration`
  - `tests/test_no_signals.py`、`tests/test_trading_allocator_basic.py`、`tests/test_net_value_positions_next_open.py` 与 `tests/test_net_value_positions_close_jit.py` 已补最小 pytest 包装入口，继续把 main-only 脚本收口进固定回归入口，同时保留原脚本自运行方式
  - `tests/test_pytest_marker_contracts.py`、`docs/README.md`、`docs/architecture/README.md`、`docs/architecture/CURRENT_ARCHITECTURE.md` 与本文件中的固定快速回归清单已同步纳入上述模块；最初锁定的核心 backtest/signal/broker/netvalue 样例集现已完成本轮 marker 收口
  - 本轮 targeted regression：`python -m pytest tests/test_pytest_marker_contracts.py tests/test_no_signals.py tests/test_trading_allocator_basic.py tests/test_net_value_positions_next_open.py tests/test_net_value_positions_close_jit.py tests/test_broker_weighting_merge.py -q` -> `43 passed`
  - marker 回归入口：`python -m pytest tests/test_ai_client_factory.py tests/test_application_assess_summary.py tests/test_config_validation.py tests/test_tool_entrypoints.py tests/test_web_execution.py tests/test_state_machine.py tests/test_signal_precheck.py tests/test_signal_payload_extra_columns.py tests/test_segment_contracts.py tests/test_segment_order.py tests/test_trade_return_consistency.py tests/test_net_value_positions_next_open.py tests/test_net_value_positions_close_jit.py tests/test_broker_portfolio_allocator.py tests/test_broker_slippage_cost.py tests/test_engine_metrics_summary_only.py tests/test_engine_one_stock.py tests/test_engine_helpers_copy_on_write.py -m unit -q` -> `40 passed`；`python -m pytest tests/test_strategy_validation_service.py tests/test_web_exporter.py web/tests/test_library_regressions.py tests/test_import_boundaries.py tests/test_runtime_cache_boundaries.py tests/test_application_diagnostics.py tests/test_backtest_executor_diagnostics.py tests/test_web_session_exports.py tests/test_signal_processor_topn.py tests/test_no_signals.py tests/test_trading_allocator_basic.py tests/test_topn_signal_segments.py tests/test_net_value_merge.py tests/test_broker_plan.py tests/test_broker_weighting_merge.py tests/test_broker_same_day_rebuy.py tests/test_broker_edge_regressions.py tests/test_topn_trade_segments_summary.py -m integration -q` -> `114 passed`
  - 必跑验证：`python -m pytest tests/test_offline_smoke.py tests/test_e2e_smoke_single_mode.py -m e2e -q` -> `1 passed`；`python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`；`python tools/perf_smoke.py` -> `elapsed=0.604s`, `compare=0.104s`，使用 `profile.elapsed_sec` 与 baseline `0.108s` 比较后在 `20%` 容差内通过

- 2026-04-04 Batch AE completed
  - `backtest/portfolio_runner.py` 继续保持单文件 orchestration；本轮把 signal empty/topn empty 返回、curve/assess 的 pipeline-only result、assess TopN 评估失败兜底与 curve plot 触发逻辑继续收口到私有 helper，同时把 `should_write_outputs()` / `plot_net_value` / `compute_metrics` 的重复判断压回 runner 初始化，不新增新的调度层
  - `app/backtest_session_service.py` 已新增私有 strategy contract 绑定 helper 与 completed outcome helper；session 主链继续保持单一 orchestrator，但 strategy contract 赋值、running metadata callback 建立与 completed metadata 收尾不再散落在主流程里
  - `app/runtime_bootstrap_service.py` 继续保持前置 bootstrap 入口；risk threshold warning 已下沉到私有 helper，非 quiet 输出统一走 `ctx.raw_print`，`log_run_start()` / `clear_outputs_if_needed()` 的输出链更一致、也更容易测试
  - 已补 `tests/test_run_modes.py`、`tests/test_runtime_bootstrap_service.py`，冻结 curve mode plot 触发、run-start raw_print 输出、clear-all-table 输出提示与 risk threshold warning 边界
  - 本轮 targeted regression：`python -m pytest tests/test_run_modes.py tests/test_backtest_session_service.py tests/test_runtime_bootstrap_service.py tests/test_backtest_session_metadata.py -q` -> `23 passed`
  - 固定回归护栏：`python -m pytest -m unit -q` -> `134 passed, 314 deselected`；`python -m pytest -m integration -q` -> `133 passed, 315 deselected`；`python -m pytest -m e2e -q` -> `1 passed, 447 deselected`
  - 必跑验证：`python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`；`python tools/perf_smoke.py` -> `elapsed=0.563s`, `compare=0.101s`，使用 `profile.elapsed_sec` 与 baseline `0.108s` 比较后在 `20%` 容差内通过
  - 结论：`K3` 这条“薄 orchestration 继续精修，但禁止新增层级”主线在当前计划范围内已完成，本轮之后默认回到“以固定回归护栏保护后续小步改造”的常态推进方式

- 2026-04-04 Batch AF completed
  - `backtest/results.py` 已补 `PortfolioArtifacts.net_value_df_or_none()`、`PortfolioRunResult.net_value_df_or_none()`、`PortfolioRunResult.require_net_value_df()` 与 `PortfolioRunResult.has_curve_summary_metrics()`；继续保持嵌套结果契约，不新增新的结果层级，只把净值曲线可用性判断收回显式结果对象
  - `app/diagnostics_service.py`、`app/diagnostics/single_run.py`、`app/diagnostics/multi_start.py`、`app/run_summary_service.py`、`app/run_summary_support.py`、`ai/backtest_executor.py`、`web/execution.py`、`web/exporter.py` 与 `web/library.py` 已切到上述访问器，不再在消费侧重复手写 `merged_df` 判空与 `sum_net_value` 列检查
  - 已新增 `tests/test_result_accessors.py`，并在 `tests/test_runtime_cache_boundaries.py` 补结果访问器契约守卫，冻结净值访问器与 curve 摘要判定边界
  - 本轮 targeted regression：`python -m pytest tests/test_result_accessors.py tests/test_runtime_cache_boundaries.py tests/test_web_execution.py tests/test_backtest_executor_diagnostics.py tests/test_application_diagnostics.py tests/test_application_assess_summary.py -q` -> `33 passed`
  - 固定回归护栏：`python -m pytest -m unit -q` -> `138 passed, 314 deselected`；`python -m pytest -m integration -q` -> `133 passed, 319 deselected`；`python -m pytest -m e2e -q` -> `1 passed, 451 deselected`
  - 必跑验证：`python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`；`python tools/perf_smoke.py` -> `elapsed=0.553s`, `compare=0.097s`，使用 `profile.elapsed_sec` 与 baseline `0.108s` 比较后在 `20%` 容差内通过
  - 结论：`K1` 这条“结果契约与消费侧可读性收口”主线在当前保留范围内已完成；本轮没有新增结果大对象、没有引入新框架，也没有牺牲现有热路径性能

- 2026-04-04 Batch AG completed
  - `config/overrides.py` 已把同一 section 内的覆盖应用改成按 dataclass 字段顺序收口；`apply_config_overrides()` 仍保持显式 dataclass replace 模型，但 `paths.data_root`、`paths.signal_data`、`paths.trade_data` 这类相关路径覆盖不再因为 dict 书写顺序或旧 base path 产生错误解析
  - `tests/test_config_overrides.py` 已补相关路径覆盖守卫，冻结“先覆盖 `data_root`，再解析子路径”的当前行为
  - 本轮 targeted regression：`python -m pytest tests/test_config_overrides.py tests/test_config_helper_utils.py tests/test_config_package_exports.py tests/test_app_config.py tests/test_config_sections.py tests/test_import_boundaries.py tests/test_tool_entrypoints.py tests/test_runtime_cache_boundaries.py -q` -> `80 passed`
  - 固定回归护栏：`python -m pytest -m unit -q` -> `139 passed, 314 deselected`；`python -m pytest -m integration -q` -> `133 passed, 320 deselected`；`python -m pytest -m e2e -q` -> `1 passed, 452 deselected`
  - 必跑验证：`python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`；`python tools/perf_smoke.py` -> `elapsed=0.551s`, `compare=0.104s`，使用 `profile.elapsed_sec` 与 baseline `0.108s` 比较后在 `20%` 容差内通过
  - 结论：`K2` 这条“配置解析瘦身，但保持当前运行时模型”主线在当前保留范围内已完成；本轮没有引入 `BaseSettings`、没有改 dataclass + INI + env 模型，也没有增加默认启动成本

- 2026-04-04 Batch AH completed
  - 已新增 `tests/test_documentation_contracts.py`，冻结 `docs/README.md`、`docs/architecture/README.md` 与当前生效计划中的固定快速回归清单，防止文档索引、source-of-truth 入口与推荐回归命令继续漂移
  - `docs/README.md`、`docs/architecture/README.md` 与 `docs/architecture/CURRENT_ARCHITECTURE.md` 已同步补充上述文档守卫说明，当前有效文档入口与固定回归清单现在同时由代码守卫冻结
  - 本轮 targeted regression：`python -m pytest tests/test_documentation_contracts.py tests/test_pytest_marker_contracts.py tests/test_import_boundaries.py tests/test_runtime_cache_boundaries.py tests/test_tool_entrypoints.py -q` -> `85 passed`
  - 固定回归护栏：`python -m pytest -m unit -q` -> `141 passed, 314 deselected`；`python -m pytest -m integration -q` -> `133 passed, 322 deselected`；`python -m pytest -m e2e -q` -> `1 passed, 454 deselected`
  - 必跑验证：`python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`；`python tools/perf_smoke.py` -> `elapsed=0.488s`, `compare=0.088s`，使用 `profile.elapsed_sec` 与 baseline `0.108s` 比较后在 `20%` 容差内通过
  - 结论：`K4` 这条“验证与文档索引收口”主线在当前保留范围内已完成；当前真实架构、当前生效计划与固定快速回归入口已具备文档索引 + 测试守卫双重约束

- 2026-04-04 Batch AI completed
  - 已新增 `tools/run_curated_regression.py`，把固定快速回归入口收口为单点工具，显式维护 `unit` / `integration` / `e2e` 三组推荐样例，并支持 `--group` / `--dry-run`
  - `tests/test_tool_entrypoints.py`、`tests/test_import_boundaries.py` 与 `tests/test_documentation_contracts.py` 已同步补充守卫，冻结工具 dry-run 输出、串行执行顺序、轻量导入边界，以及 `docs/README.md` / `docs/architecture/README.md` / 本文件对固定回归入口的文档口径
  - `README.md`、`docs/README.md`、`docs/architecture/README.md` 与 `docs/architecture/CURRENT_ARCHITECTURE.md` 已改为把 `tools/run_curated_regression.py` 作为固定快速回归入口的单点 source of truth，不再在三份文档里重复维护超长 pytest 命令
  - dry-run 验证：`python tools/run_curated_regression.py --group unit --dry-run`、`python tools/run_curated_regression.py --group integration --dry-run`、`python tools/run_curated_regression.py --group e2e --dry-run` -> 均通过
  - 本轮 targeted regression：`python -m pytest tests/test_tool_entrypoints.py tests/test_import_boundaries.py tests/test_documentation_contracts.py -q` -> `40 passed`
  - 固定回归护栏：`python -m pytest -m unit -q` -> `143 passed, 315 deselected`；`python -m pytest -m integration -q` -> `134 passed, 324 deselected`；`python -m pytest -m e2e -q` -> `1 passed, 457 deselected`
  - 必跑验证：`python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`；`python tools/perf_smoke.py` -> `elapsed=0.495s`, `compare=0.088s`，使用 `profile.elapsed_sec` 与 baseline `0.108s` 比较后在 `20%` 容差内通过
  - 结论：这是在原 K1-K4 完成后的一个低风险后续收口项；没有触碰核心运行链，也没有增加主系统复杂度，但把固定回归入口从“文档块复制”收口成了可执行单点

- 2026-04-04 Batch AJ completed
  - 已完成本轮最终总收尾审计：工作区干净，最近关键提交链为 `2776a0f`（K3 主编排薄层收口）、`8c557d3`（K1 结果契约净值访问收口）、`e21a496`（K2 配置覆盖路径依赖顺序修正）、`825807c`（K4 文档索引与固定回归清单一致性守卫）、`a5f1d0b`（固定快速回归入口单点化）
  - 统一回归入口实测通过：`python tools/run_curated_regression.py --group all` -> `42 passed` + `115 passed` + `1 passed`
  - 文档与分层守卫复核：`python -m pytest tests/test_documentation_contracts.py tests/test_pytest_marker_contracts.py -q` -> `40 passed`
  - 必跑验证：`python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`；`python tools/perf_smoke.py` -> `elapsed=0.535s`, `compare=0.096s`，使用 `profile.elapsed_sec` 与 baseline `0.108s` 比较后在 `20%` 容差内通过
  - 审计结论：当前保留执行项 K1/K2/K3/K4 已全部完成，后续小步 K5 也已完成；现阶段建议进入稳定维护状态，除非新增工作能满足“低风险、可回滚、性能可守、且不新增系统层级”这四个门槛

## 9. 剩余技术债清理主线（2026-04-04 审计后）

本节不引入新的“大计划”，只把当前审计后仍真实存在的技术债按
“值得继续清理 / 已接受但继续观察 / 明确延期”三类收口成可执行清单。

前提保持不变：

- 不降低性能。
- 不新增系统层级。
- 不把单文件 orchestration 改造成框架。
- 不为统一而统一地重写 `legacy/slot/broker`。

### 9.1 优先级总览

#### T1. 值得继续清理（推荐进入下一轮）

1. `ai/web_server.py` 的剩余全局状态与兼容尾巴
2. `backtest/allocation/allocator.py` 热路径可读性收口
3. 文档漂移与命名尾债清理

#### T2. 继续观察，但不建议单独起大改

1. `backtest/constraints.py` / `core/reset_registry.py` 的兼容 fallback 面
2. `config/` 剩余认知成本与局部重复样板

#### T3. 明确接受并延期

1. `legacy/slot/broker` 三引擎并存
2. `backtest/portfolio_runner.py` 单文件 orchestration
3. 测试目录物理迁移（当前继续只用 marker 分层）

### 9.2 T1-1：AI/Web 全局状态与兼容尾巴收口

保留原因：

- 当前 `ai/web_server.py` 仍同时承担路由装配、全局状态、legacy status payload、生成任务桥接。
- 这是非热路径，但属于后续最容易继续堆叠复杂度的区域。

允许范围：

- 删除或收口剩余的双轨状态来源，优先处理：
  - `current_job` / `job_results` / `job_error`
  - `_build_qwen_client()` 这类旧命名兼容 alias
  - legacy status payload 与新 job status 两套出口的边界说明
- 优先把状态收回现有 runtime/helper，不新增新的 service/manager/container。

明确不做：

- 不重写整套 Web/AI 架构。
- 不引入新的后台任务框架。
- 不把 Flask 路由拆成过多层级。

建议落点：

- `ai/web_server.py`
- `ai/web_routes_jobs.py`
- `ai/web_jobs.py`
- `tests/test_ai_web_jobs.py`
- `tests/test_web_progress_state.py`

完成标准：

- job state 只保留一套真实来源。
- legacy status 兼容面缩到最小，并有测试守卫。
- `ai/web_server.py` 不再新增第二套平行状态变量。

建议验证：

```powershell
python -m pytest tests/test_ai_web_jobs.py tests/test_web_progress_state.py tests/test_web_session_exports.py tests/test_web_execution.py -q
python tests/test_offline_smoke.py
python tools/perf_smoke.py
```

### 9.3 T1-2：allocator 热路径可读性继续收口

保留原因：

- `backtest/allocation/allocator.py` 仍是当前最复杂的热路径模块之一。
- 这条线的价值不是“继续抽象”，而是降低未来修改 group-cap / reentry / slot 顺序时的心智负担。

允许范围：

- 只做私有 helper 级整理，优先收口：
  - 递延候选与 relax/strict 回补
  - 候选分配成功后的 segment 写入
  - group 统计与日志计数更新
  - 空槽位续接 / schedule 重复片段
- 保持当前 fast path：局部变量绑定、`check_meta()`、`check_group()`、日循环结构都不回退。

明确不做：

- 不引入责任链、middleware、constraint pipeline。
- 不把 allocator 拆成多层对象图。
- 不为了“更优雅”牺牲热路径确定性。

建议落点：

- `backtest/allocation/allocator.py`
- `backtest/constraints.py`
- `tests/test_allocator_group_cap.py`
- `tests/test_allocator_empty_reentry_mode.py`
- `tests/test_allocator_slot_assignment_mode.py`
- `tests/test_trading_allocator_basic.py`

完成标准：

- 主循环较当前更容易阅读，但执行语义不变。
- `group_cap` / `deferred_signals` / `slot_assignment_mode` 的修改面变小。
- `perf_smoke` 与固定切片核验继续通过。

建议验证：

```powershell
python -m pytest tests/test_allocator_group_cap.py tests/test_allocator_empty_reentry_mode.py tests/test_allocator_slot_assignment_mode.py tests/test_trading_allocator_basic.py tests/test_window_end_next_open.py tests/test_slot_cash_regressions.py -q
python tools/check_topn_slice.py --date 2025-05-16 --top 10
python tests/test_offline_smoke.py
python tools/perf_smoke.py
```

### 9.4 T1-3：文档漂移与命名尾债清理

保留原因：

- 当前真实架构已收口，但仍有少量历史命名留在文档中，容易误导后续维护。
- 这类问题风险低、收益直接，适合作为穿插收尾项。

允许范围：

- 修正文档中的过时路径、旧命名与历史说明。
- 优先清理：
  - `CLAUDE.md` 中对 `strategies/qualified/` 的引用
  - 仍把旧兼容命名写成现行目录结构的描述

明确不做：

- 不再新增一组新的总规划文档。
- 不为文档“完整”复制维护长命令清单；继续以 `tools/run_curated_regression.py` 为单点 source of truth。

建议落点：

- `CLAUDE.md`
- `docs/README.md`
- `docs/architecture/README.md`
- 必要时 `docs/architecture/CURRENT_ARCHITECTURE.md`

完成标准：

- 当前入口文档与真实目录结构一致。
- 文档索引不再继续传播旧命名。

建议验证：

```powershell
python -m pytest tests/test_documentation_contracts.py tests/test_import_boundaries.py -q
```

### 9.5 T2：继续观察项

#### T2-1. 兼容 fallback 面

主要对象：

- `backtest/constraints.py` 中 `HardRuleConstraint.check()`
- `core/reset_registry.py`
- `backtest/signal/processor.py` 中历史策略 fallback
- `ai/auth_system.py` 中旧明文密码迁移兼容

处理原则：

- 优先补“不可误用”的守卫与注释。
- 没有明确调用方收敛证据前，不强删兼容分支。
- 这类项默认跟随相邻功能改动顺手收口，不单独起大批次。

### 9.6 T3：明确接受并延期

#### T3-1. 三引擎并存

- `legacy/slot/broker` 仍是当前最大的领域复杂度来源。
- 但它是产品语义债，不是当前可低风险删除的工程债。
- 只有在业务明确允许合并语义时，才重新评估。

#### T3-2. `portfolio_runner.py` 单文件 orchestration

- 当前继续接受“单文件 + 私有 helper + lazy resolver”的形态。
- 后续只允许继续做文件内收口，不启动框架化改造。

#### T3-3. 测试目录迁移

- 当前测试体系已通过 marker 完成最小分层。
- 不进行 `tests/unit|integration|e2e` 的物理迁移，避免制造低价值 churn。

### 9.7 推荐执行顺序

如进入下一轮，按下面顺序推进：

1. 文档漂移与命名尾债
2. AI/Web 全局状态与兼容尾巴
3. allocator 热路径可读性
4. 兼容 fallback 守卫补强

原因：

- 先做低风险高确定性收尾，避免一开始就进入热路径改动。
- Web/AI 状态债虽不在热路径，但继续放置最容易扩散。
- allocator 放在第三位，确保在文档和外围状态面收干净后再动核心热路径。

- 2026-04-04 Batch AK completed
  - `CLAUDE.md` 已修正文档漂移：`strategies/qualified/` 更新为 `strategies/validated/`，`backtest/portfolio_stage.py` / `backtest/run_result.py` 更新为当前的 `backtest/results.py`
  - `ai/web_server.py` 已删除未再使用的 legacy 生成桥接 `_run_generation*`、`_build_qwen_client()` 与模块级 `current_job/job_results/job_error`；兼容 `/api/status` 继续保留，但仅从 `JOB_STORE` 中的 `JobRecord` 构造 legacy payload
  - `ai/web_generation.py` 已删除；`ai/web_models.py` 也已移除未使用的 `JobState`
  - 已补 `tests/test_ai_web_jobs.py`、`tests/test_documentation_contracts.py` 与 `tests/test_import_boundaries.py` 守卫，冻结 legacy status payload、`CLAUDE.md` 关键路径说明，以及 AI Web 不再回流旧生成桥接/平行状态
  - 本轮 targeted regression：`python -m pytest tests/test_ai_web_jobs.py tests/test_documentation_contracts.py tests/test_import_boundaries.py tests/test_web_security.py -q` -> `46 passed`
  - 必跑验证：`python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`；`python tools/perf_smoke.py` -> `elapsed=0.523s`, `compare=0.092s`，使用 `profile.elapsed_sec` 与 baseline `0.108s` 比较后在 `20%` 容差内通过
  - 结论：T1-3 已完成，T1-1 在“删除历史桥接和平行状态”这一子批次完成；下一步可继续收口 AI/Web 的剩余 compatibility surface 或转入 allocator 热路径可读性主线

- 2026-04-04 Batch AL completed
  - `backtest/allocation/allocator.py` 已把交易段结束位置判定、已分配 segment 写回，以及约束/分散摘要日志收口到私有 helper；主日循环仍保持 `check_meta()` / `check_group()` fast path、局部变量绑定与现有 `group_cap` / `reentry` / `slot_assignment_mode` 语义不变
  - 本轮没有新增约束层级、没有引入 middleware/pipeline，也没有拆出新的 allocator 子模块；仍然坚持“单文件热路径 + 私有 helper”策略
  - 本轮 targeted regression：`python -m pytest tests/test_allocator_group_cap.py tests/test_allocator_empty_reentry_mode.py tests/test_allocator_slot_assignment_mode.py tests/test_trading_allocator_basic.py tests/test_window_end_next_open.py tests/test_slot_cash_regressions.py -q` -> `25 passed`
  - 相关一致性回归：`python -m pytest tests/test_end_to_end_consistency.py tests/test_net_value_merge.py -q` -> `10 passed`
  - 固定切片核验：`python tools/check_topn_slice.py --date 2025-05-16 --top 10 --path output/_compare_results/current/merged_signals.csv` -> `Rows for 2025-05-16: 9`
  - 必跑验证：`python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`；`python tools/perf_smoke.py` -> `elapsed=0.496s`, `compare=0.090s`，使用 `profile.elapsed_sec` 与 baseline `0.108s` 比较后在 `20%` 容差内通过
  - 结论：T1-2 在“segment 边界与写回路径收口”这一子批次完成；allocator 仍是热路径热点，但当前主循环已经比上一版更容易阅读，且未观察到性能回退

- 2026-04-04 Batch AM completed
  - `tools/check_topn_slice.py` 已补自动路径回退：当默认 `paths.signal_data` / `output/pipeline/signal_data` / `output/signal_data` 不存在时，会继续尝试 `output/_compare_results/current|clean/merged_signals.csv`
  - `_resolve_input_path()` 在 auto-resolve 全部缺失时，现会一次性打印所有已搜索路径，避免只报第一条默认路径导致排障成本过高
  - 已补 `tests/test_check_topn_slice.py` 守卫 compare-results fallback 与缺失路径报错形状
  - 本轮 targeted regression：`python -m pytest tests/test_check_topn_slice.py tests/test_tool_entrypoints.py tests/test_import_boundaries.py tests/test_documentation_contracts.py -q` -> `48 passed`
  - 固定切片核验：`python tools/check_topn_slice.py --date 2025-05-16 --top 10` -> `Rows for 2025-05-16: 9`
  - 必跑验证：`python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`；`python tools/perf_smoke.py` -> `elapsed=0.493s`, `compare=0.088s`，使用 `profile.elapsed_sec` 与 baseline `0.108s` 比较后在 `20%` 容差内通过
  - 结论：这是固定验证工具的低风险可用性收口，不触碰主回测链，却能减少后续切片核验因输出路径漂移而中断

- 2026-04-04 Batch AN completed
  - `ai/web_routes_jobs.py` 已本地承接 legacy `/api/status` payload 构造；`WebJobsRoutesRuntime` 不再回传 `build_legacy_status_payload` 回调，而是只暴露 `build_results_payload` 与 `web_logger`
  - `ai/web_server.py` 已删除 `_build_legacy_status_payload()`；server 入口继续只保留 Flask 路由装配、全局 job store/runtime wiring 与真实作业状态来源，不再内联 legacy status 兼容细节
  - 已补强 `tests/test_ai_web_jobs.py`：除了冻结现有 `result_payload` 映射，还新增“缺失结果时通过 builder 构造并缓存 legacy results”的守卫；`tests/test_import_boundaries.py` 也已冻结 `ai/web_server.py` 不再回流 `_build_legacy_status_payload()`
  - 本轮 targeted regression：`python -m pytest tests/test_ai_web_jobs.py tests/test_import_boundaries.py tests/test_documentation_contracts.py tests/test_web_security.py -q` -> `47 passed`
  - 必跑验证：`python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`；`python tools/perf_smoke.py` -> `elapsed=0.584s`, `compare=0.103s`，使用 `profile.elapsed_sec` 与 baseline `0.108s` 比较后在 `20%` 容差内通过
  - 结论：T1-1 在“legacy status payload 本地化收口”这一子批次完成；AI/Web 兼容尾巴已进一步缩小到 jobs 路由模块，后续若继续清理，优先转入 allocator 热路径或兼容 fallback 守卫补强

- 2026-04-04 Batch AO completed
  - `backtest/allocation/allocator.py` 已把 group-cap strict/relax 候选选择与递延回补分支收口到 `_select_next_candidate_signal()`；主日循环不再内联 `sig_idx/deferred_idx/deferred_signals` 的整段状态推进逻辑
  - 本轮仍保持“单文件热路径 + 私有 helper”策略：没有新增 allocator 子模块、没有引入约束 pipeline，也没有改动 `check_meta()` / `check_group()` fast path 与局部变量绑定方式
  - 现有 group-cap 计数语义保持不变：`group_cap_deferred` 仍记录被上限拦下的原始候选数，`group_cap_strict_reject` 仍只在 strict 模式递增，relax 模式下仍会按原顺序从 deferred 队列回补
  - 本轮 targeted regression：`python -m pytest tests/test_allocator_group_cap.py tests/test_allocator_empty_reentry_mode.py tests/test_allocator_slot_assignment_mode.py tests/test_trading_allocator_basic.py tests/test_window_end_next_open.py tests/test_slot_cash_regressions.py -q` -> `25 passed`
  - 相关一致性回归：`python -m pytest tests/test_end_to_end_consistency.py tests/test_net_value_merge.py -q` -> `10 passed`
  - 固定切片核验：`python tools/check_topn_slice.py --date 2025-05-16 --top 10` -> `Rows for 2025-05-16: 9`
  - 必跑验证：`python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`；`python tools/perf_smoke.py` -> `elapsed=0.629s`, `compare=0.118s`，使用 `profile.elapsed_sec` 与 baseline `0.108s` 比较后在 `20%` 容差内通过
  - 结论：T1-2 在“group-cap 候选选择分支收口”这一子批次完成；allocator 主循环进一步减轻嵌套和分支心智负担，同时未观察到性能回退

- 2026-04-04 Batch AP completed
  - `backtest/constraints.py` 中 `HardRuleConstraint.check()` 已从“静默返回 ok”改为安全兼容包装：非热路径调用时会显式委托给 `check_meta()` 或 `is_tradable()`，避免未来调用方误把空兼容壳当成真实约束检查
  - allocator 热路径未受影响：`backtest/allocation/allocator.py` 仍直接绑定 `check_meta = hard_cons.check_meta`，没有引入额外分发层，也没有增加主循环开销
  - `core/reset_registry.py` 在按名字执行未知 callback 时，错误信息现会附带当前可用 callback 名单，降低兼容/测试 fallback 面排障成本
  - 已补 `tests/test_require_next_bar.py`，冻结 `HardRuleConstraint.check()` 的 bar-based 兼容路径与 meta 兼容路径；`tests/test_reset_registry.py` 也已冻结 unknown callback 报错中包含 requested/available 名字
  - 本轮 targeted regression：`python -m pytest tests/test_require_next_bar.py tests/test_reset_registry.py tests/test_documentation_contracts.py -q` -> `12 passed`
  - 必跑验证：`python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`；`python tools/perf_smoke.py` -> `elapsed=0.615s`, `compare=0.120s`，使用 `profile.elapsed_sec` 与 baseline `0.108s` 比较后在 `20%` 容差内通过
  - 结论：T2-1 已开始进入“不可误用守卫补强”子批次；当前没有强删兼容分支，而是先把最危险的 silent fallback 改成可验证、可诊断的兼容包装

- 2026-04-04 Batch AQ completed
  - `backtest/signal/processor.py` 已把策略解析与 `core.market_timing` 装载延后到 index/board filter 真正需要时；普通 TopN 路径不再无条件解析 strategy，已提供 `time_ok` / `board_time_ok` 的历史信号结果也不再被迫走 strategy fallback
  - `run_signal_pipeline()` 不再在入口处统一调用 `resolve_strategy()`；index timing 仅在缺少 `time_ok` 列时才解析 strategy，board timing 仅在缺少可复用 `board_time_ok` 时才解析 strategy/build_board_time_ok
  - 已补 `tests/test_signal_processor_topn.py`，冻结三类边界：普通 TopN 路径不触发 strategy resolution、index timing 缺少 `time_ok` 时会解析 strategy、单板块且已有 `board_time_ok` 时不会再触发 strategy resolution
  - 本轮回归初次观察到 `perf_smoke` 被 cold import 噪声放大；为保持既有“结构化 profile 聚焦真实回测路径”的口径，`tools/profile_backtest.py` 已补 offline smoke runner/import 栈预热，避免一次性模块导入成本被记入 `profile.elapsed_sec`
  - 本轮 targeted regression：`python -m pytest tests/test_signal_processor_topn.py tests/test_signal_precheck.py tests/test_signal_payload_extra_columns.py tests/test_topn_signal_segments.py tests/test_no_signals.py tests/test_profile_backtest_tool.py tests/test_perf_smoke_tool.py tests/test_documentation_contracts.py -q` -> `23 passed`
  - 固定切片核验：`python tools/check_topn_slice.py --date 2025-05-16 --top 10` -> `Rows for 2025-05-16: 9`
  - 必跑验证：`python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`；`python tools/perf_smoke.py` -> `elapsed=0.721s`, `compare=0.090s`，使用 `profile.elapsed_sec` 与 baseline `0.108s` 比较后在 `20%` 容差内通过
  - 结论：T2-1 在“signal processor 历史 strategy fallback 收口”这一子批次继续推进；兼容面进一步缩小，同时性能验证恢复到稳定通过

- 2026-04-04 Batch AR completed
  - `ai/auth_system.py` 已补显式 `pbkdf2` 格式判断 helper；旧明文密码迁移兼容现只处理合法用户 dict 记录，损坏条目会被跳过而不是在启动时打断迁移
  - `SimpleAuthSystem.authenticate()` 现也会先校验用户记录形状；非 dict 记录直接拒绝认证，避免损坏 `users.json` 时兼容分支继续误用
  - 格式损坏的 `pbkdf2_sha256$...` 仍会被视为无效哈希并拒绝认证，不会回退到明文字符串比较成功
  - 已补 `tests/test_security_hardening.py`，冻结三类边界：启动迁移跳过损坏用户记录、合法 legacy plaintext 继续迁移成功、损坏 pbkdf2 记录不会退回明文认证
  - 本轮 targeted regression：`python -m pytest tests/test_security_hardening.py tests/test_documentation_contracts.py tests/test_ai_web_jobs.py tests/test_signal_processor_topn.py tests/test_require_next_bar.py tests/test_reset_registry.py -q` -> `40 passed`
  - 固定切片核验：`python tools/check_topn_slice.py --date 2025-05-16 --top 10` -> `Rows for 2025-05-16: 9`
  - 必跑验证：`python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`；`python tools/perf_smoke.py` -> `elapsed=0.775s`, `compare=0.096s`，使用 `profile.elapsed_sec` 与 baseline `0.108s` 比较后在 `20%` 容差内通过
  - 结论：T2-1 在“auth legacy password 迁移兼容守卫”这一子批次继续推进；没有删除旧明文迁移能力，但把损坏记录与坏格式哈希的误用面进一步缩小

- 2026-04-04 Batch AS completed
  - `ai/web_routes_jobs.py` 已把“按用户读取 job + prune + ownership 校验”收口到私有 helper；`/api/jobs/<id>/status`、`/api/jobs/<id>/results` 与下载路由不再各自重复维护同一段 lookup 逻辑
  - legacy `/api/status` 与 `/api/jobs/<id>/results` 现在复用同一条 result payload cache 路径；缺失 `job.result_payload` 时只会构造一次并回写到 `JobRecord`
  - `ai/web_results.py` 与 `ai/web_routes_jobs.py` 的文件列表输出已统一按大小写无关顺序排序，满足确定性要求并降低前端/测试因 dict 插入顺序漂移造成的抖动
  - 已补 `tests/test_ai_web_jobs.py`：新增结果 payload 文件链接排序守卫、`api_job_results_handler()` 单次构造并缓存守卫，以及 `api_job_status_handler()` 文件列表排序守卫
  - 本轮 targeted regression：`python -m pytest tests/test_ai_web_jobs.py tests/test_import_boundaries.py tests/test_documentation_contracts.py tests/test_web_security.py -q` -> `50 passed`
  - 必跑验证：`python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`；`python tools/perf_smoke.py` -> `elapsed=0.761s`, `compare=0.126s`，使用 `profile.elapsed_sec` 与 baseline `0.108s` 比较后在 `20%` 容差内通过
  - 结论：这是 T1-1/T2-1 之间的一个低风险 AI/Web 收尾子批次；没有引入新 service/facade，却进一步缩小了 jobs 路由中的重复状态面和非确定性输出面

- 2026-04-04 Batch AT completed
  - `web/data_reader.py` 已把 `run_meta/*.json` 扫描改为稳定排序；同时新增私有 stem fallback helper，在 exact module key 缺失时按“最新 `run_id` 优先、key 排序兜底”的规则选择历史运行记录
  - `list_strategies()` 与 `_latest_run_id()` 现复用同一条 fallback 逻辑；策略库读取旧模块名 run_meta 时不再依赖文件枚举顺序或 dict 插入顺序
  - 已新增 `tests/test_web_data_reader.py`，冻结两类边界：`list_strategies()` 会选中 stem fallback 下最新 completed run，`get_strategy_detail()` 也会沿用同一选择结果
  - 本轮 targeted regression：`python -m pytest tests/test_web_data_reader.py tests/test_documentation_contracts.py tests/test_import_boundaries.py -q` -> `40 passed`
  - 必跑验证：`python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`；`python tools/perf_smoke.py` -> `elapsed=0.558s`, `compare=0.069s`，使用 `profile.elapsed_sec` 与 baseline `0.108s` 比较后在 `20%` 容差内通过
  - 结论：这是一个低风险的 Web 读侧确定性收口项；没有触碰回测热路径，却减少了策略库在历史模块名兼容读取上的隐式顺序依赖

- 2026-04-04 Batch AU completed
  - `ai/log_viewer.py` 已把日志文件枚举收口到私有排序 helper；`list_log_files()` 现统一按大小写无关顺序返回 `*.log` 文件名，不再依赖底层文件系统枚举顺序
  - 该改动只影响 AI 日志查看工具与 CLI `--list` 输出，不触碰主回测链、Web 任务状态链或任何热路径
  - 已新增 `tests/test_ai_log_viewer.py`，冻结两类边界：缺失目录返回空列表，以及混合大小写日志文件名按 casefold 顺序输出
  - 本轮 targeted regression：`python -m pytest tests/test_ai_log_viewer.py tests/test_documentation_contracts.py -q` -> `5 passed`
  - 必跑验证：`python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`；`python tools/perf_smoke.py` -> `elapsed=0.558s`, `compare=0.069s`，使用 `profile.elapsed_sec` 与 baseline `0.108s` 比较后在 `20%` 容差内通过
  - 结论：这是一个很小的工具侧确定性收尾项；收益不在架构层，而在于减少日志查看输出在不同环境下的顺序抖动，同时满足仓库既定的确定性约束

- 2026-04-04 Batch AV completed
  - `config/sections_trading.py` 已把 `transaction_cost` / `portfolio` / `trade_constraints` 三个 loader 的 section 级 `pick_*` 包装从函数内联闭包收口为模块私有 helper；builder 主体现在更聚焦字段映射本身
  - 本轮没有改动 `AppConfig`、INI + env override 语义、默认值、lowercase 归一化或数值解析路径；只缩小了同文件内重复样板
  - 相关 config 回归继续由现有测试冻结：`tests/test_config_sections.py`、`tests/test_app_config.py`、`tests/test_config_helper_utils.py`
  - 本轮 targeted regression：`python -m pytest tests/test_config_sections.py tests/test_app_config.py tests/test_config_helper_utils.py -q` -> `29 passed`
  - 必跑验证：`python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`；`python tools/perf_smoke.py` -> `elapsed=0.763s`, `compare=0.075s`，使用 `profile.elapsed_sec` 与 baseline `0.108s` 比较后在 `20%` 容差内通过
  - 结论：这是一个低风险的 config 样板瘦身项；没有新增抽象层，却让交易相关配置 loader 更容易扫描和维护

- 2026-04-04 Batch AW completed
  - `config/sections_runtime.py` 已把 `backtest` / `run` / `performance` / `strategy` 四类 section loader 的局部 `text_/bool_/int_/float_` 闭包统一收口为模块私有 helper；`build_paths()` 也复用了同一条 text helper 路径
  - 本轮没有改变 `RUN_MODE` alias 归一化、`OFFSET_DAYS/LOOKBACK_DAYS` 优先级、`FAST_PIPELINE` 等默认值，也没有触碰 `joblib` 的 `auto` 解析逻辑
  - 相关 config 回归继续由现有测试冻结：`tests/test_config_sections.py`、`tests/test_app_config.py`、`tests/test_config_helper_utils.py`
  - 本轮 targeted regression：`python -m pytest tests/test_config_sections.py tests/test_app_config.py tests/test_config_helper_utils.py -q` -> `29 passed`
  - 必跑验证：`python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`；`python tools/perf_smoke.py` -> `elapsed=0.679s`, `compare=0.080s`，使用 `profile.elapsed_sec` 与 baseline `0.108s` 比较后在 `20%` 容差内通过
  - 结论：这是延续上一批 config loader 收口的一步小改造；收益在于继续减少 section loader 内的样板闭包和阅读跳点，但没有引入新的配置框架或启动成本

- 2026-04-04 Batch AX completed
  - `config/sections_integrations.py` 已把 `mysql` / `tushare` / `ai` / `diagnostics` / `factors` 五类 section loader 的局部 `pick_*` 闭包统一收口为模块私有 helper；provider 默认值、custom env alias 与 bounds clamp 语义保持原状
  - 本轮没有改动 `TUSHARE_TOKEN/TS_TOKEN`、`AI_PROVIDER` 默认模型映射、diagnostics/factors 的 clamp 规则，也没有引入 `BaseSettings` 或新的配置层级
  - 相关 config 回归继续由现有测试冻结：`tests/test_config_sections.py`、`tests/test_app_config.py`、`tests/test_config_helper_utils.py`
  - 本轮 targeted regression：`python -m pytest tests/test_config_sections.py tests/test_app_config.py tests/test_config_helper_utils.py -q` -> `29 passed`
  - 必跑验证：`python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`；`python tools/perf_smoke.py` -> `elapsed=0.609s`, `compare=0.073s`，使用 `profile.elapsed_sec` 与 baseline `0.108s` 比较后在 `20%` 容差内通过
  - 结论：这是 config loader 样板瘦身主线的又一小步；收益主要在于让 integrations loader 更容易逐段阅读和维护，同时继续保持当前 dataclass + INI + env 模型不变

- 2026-04-04 Batch AY completed
  - `ai/web_server.py` 已把作业态与登录限流态从多组平铺模块级变量收口到 `_WebJobState` / `_LoginAttemptState` 两个模块私有 state object；路由装配与 runtime wiring 仍复用原有 `WebJobRuntime` / `WebJobsRoutesRuntime`，没有新增 service/manager 层
  - 本轮没有改变作业状态来源、登录限流窗口、trusted proxy 逻辑或任何 API 形状；只是缩小了 `JOB_*` / `USER_LAST_*` / `LOGIN_*` 这类模块全局状态面的暴露范围
  - 已补 `tests/test_import_boundaries.py`，冻结 `ai/web_server.py` 不再回流平铺的 `JOB_STORE/JOB_LOCK/CONFIG_LOCK/USER_LAST_*/LOGIN_*` 全局变量定义，并要求私有 state object 存在
  - 本轮 targeted regression：`python -m pytest tests/test_ai_web_jobs.py tests/test_import_boundaries.py tests/test_documentation_contracts.py tests/test_web_security.py -q` -> `51 passed`
  - 必跑验证：`python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`；`python tools/perf_smoke.py` -> `elapsed=0.630s`, `compare=0.074s`，使用 `profile.elapsed_sec` 与 baseline `0.108s` 比较后在 `20%` 容差内通过
  - 结论：这是 T1-1 的一个继续收口子批次；收益在于进一步缩小 AI/Web server 的全局状态面，同时不改变现有运行时边界和行为

- 2026-04-04 Batch AZ completed
  - `backtest/allocation/allocator.py` 已把 group-cap 配置解析与初始槽位行构造收口到 `_resolve_group_cap_settings()` / `_build_allocation_slots()`；`build_trade_segments()` 前半段不再把配置归一化、slot bootstrap 与主流程混写在一起
  - 本轮没有改动 allocator 主日循环、`check_meta()` / `check_group()` fast path、group-cap strict/relax 语义、empty-slot reentry 规则或 slot assignment 顺序
  - 本轮 targeted regression：`python -m pytest tests/test_allocator_group_cap.py tests/test_allocator_empty_reentry_mode.py tests/test_allocator_slot_assignment_mode.py tests/test_trading_allocator_basic.py tests/test_window_end_next_open.py tests/test_slot_cash_regressions.py -q` -> `25 passed`
  - 相关一致性回归：`python -m pytest tests/test_end_to_end_consistency.py tests/test_net_value_merge.py -q` -> `10 passed`
  - 固定切片核验：`python tools/check_topn_slice.py --date 2025-05-16 --top 10` -> `Rows for 2025-05-16: 9`
  - 必跑验证：`python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`；`python tools/perf_smoke.py` -> `elapsed=0.578s`, `compare=0.079s`，使用 `profile.elapsed_sec` 与 baseline `0.108s` 比较后在 `20%` 容差内通过
  - 结论：这是 T1-2 的一个低风险可读性子批次；收益集中在 allocator 前置配置/初始化阶段的阅读成本下降，同时没有触碰热路径执行语义

- 2026-04-04 Batch BA completed
  - `backtest/constraints.py` 中 `HardRuleConstraint.check()` 已补 partial meta guard：`meta` / `idx` 现在必须成对提供，避免非热路径兼容调用误把半套 allocator 参数静默回退到 bar-based fallback
  - allocator 热路径不受影响：`backtest/allocation/allocator.py` 仍直接绑定 `check_meta = hard_cons.check_meta`，没有新增任何主循环分发或额外开销
  - 已补 `tests/test_require_next_bar.py`，冻结两类误用：只传 `meta`、或只传 `idx` 时都必须抛 `TypeError`
  - 本轮 targeted regression：`python -m pytest tests/test_require_next_bar.py tests/test_reset_registry.py tests/test_documentation_contracts.py -q` -> `13 passed`
  - 必跑验证：`python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`；`python tools/perf_smoke.py` -> `elapsed=0.558s`, `compare=0.072s`，使用 `profile.elapsed_sec` 与 baseline `0.108s` 比较后在 `20%` 容差内通过
  - 结论：这是 T2-1 的一个小型守卫补强子批次；目标不是删兼容面，而是继续缩小 `HardRuleConstraint.check()` 的误用空间

- 2026-04-04 Batch BB completed
  - `backtest/allocation/allocator.py` 已把 group-cap 配置读取真正切回 `_resolve_group_cap_settings()`，并把 `avail_by_day_idx` 出队、next-date 判定、slot 排序与 staggered reentry 开口判定收口到 `_prepare_day_slots_for_assignment()`
  - 本轮仍坚持“单文件热路径 + 私有 helper”策略：没有新增 allocator 子模块、没有引入 pipeline/manager，也没有改动 `check_meta()` / `check_group()` fast path、group-cap strict/relax 语义或 slot assignment 顺序
  - 本轮 targeted regression：`python -m pytest tests/test_allocator_group_cap.py tests/test_allocator_empty_reentry_mode.py tests/test_allocator_slot_assignment_mode.py tests/test_trading_allocator_basic.py tests/test_window_end_next_open.py tests/test_slot_cash_regressions.py -q` -> `25 passed`
  - 相关一致性回归：`python -m pytest tests/test_end_to_end_consistency.py tests/test_net_value_merge.py -q` -> `10 passed`
  - 固定切片核验：`python tools/check_topn_slice.py --date 2025-05-16 --top 10` -> `Rows for 2025-05-16: 9`
  - 必跑验证：`python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`；`python tools/perf_smoke.py` -> `elapsed=0.573s`, `compare=0.078s`，使用 `profile.elapsed_sec` 与 baseline `0.108s` 比较后在 `20%` 容差内通过
  - 结论：这是 T1-2 的又一个低风险可读性子批次；收益集中在 allocator 主日循环前半段的阅读成本下降，同时继续保持结果一致与性能稳定

- 2026-04-04 Batch BC completed
  - `ai/auth_system.py` 已把用户记录读取收口到 `_get_user_record()`，并补 `_parse_datetime_or_now()` 兜底；损坏 `created_at` 不再在认证时抛异常，`upgrade_to_vip()` / `downgrade_to_user()` 遇到非 dict 用户记录也会安全返回 `False`
  - 本轮没有删除旧明文迁移能力、没有改变 `pbkdf2_sha256` 哈希格式、没有调整登录成功后的自动迁移语义，也没有引入新的认证层级
  - 已补 `tests/test_security_hardening.py`，冻结两类边界：坏 `created_at` 记录仍可完成认证、损坏用户记录上的 VIP 升降级不会再抛异常
  - 本轮 targeted regression：`python -m pytest tests/test_security_hardening.py -q` -> `21 passed`
  - 必跑验证：`python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`；`python tools/perf_smoke.py` -> `elapsed=0.574s`, `compare=0.082s`，使用 `profile.elapsed_sec` 与 baseline `0.108s` 比较后在 `20%` 容差内通过
  - 结论：这是 T2-1 的一个小型兼容守卫补强子批次；目标仍然不是删兼容，而是继续缩小损坏用户数据对 Web 认证路径的打断面

- 2026-04-04 Batch BD completed
  - `core/reset_registry.py` 已补 `_normalize_reset_callback_names()`；`run_reset_callbacks()` 现在接受单个字符串 callback 名并按单项处理，不会再把 `"core.market_timing"` 这类输入误拆成逐字符查表
  - 本轮没有改变默认 reset callback 装载顺序、`reset_all()` 的排序规则或未知 callback 的报错语义；只是把兼容入口的误用面继续缩小
  - 已补 `tests/test_reset_registry.py`，冻结“单字符串输入应按一个 callback 名执行”这一兼容边界
  - 本轮 targeted regression：`python -m pytest tests/test_reset_registry.py -q` -> `5 passed`
  - 必跑验证：`python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`；`python tools/perf_smoke.py` -> `elapsed=0.544s`, `compare=0.063s`，使用 `profile.elapsed_sec` 与 baseline `0.108s` 比较后在 `20%` 容差内通过
  - 结论：这是 T2-1 的一个极小型 guard 收尾批次；收益不在架构层，而在于把 reset fallback API 的一个常见误用形态改成可预测行为

- 2026-04-04 Batch BE completed
  - `backtest/signal/processor.py` 已补预计算 `time_ok` / `board_time_ok` 归一化 helper；历史信号中的 `"false"` / `"0"` / `"true"` 等常见字符串现在会被显式解析，不再被 pandas `astype(bool)` 误判成真值
  - 同时修正了 board filter 的 fallback 判定：现在会区分“所有板块数据都失败，需要跳过过滤”与“板块过滤成功但结果全 False，应当过滤掉全部信号”，避免单板块预计算 `board_time_ok=0` 被错误放行
  - 本轮没有改变 `resolve_strategy()` 的懒加载时机、TopN 排序规则或 `build_board_time_ok` / `build_time_ok` 的接口；只是继续缩小 signal processor 的兼容误用面
  - 已补 `tests/test_signal_processor_topn.py`，冻结三类边界：字符串 `time_ok` 无需策略解析即可生效、字符串 `board_time_ok` 无需策略解析即可生效、非法预计算 `time_ok` 值必须报错
  - 本轮 targeted regression：`python -m pytest tests/test_signal_processor_topn.py tests/test_signal_precheck.py tests/test_signal_payload_extra_columns.py tests/test_topn_signal_segments.py tests/test_no_signals.py tests/test_profile_backtest_tool.py tests/test_perf_smoke_tool.py tests/test_documentation_contracts.py -q` -> `26 passed`
  - 必跑验证：`python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`；`python tools/perf_smoke.py` -> `elapsed=0.530s`, `compare=0.066s`，使用 `profile.elapsed_sec` 与 baseline `0.108s` 比较后在 `20%` 容差内通过
  - 结论：这是 T2-1 的一个高收益小批次；没有引入新层级，却修掉了一个真实的 silent-compat 误判点，并进一步提高了 signal pipeline 的可诊断性

- 2026-04-04 Batch BF completed
  - `core/market_timing.py` 与 `backtest/signal/board_cache.py` 已继续把 timing 标记归一化下沉到更底层：策略返回的 `time_ok` / `board_time_ok` 现在在对齐与缓存阶段就会显式解析真假值，`"false"` / `"0"` 不会再被 `astype(bool)` 误判成真值
  - 本轮没有改变 timing cache key、board cache key、`apply_timing_filter()` 的懒调用条件或 `build_time_ok` / `build_board_time_ok` 的接口；只是继续缩小历史字符串布尔值带来的 silent-compat 面
  - 已新增 `tests/test_market_timing.py`，冻结五类边界：字符串 timing 对齐、策略返回字符串 timing、生效后的 `df['time_ok']` 回填、非法 timing 值报错、board cache 字符串 timing 归一化
  - 本轮 targeted regression：`python -m pytest tests/test_market_timing.py tests/test_signal_processor_topn.py tests/test_signal_precheck.py tests/test_signal_payload_extra_columns.py tests/test_topn_signal_segments.py tests/test_no_signals.py tests/test_import_boundaries.py tests/test_documentation_contracts.py -q` -> `63 passed`
  - 必跑验证：`python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`；`python tools/perf_smoke.py` -> `elapsed=0.545s`, `compare=0.063s`，使用 `profile.elapsed_sec` 与 baseline `0.108s` 比较后在 `20%` 容差内通过
  - 结论：这是 T2-1 的一个底层 guard 收口批次；收益在于把同类真假值误判从 signal processor 一直收口到底层 timing/cache helper，而没有新增任何新的框架层

- 2026-04-04 Batch BG completed
  - `core/market_timing.py` 已把 timing frame 规范化进一步前移到入缓存阶段：`apply_timing_filter()` 现在会通过私有 helper 一次性完成列校验、日期归一化、稳定排序、真假值归一化与重复 `trade_date` 去重，再写入 `_INDEX_TIMING_CACHE`
  - 这样做没有改变 timing cache key、懒调用条件或外部接口，但避免了 cache 中继续保存未规范化原始 timing 数据，也明确冻结了“重复日期保留最后一条”的底层口径
  - 已扩充 `tests/test_market_timing.py`，新增重复 `trade_date` 场景，验证字符串 timing 标记在去重后仍按最后一条记录生效
  - 本轮 targeted regression：`python -m pytest tests/test_market_timing.py tests/test_signal_processor_topn.py tests/test_signal_precheck.py tests/test_signal_payload_extra_columns.py tests/test_topn_signal_segments.py tests/test_no_signals.py tests/test_import_boundaries.py tests/test_documentation_contracts.py -q` -> `64 passed`
  - 必跑验证：`python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`；`python tools/perf_smoke.py` -> `elapsed=0.593s`, `compare=0.072s`，使用 `profile.elapsed_sec` 与 baseline `0.108s` 比较后在 `20%` 容差内通过
  - 结论：这是 T2-1 的一个小型缓存规范化批次；收益在于把 timing cache 的数据口径也显式冻结下来，同时不增加任何新的模块层级

- 2026-04-04 Batch BH completed
  - 已新增 `core/timing_flags.py`，把 `time_ok` / `board_time_ok` 的真假值归一化收口为单一轻量 helper；`backtest/signal/processor.py`、`core/market_timing.py` 与 `backtest/signal/board_cache.py` 不再各自维护一份近似相同的字符串/数值布尔解析逻辑
  - 本轮没有改变 timing filter / board cache 的公开接口、懒加载时机或异常边界：`core.market_timing` 仍保留 `ValueError` 口径，signal/board 层仍继续抛 `DataValidationError`
  - 相关行为继续由既有测试冻结：`tests/test_market_timing.py`、`tests/test_signal_processor_topn.py`

- 2026-04-04 Batch BI completed
  - `tools/perf_smoke.py` 已新增 `PERF_SMOKE_TMP_ROOT` / `PERF_SMOKE_OUTPUT_ROOT` 覆盖入口；本地 ACL 或工作目录残留导致默认 `_tmp` / 输出目录不可写时，可切到显式可写目录继续完成性能 smoke，而无需改 baseline 比较口径
  - 已补 `tests/test_perf_smoke_tool.py`，冻结 perf smoke 对自定义 profile 临时目录与输出目录的尊重行为；结构化 `profile.elapsed_sec` 比较路径保持不变

- 2026-04-04 Batch BJ completed
  - `backtest/allocation/allocator.py` 已把 slot 开仓判定与候选分配主循环收口到私有 helper；主日循环不再同时混写 row empty/reentry 判定、候选 price/meta 检查、约束 skip 计数与 segment 写回分支
  - 本轮仍坚持“单文件热路径 + 私有 helper”策略：没有新增 allocator 子模块、没有引入 pipeline/manager，也没有改动 `check_meta()` / `check_group()` fast path、group-cap strict/relax 语义、slot assignment 顺序或 empty-slot reentry 规则
  - 本轮 targeted regression：`python -m pytest tests/test_allocator_group_cap.py tests/test_allocator_empty_reentry_mode.py tests/test_allocator_slot_assignment_mode.py tests/test_trading_allocator_basic.py tests/test_window_end_next_open.py tests/test_slot_cash_regressions.py -q` -> `25 passed`
  - 相关一致性回归：`python -m pytest tests/test_end_to_end_consistency.py tests/test_net_value_merge.py -q` -> `10 passed`
  - 固定切片核验：`python tools/check_topn_slice.py --date 2025-05-16 --top 10` -> `Rows for 2025-05-16: 9`
  - 必跑验证：`python tests/test_offline_smoke.py` 在设置 `OFFLINE_SMOKE_TMP_ROOT` 后通过；`python tools/perf_smoke.py` 在设置 `OFFLINE_SMOKE_TMP_ROOT`、`PERF_SMOKE_TMP_ROOT` 与 `PERF_SMOKE_OUTPUT_ROOT` 后 `compare=0.069s`，相对 baseline `0.108s` 在 `20%` 容差内通过
  - 结论：这是 T1-2 的又一个低风险可读性子批次；收益集中在 allocator 主循环剩余开仓/分配分支的阅读成本下降，同时继续保持结果一致与性能稳定

- 2026-04-04 Batch BK completed
  - `backtest/allocation/allocator.py` 已继续把日级 signal queue 初始化、slot/day 收尾与 round-robin 游标推进收口到 `_prepare_day_signal_queue()`、`_finalize_slot_for_day()` 与 `_advance_round_robin_cursor()`；主日循环现在更聚焦“按天取槽位、按槽位尝试分配、按天推进游标”
  - 本轮仍坚持“单文件热路径 + 私有 helper”策略：没有新增 allocator 子模块、没有引入 pipeline/manager，也没有改动 `check_meta()` / `check_group()` fast path、group-cap strict/relax 语义、slot assignment 顺序或 empty-slot reentry 规则
  - 本轮 targeted regression：`python -m pytest tests/test_allocator_group_cap.py tests/test_allocator_empty_reentry_mode.py tests/test_allocator_slot_assignment_mode.py tests/test_trading_allocator_basic.py tests/test_window_end_next_open.py tests/test_slot_cash_regressions.py -q` -> `25 passed`
  - 相关一致性回归：`python -m pytest tests/test_end_to_end_consistency.py tests/test_net_value_merge.py -q` -> `10 passed`
  - 固定切片核验：`python tools/check_topn_slice.py --date 2025-05-16 --top 10` -> `Rows for 2025-05-16: 9`
  - 必跑验证：`python tests/test_offline_smoke.py` 在设置 `OFFLINE_SMOKE_TMP_ROOT` 后通过；`python tools/perf_smoke.py` 在设置 `OFFLINE_SMOKE_TMP_ROOT`、`PERF_SMOKE_TMP_ROOT` 与 `PERF_SMOKE_OUTPUT_ROOT` 后 `compare=0.069s`，相对 baseline `0.108s` 在 `20%` 容差内通过
  - 结论：这是 T1-2 的继续收口子批次；收益集中在 allocator 主循环最后几段调度/收尾代码的阅读成本下降，同时继续保持结果一致与性能稳定

- 2026-04-04 Batch BL completed
  - `backtest/allocation/allocator.py` 已把 `_append_segment_rows()`、price meta 构造与 slot schedule priming 继续收口到模块级私有 helper；`build_trade_segments()` 不再内联维护大段价格元数据组装、初始槽位排队与 segment 行拼接细节
  - 本轮仍坚持“单文件热路径 + 私有 helper”策略：没有新增 allocator 子模块、没有引入 pipeline/manager，也没有改动 `check_meta()` / `check_group()` fast path、group-cap strict/relax 语义、slot assignment 顺序或 empty-slot reentry 规则
  - 本轮 targeted regression：`python -m pytest tests/test_allocator_group_cap.py tests/test_allocator_empty_reentry_mode.py tests/test_allocator_slot_assignment_mode.py tests/test_trading_allocator_basic.py tests/test_window_end_next_open.py tests/test_slot_cash_regressions.py -q` -> `25 passed`
  - 相关一致性回归：`python -m pytest tests/test_end_to_end_consistency.py tests/test_net_value_merge.py -q` -> `10 passed`
  - 固定切片核验：`python tools/check_topn_slice.py --date 2025-05-16 --top 10` -> `Rows for 2025-05-16: 9`
  - 必跑验证：`python tests/test_offline_smoke.py` 在设置 `OFFLINE_SMOKE_TMP_ROOT` 后通过；`python tools/perf_smoke.py` 在设置 `OFFLINE_SMOKE_TMP_ROOT`、`PERF_SMOKE_TMP_ROOT` 与 `PERF_SMOKE_OUTPUT_ROOT` 后 `compare=0.062s`，相对 baseline `0.108s` 在 `20%` 容差内通过
  - 结论：`T1-2` 这条 allocator 热路径可读性主线在当前“低风险、单文件、私有 helper 收口”的范围内可视为完成；后续默认不再主动拆这条线，除非出现新的真实语义痛点或回归证据

- 2026-04-04 Batch BM completed
  - 已新增 `docs/architecture/TECH_DEBT_REMEDIATION_PLAN_2026-04-04.md`，把本轮技术债清单逐项审计为 `confirmed/partial/stale`，并明确“先清测试/文档、后碰运行时”的批次顺序；执行前提已显式写为“不增加系统复杂度 + 默认性能余量紧张”
  - `docs/README.md` 与 `docs/architecture/README.md` 已同步索引新文档，主计划仍保持 `docs/architecture/MAINTAINABILITY_KEEP_DEFER_EXECUTION_PLAN_2026-04-03.md` 为唯一生效高层约束
  - `tests_support/__init__.py` 已切到 lazy re-export，`import tests_support.offline_smoke_support` 不会再因包级导出提前拉起 `pandas`
  - 已保留并继续使用 `tests_support/env.py` 与 `tests_support/local_data.py` 两个共享 helper，代表性测试 `tests/test_basic.py`、`tests/test_e2e_smoke_single_mode.py`、`tests/test_factor_runner_offline.py`、`tests/test_end_to_end_consistency.py` 与 `tests_support/offline_smoke_support.py` 已收口环境变量 restore / 本地 CSV 样板重复
  - 已新增 `tests/test_tests_support_helpers.py`，冻结 `temporary_env()` 的 restore/reload 语义与 `write_local_market_dataset()` 的本地样本写盘契约
  - `tests/test_basic.py` 现不再在 import 阶段污染 `FAST_PIPELINE`；固定样本目录改到可写 temp 路径，并在样本已存在时跳过重复重写
  - `tests_support/offline_smoke_support.py` 现会在 `_pytest_tmp` / perf smoke 指定路径 ACL 不可写时自动回退到可写 tmp root，减少 Windows 本地回归因目录权限失败
  - 本轮 targeted regression：`python -m pytest tests/test_tests_support_helpers.py tests/test_basic.py tests/test_e2e_smoke_single_mode.py tests/test_factor_runner_offline.py tests/test_end_to_end_consistency.py tests/test_documentation_contracts.py tests/test_import_boundaries.py::test_offline_smoke_support_import_stays_lightweight -q` -> `17 passed`
  - 必跑验证：`python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`
  - 性能 smoke：在设置 `OFFLINE_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\offline_smoke_tmp`、`PERF_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\perf_smoke_tmp`、`PERF_SMOKE_OUTPUT_ROOT=C:\Users\11705\.codex\memories\perf_smoke_output` 后执行 `python tools/perf_smoke.py` -> `compare=0.104s`，相对 baseline `0.108s` 在 `20%` 容差内通过
  - 结论：这是一批纯“测试基础设施 + 文档索引 + Windows 本地可执行性”清债，不触碰生产热路径，却显著降低了后续继续清债时的摩擦成本

- 2026-04-04 Batch BN completed
  - 已继续清理测试环境变量污染主线：`tests/test_allocator_group_cap.py`、`tests/test_allocator_empty_reentry_mode.py`、`tests/test_allocator_slot_assignment_mode.py`、`tests/test_broker_same_day_rebuy.py`、`tests/test_broker_weighting_merge.py`、`tests/test_execution_policy_propagation.py`、`tests/test_logging_quiet.py`、`tests/test_no_signals.py`、`tests/test_p0_regressions.py`、`tests/test_signal_processor_topn.py`、`tests/test_slot_cash_regressions.py`、`tests/test_state_machine.py`、`tests/test_trading_allocator_basic.py` 与 `tests/test_window_end_next_open.py` 已统一切到 `tests_support.temporary_env()`
  - 本轮没有新增 fixture 框架、没有引入测试基类或全局 monkeypatch 机制；仍然坚持“轻 helper + 就地覆盖字典”的低复杂度策略
  - 清理后重新扫描 `tests/` 中的 `os.environ[...]` / `os.environ.pop(...)`，剩余直接使用仅保留在 `tests/test_import_boundaries.py` 的子进程脚本片段，以及 `tests/test_tests_support_helpers.py` 对 helper 行为本身的断言
  - 本轮 targeted regression：`python -m pytest tests/test_allocator_group_cap.py tests/test_allocator_empty_reentry_mode.py tests/test_allocator_slot_assignment_mode.py tests/test_broker_same_day_rebuy.py tests/test_broker_weighting_merge.py tests/test_execution_policy_propagation.py tests/test_logging_quiet.py tests/test_no_signals.py tests/test_p0_regressions.py tests/test_signal_processor_topn.py tests/test_slot_cash_regressions.py tests/test_state_machine.py tests/test_trading_allocator_basic.py tests/test_window_end_next_open.py -q` -> `48 passed`
  - 补充守卫：`python -m pytest tests/test_import_boundaries.py::test_offline_smoke_support_import_stays_lightweight tests/test_documentation_contracts.py -q` -> `4 passed`
  - 必跑验证：`python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`
  - 性能 smoke：在设置 `OFFLINE_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\offline_smoke_tmp`、`PERF_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\perf_smoke_tmp`、`PERF_SMOKE_OUTPUT_ROOT=C:\Users\11705\.codex\memories\perf_smoke_output` 后执行 `python tools/perf_smoke.py` -> `compare=0.100s`，相对 baseline `0.108s` 在 `20%` 容差内通过
  - 结论：测试环境污染这条低风险主线可视为基本收口；后续若新增 env-heavy 回归样例，默认直接复用 `temporary_env()`，不再回退到手写 restore 样板

- 2026-04-04 Batch BO completed
  - `core/runtime_reset.py` 已补边界说明：`clear_strategy_cache=False` 只影响 `core.strategy_runtime.clear_loaded_strategy_cache`，不会放过 timing / board / state-machine / JIT warning 这类其余运行时 reset callback
  - `tests/test_runtime_reset.py` 已新增运行时守卫，冻结两类边界：默认 `reset_runtime_state()` 必须清空 `core.market_timing._INDEX_TIMING_CACHE` 与 `backtest.signal.board_cache._BOARD_TIME_CACHE`；关闭 `clear_strategy_cache` 时，这两类缓存仍必须清空，但已加载策略模块对象可继续复用
  - 本轮没有引入新的 reset manager、缓存容器或后台清理线程；只是继续把“进程级全局缓存只能通过统一 reset 入口复位”的边界显式化
  - 本轮 targeted regression：`python -m pytest tests/test_runtime_reset.py tests/test_market_timing.py tests/test_reset_registry.py -q` -> `15 passed`
  - 文档守卫：`python -m pytest tests/test_documentation_contracts.py -q` -> `3 passed`
  - 必跑验证：`python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`
  - 性能 smoke：在设置 `OFFLINE_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\offline_smoke_tmp`、`PERF_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\perf_smoke_tmp`、`PERF_SMOKE_OUTPUT_ROOT=C:\Users\11705\.codex\memories\perf_smoke_output` 后执行 `python tools/perf_smoke.py` -> `compare=0.081s`，相对 baseline `0.108s` 在 `20%` 容差内通过
  - 结论：这是一条纯 boundary-guard 清债；没有重做全局缓存模型，但把“哪些缓存一定要被 reset 入口带走”冻结成了可回归验证的契约

- 2026-04-04 Batch BP completed
  - `strategies/strategy_loader.py` 已补路径安全边界说明：默认只允许项目根目录与 `strategies/` 目录内的模块/文件路径；项目外文件路径必须显式设置 `ALLOW_UNSAFE_STRATEGY_PATH=1` 才能加载
  - `tests/test_strategy_loader_contract.py` 已新增两类守卫：默认情况下外部策略文件必须抛 `PermissionError`，显式 opt-in 后才允许加载，并继续记录 `loading_strategy_outside_repo` warning
  - 本轮没有新增策略沙箱、签名校验器或额外的导入代理层；只是继续把现有 escape hatch 的默认拒绝口径冻结为测试契约
  - 本轮 targeted regression：`python -m pytest tests/test_strategy_loader_contract.py tests/test_tool_entrypoints.py -q` -> `8 passed`
  - 文档守卫：`python -m pytest tests/test_documentation_contracts.py -q` -> `3 passed`
  - 必跑验证：`python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`
  - 性能 smoke：在设置 `OFFLINE_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\offline_smoke_tmp`、`PERF_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\perf_smoke_tmp`、`PERF_SMOKE_OUTPUT_ROOT=C:\Users\11705\.codex\memories\perf_smoke_output` 后执行 `python tools/perf_smoke.py` -> `compare=0.114s`，相对 baseline `0.108s` 在 `20%` 容差内通过
  - 结论：这是一条“保留 escape hatch，但把默认安全边界写清并冻住”的低风险清债；没有提高系统复杂度，却减少了动态外部路径加载被误用的空间

- 2026-04-04 Batch BQ completed
  - `web/progress_state.py` 的 `snapshot_progress()` 已改为返回脱离 live state 的浅快照：轮询方拿到的 `results` 列表及其中的结果字典不再直接共享后台线程内部的可变对象
  - `tests/test_web_progress_state.py` 已补 helper 守卫，冻结“修改 snapshot 不得反向污染原始 progress state”这条边界
  - `web/tests/test_library_regressions.py` 已补 Web library 守卫：`get_progress()` 返回值不得污染内部 `_progress`；后台线程若在 `thread.start()` 阶段失败，必须把进度态恢复到 idle，避免卡死在 `running=True`
  - 本轮没有新增新的 progress manager、事件总线或并发协调层；只是把既有进度轮询口径做成更安全的只读快照
  - 本轮 targeted regression：`python -m pytest tests/test_web_progress_state.py web/tests/test_library_regressions.py tests/test_web_session_exports.py -q` -> `16 passed`
  - 文档守卫：`python -m pytest tests/test_documentation_contracts.py -q` -> `3 passed`
  - 必跑验证：`python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`
  - 性能 smoke：在设置 `OFFLINE_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\offline_smoke_tmp`、`PERF_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\perf_smoke_tmp`、`PERF_SMOKE_OUTPUT_ROOT=C:\Users\11705\.codex\memories\perf_smoke_output` 后执行 `python tools/perf_smoke.py` -> `compare=0.094s`，相对 baseline `0.108s` 在 `20%` 容差内通过
  - 结论：这是对 Web 进度全局态的一次低风险收口；没有改变后台线程模型，但缩小了轮询读侧误改内部状态的竞态面

- 2026-04-04 Batch BR completed
  - `strategies/strategy_loader.py` 已补 contract 边界说明：`validate_strategy()` 只校验静态 `STRATEGY_META`，不会在加载时执行 `trade_function()` 做行为级验证
  - `tests/test_strategy_loader_contract.py` 已新增守卫：含“运行即抛错”`trade_function()` 的合法策略模块仍应被成功加载，只有调用 `trade_function()` 本身时才允许触发该异常
  - 本轮没有把加载器升级成更重的行为验证器，也没有把 `trade_function` smoke/check 挂到普通导入链上；行为级验证仍保留给专门的 strategy validation 流程
  - 本轮 targeted regression：`python -m pytest tests/test_strategy_loader_contract.py tests/test_tool_entrypoints.py -q` -> `9 passed`
  - 文档守卫：`python -m pytest tests/test_documentation_contracts.py -q` -> `3 passed`
  - 必跑验证：`python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`
  - 性能 smoke：在设置 `OFFLINE_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\offline_smoke_tmp`、`PERF_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\perf_smoke_tmp`、`PERF_SMOKE_OUTPUT_ROOT=C:\Users\11705\.codex\memories\perf_smoke_output` 后执行 `python tools/perf_smoke.py` -> `compare=0.101s`，相对 baseline `0.108s` 在 `20%` 容差内通过
  - 结论：这是对“策略加载 vs 行为验真”边界的一次低风险冻结；没有增加导入链复杂度，却降低了未来把重验证误塞进加载器的风险

- 2026-04-04 Batch BS completed
  - `tests/test_config_sections.py` 已补 `build_run()` 守卫，冻结 `pydantic_validate=False` 与 `pydantic_validate_sample=200` 的默认配置口径，并验证 `PYDANTIC_VALIDATE` / `PYDANTIC_VALIDATE_SAMPLE` 环境覆盖仍然生效
  - `README.md` 与 `docs/validation/pydantic.md` 已补使用说明：默认关闭 Pydantic 校验是显式的性能取舍，推荐仅在数据接入排查、离线审计、CI 守卫与疑难脏数据复现时临时开启，而不是在常规大批量回测中常开
  - 本轮没有改动默认配置值、没有把 Pydantic 拉回启动主链，也没有新增运行时校验层；只是继续把“默认关闭、按需开启”的既有策略冻结成测试与文档契约
  - 本轮 targeted regression：`python -m pytest tests/test_config_sections.py -q` -> `22 passed`
  - 文档守卫：`python -m pytest tests/test_documentation_contracts.py -q` -> `3 passed`
  - 必跑验证：`python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`
  - 性能 smoke：在设置 `OFFLINE_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\offline_smoke_tmp`、`PERF_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\perf_smoke_tmp`、`PERF_SMOKE_OUTPUT_ROOT=C:\Users\11705\.codex\memories\perf_smoke_output` 后执行 `python tools/perf_smoke.py` -> `compare=0.069s`，相对 baseline `0.108s` 在 `20%` 容差内通过
  - 结论：这是对 Pydantic 默认关闭策略的一次低风险清债；收益不在功能变化，而在于把“性能优先下的显式取舍”解释清楚并冻结为可回归验证的配置边界

- 2026-04-04 Batch BT completed
  - `data/mysql_support.py` 已补边界说明：当前 MySQL engine 不是“没有连接池管理”，而是显式采用保守单连接池（`pool_size=1`, `max_overflow=0`）与 URL 级 engine cache，以避免批量回测链静默放大并发连接数
  - 已新增 `tests/test_mysql_support.py`，冻结两类行为：同一 URL 只创建一次 engine 且保留 `pool_pre_ping=True/pool_size=1/max_overflow=0`；`access denied` 时允许回退到本地配置，并把成功 fallback 的 engine 缓存到 fallback URL
  - 本轮没有引入新的连接池管理层、repository 层或运行时代理；只是把现有保守策略变成显式文档与测试契约
  - 本轮 targeted regression：`python -m pytest tests/test_mysql_support.py tests/test_read_thsindex_fallback.py -q` -> `2 passed`
  - 文档守卫：`python -m pytest tests/test_documentation_contracts.py -q` -> `3 passed`
  - 必跑验证：`python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`
  - 性能 smoke：在设置 `OFFLINE_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\offline_smoke_tmp`、`PERF_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\perf_smoke_tmp`、`PERF_SMOKE_OUTPUT_ROOT=C:\Users\11705\.codex\memories\perf_smoke_output` 后重跑 `python tools/perf_smoke.py` -> `compare=0.086s`，相对 baseline `0.108s` 在 `20%` 容差内通过
  - 结论：这是对 MySQL 支撑层的一次低风险边界冻结；没有提高数据访问复杂度，却把“保守单连接池 + 明确 fallback”这条既有策略说清并锁定了

- 2026-04-04 Batch BU completed
  - `tests/test_app_config.py` 已补两类优先级守卫，冻结 `config.ini < config.local.ini < env` 这条既有覆盖口径
  - `README.md` 已补配置速查说明：团队默认值放 `config.ini`，本机覆盖放 `config.local.ini`，当前命令必须强制覆盖的开关再放环境变量
  - 本轮没有改动 `AppConfig`、`ConfigParser` 装载模型或 section builder 结构；只是把已有三层覆盖规则补成显式测试与简明文档
  - 本轮 targeted regression：`python -m pytest tests/test_app_config.py tests/test_config_sections.py -q` -> `28 passed`
  - 文档守卫：`python -m pytest tests/test_documentation_contracts.py -q` -> `3 passed`
  - 必跑验证：`python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`
  - 性能 smoke：在设置 `OFFLINE_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\offline_smoke_tmp`、`PERF_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\perf_smoke_tmp`、`PERF_SMOKE_OUTPUT_ROOT=C:\Users\11705\.codex\memories\perf_smoke_output` 后执行 `python tools/perf_smoke.py` -> `compare=0.106s`，相对 baseline `0.108s` 在 `20%` 容差内通过
  - 结论：这是对配置层复杂度的一次低风险收口；没有引入新配置框架，却把三层覆盖的真实优先级说清并冻结成可回归验证的契约

- 2026-04-05 Batch BV completed
  - `data/local_source.py` 与 `data/trade_calendar.py` 已补边界说明：`LOCAL_DATA_DIR/SAMPLE_DATA_DIR` 解析 helper 保留轻量重复实现，不跨模块抽共享 resolver，以避免额外依赖与耦合
  - 已新增 `tests/test_local_data_roots.py`，冻结两处 helper 的共同口径：`LOCAL_DATA_DIR` 优先于 `SAMPLE_DATA_DIR`，且都返回 `Path.resolve()` 后的绝对路径
  - 本轮没有尝试把本地行情与 trade calendar 的本地路径解析强行抽到共享层；仍然遵守“优先保持边界简单，不为去重引入新依赖”的约束
  - 本轮 targeted regression：`python -m pytest tests/test_local_data_roots.py tests/test_local_source.py -q` -> `5 passed`
  - 文档守卫：`python -m pytest tests/test_documentation_contracts.py -q` -> `3 passed`
  - 必跑验证：`python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`
  - 性能 smoke：在设置 `OFFLINE_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\offline_smoke_tmp`、`PERF_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\perf_smoke_tmp`、`PERF_SMOKE_OUTPUT_ROOT=C:\Users\11705\.codex\memories\perf_smoke_output` 后执行 `python tools/perf_smoke.py` -> `compare=0.090s`，相对 baseline `0.108s` 在 `20%` 容差内通过
  - 结论：这是对本地数据源边界的一次低风险收口；没有增加共享层复杂度，却把两处允许保留的轻量重复实现冻结成了可验证契约

- 2026-04-05 Batch BW completed
  - `data/trade_calendar.py` 已补本地 CSV 回退说明：当启用本地数据目录时，会优先读取 `trade_calendar.csv`，并接受 `cal_date` / `trade_date` / `date` 三种日期列名，然后再回退到 Tushare
  - 已新增 `tests/test_trade_calendar_local.py`，冻结两类边界：本地 `trade_calendar.csv` 会先按 `cal_date` 稳定排序；缺少受支持日期列时必须带文件路径抛出 `DataValidationError`
  - 本轮没有改动 trade calendar 的远端拉取逻辑、缓存层或日期偏移算法；只是把本地 CSV 回退这条已有兼容链补成显式契约
  - 本轮 targeted regression：`python -m pytest tests/test_trade_calendar_local.py tests/test_local_data_roots.py -q` -> `6 passed`
  - 文档守卫：`python -m pytest tests/test_documentation_contracts.py -q` -> `3 passed`
  - 必跑验证：`python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`
  - 性能 smoke：在设置 `OFFLINE_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\offline_smoke_tmp`、`PERF_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\perf_smoke_tmp`、`PERF_SMOKE_OUTPUT_ROOT=C:\Users\11705\.codex\memories\perf_smoke_output` 后执行 `python tools/perf_smoke.py` -> `compare=0.086s`，相对 baseline `0.108s` 在 `20%` 容差内通过
  - 结论：这是对本地 trade calendar 数据验证的一次低风险补强；没有引入新层级，却进一步缩小了本地样本格式漂移导致的静默问题面

- 2026-04-05 Batch BX completed
  - `tests/test_web_session_exports.py` 已补 `web.backtest_runner` 的运行态守卫，收口到与 `web.library` 同级别的全局进度边界覆盖
  - 新增覆盖三类行为：并发启动时只能有一个请求成功；`get_progress()` 返回的 snapshot 不得反向污染内部 `_progress`；后台线程若在 `thread.start()` 阶段失败，必须恢复 idle 状态，避免卡死在 `running=True`
  - 本轮没有新增新的 backtest-runner manager、事件通道或并发协调层；只是把现有后台线程 + progress-state 口径进一步冻结成测试契约
  - 本轮 targeted regression：`python -m pytest tests/test_web_session_exports.py tests/test_web_progress_state.py web/tests/test_library_regressions.py -q` -> `19 passed`
  - 文档守卫：`python -m pytest tests/test_documentation_contracts.py -q` -> `3 passed`
  - 必跑验证：`python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`
  - 性能 smoke：在设置 `OFFLINE_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\offline_smoke_tmp`、`PERF_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\perf_smoke_tmp`、`PERF_SMOKE_OUTPUT_ROOT=C:\Users\11705\.codex\memories\perf_smoke_output` 后执行 `python tools/perf_smoke.py` -> `compare=0.074s`，相对 baseline `0.108s` 在 `20%` 容差内通过
  - 结论：这是对 Web 批跑全局态的一次低风险 guard 补强；没有改变线程模型，却继续缩小了进度态被误读/误改或启动失败残留的风险面

- 2026-04-05 Batch BY completed
  - `config/app_config.py` 已补边界说明：`get_config()` 返回进程级配置快照；环境变量或文件变更只有在 `reload=True` 时才会重新观察到
  - `tests/test_app_config.py` 已新增守卫：首次缓存后直接变更环境变量，不会影响已缓存配置；只有 `get_config(reload=True)` 才会刷新为新值
  - `README.md` 也已补一行速查说明，提醒命令期动态改 env 后若当前进程已装载配置，需要显式调用 `get_config(reload=True)`
  - 本轮没有更换配置缓存模型、没有删除 `_CONFIG_CACHE/_CONFIG_LOCK`，也没有引入新的配置管理层；只是把现有快照语义冻结成更清晰的测试与文档契约
  - 本轮 targeted regression：`python -m pytest tests/test_app_config.py tests/test_config_sections.py -q` -> `29 passed`
  - 文档守卫：`python -m pytest tests/test_documentation_contracts.py -q` -> `3 passed`
  - 必跑验证：`python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`
  - 性能 smoke：在设置 `OFFLINE_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\offline_smoke_tmp`、`PERF_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\perf_smoke_tmp`、`PERF_SMOKE_OUTPUT_ROOT=C:\Users\11705\.codex\memories\perf_smoke_output` 后执行 `python tools/perf_smoke.py` -> `compare=0.098s`，相对 baseline `0.108s` 在 `20%` 容差内通过
  - 结论：这是对配置全局缓存语义的一次低风险收口；没有提高系统复杂度，却把“缓存何时刷新”这条真实边界从隐式行为变成了显式契约

- 2026-04-05 Batch BZ completed
  - `data/mysql_support.py` 已补 fallback 触发边界说明：只有明确的认证失败才会走本地配置回退；其余 SQLAlchemy 错误应直接带 `db/url` 上下文失败
  - `tests/test_mysql_support.py` 已新增守卫：非认证类 SQLAlchemy 错误不得误触发 `_load_mysql_cfg_from_files()`，并且抛出的 `DataSourceError` 必须保留 `db='stock_data'`、目标 URL 与原始错误文本
  - 本轮没有新增新的重试层、fallback 策略层或数据库代理；只是继续把 MySQL 支撑层的错误边界冻结成可回归验证的契约
  - 本轮 targeted regression：`python -m pytest tests/test_mysql_support.py tests/test_read_thsindex_fallback.py -q` -> `3 passed`
  - 文档守卫：`python -m pytest tests/test_documentation_contracts.py -q` -> `3 passed`
  - 必跑验证：`python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`
  - 性能 smoke：在设置 `OFFLINE_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\offline_smoke_tmp`、`PERF_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\perf_smoke_tmp`、`PERF_SMOKE_OUTPUT_ROOT=C:\Users\11705\.codex\memories\perf_smoke_output` 后执行 `python tools/perf_smoke.py` -> `compare=0.090s`，相对 baseline `0.108s` 在 `20%` 容差内通过
  - 结论：这是对 MySQL 错误诊断边界的一次低风险补强；没有增加数据访问复杂度，却减少了非认证错误被误判成 fallback 场景的空间

- 2026-04-05 Batch CA completed
  - `backtest/engine_batch_worker.py` 已补 worker 初始化边界说明：共享价格缓存代理按 shared-cache signature 复用，而策略/运行时状态继续由 `_ensure_batch_worker_runtime()` 重新解析
  - `tests/test_batch_session_cache.py` 已新增两类 worker 守卫：shared-cache signature 不变时复用同一 `_WorkerSharedPriceCacheProxy`；signature 改变时必须重建 proxy，避免跨批次误复用旧代理壳
  - 本轮没有改动 joblib backend 选择、worker strategy reset 逻辑或 batch 主执行链；只是把 worker 共享缓存壳的复用/重建边界冻结成测试契约
  - 本轮 targeted regression：`python -m pytest tests/test_batch_session_cache.py -q` -> `29 passed`
  - 文档守卫：`python -m pytest tests/test_documentation_contracts.py -q` -> `3 passed`
  - 必跑验证：`python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`
  - 性能 smoke：在设置 `OFFLINE_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\offline_smoke_tmp`、`PERF_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\perf_smoke_tmp`、`PERF_SMOKE_OUTPUT_ROOT=C:\Users\11705\.codex\memories\perf_smoke_output` 后执行 `python tools/perf_smoke.py` -> `compare=0.065s`，相对 baseline `0.108s` 在 `20%` 容差内通过
  - 结论：这是对 batch worker 共享状态的一次低风险补强；没有引入新并发抽象，却把“什么情况下复用代理、什么情况下必须重建”说清并冻结了

- 2026-04-05 Batch CB completed
  - `core/market_timing.py` 已补 timing cache key 边界说明：默认 cache 只按 timing builder + 回测窗口划分；只有显式设置 `_timing_cache_by_stock=True` 的 builder 才会按股票拆分 cache
  - `tests/test_market_timing.py` 已新增双向守卫：默认情况下不同股票会复用同一 timing cache；显式 opt-in 后才允许按股票拆分 cache
  - 本轮没有改动 timing cache key 的实际组成、没有新增缓存容器，也没有改变 `apply_timing_filter()` 的公开接口；只是把“按股票拆分 cache 需要显式 opt-in”冻结成更清晰的测试契约
  - 本轮 targeted regression：`python -m pytest tests/test_market_timing.py tests/test_runtime_reset.py -q` -> `12 passed`
  - 文档守卫：`python -m pytest tests/test_documentation_contracts.py -q` -> `3 passed`
  - 必跑验证：`python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`
  - 性能 smoke：在设置 `OFFLINE_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\offline_smoke_tmp`、`PERF_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\perf_smoke_tmp`、`PERF_SMOKE_OUTPUT_ROOT=C:\Users\11705\.codex\memories\perf_smoke_output` 后执行 `python tools/perf_smoke.py` -> `compare=0.073s`，相对 baseline `0.108s` 在 `20%` 容差内通过
  - 结论：这是对 timing 全局缓存边界的一次低风险补强；没有改变缓存模型，却把“默认共享 vs 显式按股票拆分”的真实语义说清并冻结了

- 2026-04-05 Batch CC completed
  - `data/local_source.py` 已补本地价格文件解析顺序说明：优先 `prices/<symbol>.csv`，其次根目录，再回退到下划线别名，保持历史样本布局兼容但避免路径选择漂移
  - `tests/test_local_source.py` 已新增两类守卫：候选路径选择顺序稳定；缺少点号文件名时允许回退到历史下划线别名
  - 本轮没有新增新的本地数据索引层、目录扫描层或统一文件发现器；只是把现有本地价格文件解析顺序冻结成测试契约
  - 本轮 targeted regression：`python -m pytest tests/test_local_source.py tests/test_local_data_roots.py tests/test_trade_calendar_local.py -q` -> `9 passed`
  - 文档守卫：`python -m pytest tests/test_documentation_contracts.py -q` -> `3 passed`
  - 必跑验证：`python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`
  - 性能 smoke：在设置 `OFFLINE_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\offline_smoke_tmp`、`PERF_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\perf_smoke_tmp`、`PERF_SMOKE_OUTPUT_ROOT=C:\Users\11705\.codex\memories\perf_smoke_output` 后执行 `python tools/perf_smoke.py` -> `compare=0.072s`，相对 baseline `0.108s` 在 `20%` 容差内通过
  - 结论：这是对本地行情文件发现边界的一次低风险补强；没有增加数据源复杂度，却把历史布局兼容的真实优先级冻结成了可验证契约

- 2026-04-05 Batch CD completed
  - `backtest/signal/board_cache.py` 已补缓存键边界说明：board timing cache 默认按“builder callable identity + board code”隔离，避免不同策略静默共享板块 timing 结果
  - `tests/test_market_timing.py` 已新增两类守卫：同一 builder + board code 会复用 cache；不同 builder 即使 board code 相同也不得共享 cache
  - 本轮没有改变 board cache 的 key 结构、没有新增缓存容器，也没有改变 `build_board_time_ok` 接口；只是把“builder 级隔离 + board 级复用”的真实语义冻结成测试契约
  - 本轮 targeted regression：`python -m pytest tests/test_market_timing.py tests/test_runtime_reset.py -q` -> `14 passed`
  - 文档守卫：`python -m pytest tests/test_documentation_contracts.py -q` -> `3 passed`
  - 必跑验证：`python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`
  - 性能 smoke：在设置 `OFFLINE_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\offline_smoke_tmp`、`PERF_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\perf_smoke_tmp`、`PERF_SMOKE_OUTPUT_ROOT=C:\Users\11705\.codex\memories\perf_smoke_output` 后执行 `python tools/perf_smoke.py` -> `compare=0.066s`，相对 baseline `0.108s` 在 `20%` 容差内通过
  - 结论：这是对 board cache 全局缓存边界的一次低风险补强；没有改变缓存模型，却把“哪些场景应复用、哪些场景必须隔离”说清并冻结了

- 2026-04-05 Batch CE completed
  - `backtest/engine_batch_worker.py` 已补 runtime 切换边界说明：当策略模块或回测窗口变化时，worker 必须先 reset 旧 runtime，再解析下一轮策略状态
  - `tests/test_batch_session_cache.py` 已新增两类守卫：strategy 模块变化与 window 变化都会触发 `reset_all(strategy=<old_strategy>, clear_strategy_cache=True)`，确保 worker 级全局状态不会跨逻辑批次泄漏
  - 本轮没有改变 worker runtime key 结构、没有改动 batch 主执行链，也没有新增新的 worker manager；只是把“什么时候必须 reset 旧 runtime”冻结成更精确的测试契约
  - 本轮 targeted regression：`python -m pytest tests/test_batch_session_cache.py -q` -> `30 passed`
  - 文档守卫：`python -m pytest tests/test_documentation_contracts.py -q` -> `3 passed`
  - 必跑验证：`python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`
  - 性能 smoke：在设置 `OFFLINE_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\offline_smoke_tmp`、`PERF_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\perf_smoke_tmp`、`PERF_SMOKE_OUTPUT_ROOT=C:\Users\11705\.codex\memories\perf_smoke_output` 后执行 `python tools/perf_smoke.py` -> `compare=0.067s`，相对 baseline `0.108s` 在 `20%` 容差内通过
  - 结论：这是对 batch worker 运行时全局状态的一次低风险补强；没有增加并发架构复杂度，却进一步缩小了跨批次状态泄漏的空间

- 2026-04-05 Batch CF completed
  - `data/market_data.py` 已补 THS 指数本地 CSV 回退说明：本地回退支持 `ts_code` / `stock_code -> ths_index_code` 归一化，以及 `vol -> volume` 的显式请求映射
  - 已新增 `tests/test_thsindex_local_source.py`，冻结两类边界：本地 THS 指数 CSV 会先按 `trade_date` 稳定排序，并能把 `stock_code` / `ts_code` 统一归一到 `ths_index_code`，同时支持 `vol` 别名回填 `volume`
  - 本轮没有改动 THS 指数 MySQL 查询回退逻辑、列候选策略或表名回退；只是把本地 CSV 兼容链冻结成更明确的测试契约
  - 本轮 targeted regression：`python -m pytest tests/test_thsindex_local_source.py tests/test_read_thsindex_fallback.py -q` -> `2 passed`
  - 文档守卫：`python -m pytest tests/test_documentation_contracts.py -q` -> `3 passed`
  - 必跑验证：`python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`
  - 性能 smoke：在设置 `OFFLINE_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\offline_smoke_tmp`、`PERF_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\perf_smoke_tmp`、`PERF_SMOKE_OUTPUT_ROOT=C:\Users\11705\.codex\memories\perf_smoke_output` 后执行 `python tools/perf_smoke.py` -> `compare=0.101s`，相对 baseline `0.108s` 在 `20%` 容差内通过
  - 结论：这是对 THS 指数本地数据回退的一次低风险补强；没有增加数据层复杂度，却把本地样本兼容语义进一步冻结了

- 2026-04-05 Batch CG completed
  - `data/market_data.py` 已补 OHLCV 列候选回退说明：优先请求 `stock_name + volume`，必要时再回退到 `vol` 或去掉 `stock_name`，以兼容旧 MySQL 表结构
  - `tests/test_read_ohlcv_fallback.py` 已新增两类守卫：缺少 `stock_name` 时会按既定顺序回退；只有 `vol` 可用时会把它稳定回填为 `volume` 并保留兼容输出列
  - 本轮没有改动 OHLCV 主读取流程、没有新增数据源抽象，也没有改变旧表回退策略；只是把列候选顺序冻结成更明确的测试契约
  - 本轮 targeted regression：`python -m pytest tests/test_read_ohlcv_fallback.py tests/test_thsindex_local_source.py -q` -> `5 passed`
  - 文档守卫：`python -m pytest tests/test_documentation_contracts.py -q` -> `3 passed`
  - 必跑验证：`python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`
  - 性能 smoke：在设置 `OFFLINE_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\offline_smoke_tmp`、`PERF_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\perf_smoke_tmp`、`PERF_SMOKE_OUTPUT_ROOT=C:\Users\11705\.codex\memories\perf_smoke_output` 后执行 `python tools/perf_smoke.py` -> `compare=0.066s`，相对 baseline `0.108s` 在 `20%` 容差内通过
  - 结论：这是对旧版 MySQL OHLCV 列兼容边界的一次低风险补强；没有提高数据层复杂度，却把回退顺序和兼容输出冻结得更清楚

- 2026-04-05 Batch CH completed
  - `data/market_data.py` 已把 OHLCV 收尾列整理收口到同一个私有 helper，避免本地 CSV 与 MySQL 回退路径重复维护 `stock_name` / `volume` / `vol` 兼容逻辑
  - `tests/test_read_ohlcv_fallback.py` 已补本地数据守卫：本地 CSV 只有 `vol` 时仍会稳定补出 `volume`，并保留 `trade_date..close, stock_name, volume, vol` 的输出列顺序
  - 本轮没有新增数据层 facade、没有改变列候选回退顺序，也没有引入额外缓存；只是把两条已有兼容链收口到同一个私有实现
  - 本轮 targeted regression：`python -m pytest tests/test_read_ohlcv_fallback.py -q` -> `4 passed`
  - 文档守卫：`python -m pytest tests/test_documentation_contracts.py -q` -> `3 passed`
  - 必跑验证：`python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`
  - 性能 smoke：在设置 `OFFLINE_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\offline_smoke_tmp`、`PERF_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\perf_smoke_tmp`、`PERF_SMOKE_OUTPUT_ROOT=C:\Users\11705\.codex\memories\perf_smoke_output` 后执行 `python tools/perf_smoke.py` -> `compare=0.066s`，相对 baseline `0.108s` 在 `20%` 容差内通过
  - 结论：这是一次针对 OHLCV 收尾重复逻辑的低风险去重；没有增加系统复杂度，却减少了本地与 MySQL 分支继续漂移的机会

- 2026-04-05 Batch CI completed
  - `data/market_data.py` 已补批量 OHLCV 预加载说明：空白代码和重复代码会在归一化后直接跳过，避免批量预读重复命中同一只股票
  - 已新增 `tests/test_preload_ohlcv_frames.py`，冻结两类边界：空白/重复代码不会重复触发读取；`allow_missing=False` 时遇到缺行情会立即抛错而不是悄悄跳过
  - 本轮没有改变 bulk preload 返回结构、没有新增批量缓存层，也没有改动缺行情默认跳过语义；只是把这两个已有边界补成显式测试契约
  - 本轮 targeted regression：`python -m pytest tests/test_preload_ohlcv_frames.py tests/test_read_ohlcv_fallback.py -q` -> `6 passed`
  - 文档守卫：`python -m pytest tests/test_documentation_contracts.py -q` -> `3 passed`
  - 必跑验证：`python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`
  - 性能 smoke：在设置 `OFFLINE_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\offline_smoke_tmp`、`PERF_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\perf_smoke_tmp`、`PERF_SMOKE_OUTPUT_ROOT=C:\Users\11705\.codex\memories\perf_smoke_output` 后执行 `python tools/perf_smoke.py` -> `compare=0.070s`，相对 baseline `0.108s` 在 `20%` 容差内通过
  - 结论：这是对 bulk preload 性能边界的一次低风险补强；没有增加系统复杂度，却把“哪些输入会被跳过、哪些缺行情必须报错”固定下来了

- 2026-04-05 Batch CJ completed
  - `data/local_source.py` 已把本地 CSV 列请求规范化收口到同一个私有 helper，避免 `usecols` 预筛选与最终输出选择重复维护 `ts_code/stock_code`、`vol/volume` 的别名映射
  - `tests/test_local_source.py` 已补守卫：重复别名请求会稳定收口成 `trade_date + close + volume + stock_code` 的规范输出列，避免两段循环以后继续漂移
  - 本轮没有新增本地数据层抽象、没有改变日期过滤与排序语义，也没有扩大读取列集合；只是把同一套列规范化规则收口成单点实现
  - 本轮 targeted regression：`python -m pytest tests/test_local_source.py tests/test_read_ohlcv_fallback.py -q` -> `8 passed`
  - 文档守卫：`python -m pytest tests/test_documentation_contracts.py -q` -> `3 passed`
  - 必跑验证：`python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`
  - 性能 smoke：在设置 `OFFLINE_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\offline_smoke_tmp`、`PERF_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\perf_smoke_tmp`、`PERF_SMOKE_OUTPUT_ROOT=C:\Users\11705\.codex\memories\perf_smoke_output` 后执行 `python tools/perf_smoke.py` -> `compare=0.066s`，相对 baseline `0.108s` 在 `20%` 容差内通过
  - 结论：这是对本地 CSV 列别名处理的一次低风险去重；没有增加系统复杂度，却把读取前后的列规范化行为统一到了一个地方

- 2026-04-05 Batch CK completed
  - `data/market_data.py` 已把 THS 指数列请求规范化收口到单点 helper，统一 `ths_index_code/ts_code/stock_code` 与 `volume/vol` 的别名映射，避免本地选择与 MySQL 候选链各自维护一套规则
  - `tests/test_read_thsindex_fallback.py` 已补 MySQL 回退守卫：`vol` 成功时会稳定回填为规范 `volume` 输出；只有 `volume` 和 `vol` 都缺失时，才按既定顺序降级为不返回成交量列
  - 本轮没有改变 THS 指数表名回退逻辑、没有新增数据源 facade，也没有修改日期过滤语义；只是把列别名与成交量候选顺序收口成单点实现
  - 本轮 targeted regression：`python -m pytest tests/test_read_thsindex_fallback.py tests/test_thsindex_local_source.py -q` -> `4 passed`
  - 文档守卫：`python -m pytest tests/test_documentation_contracts.py -q` -> `3 passed`
  - 必跑验证：`python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`
  - 性能 smoke：在设置 `OFFLINE_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\offline_smoke_tmp`、`PERF_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\perf_smoke_tmp`、`PERF_SMOKE_OUTPUT_ROOT=C:\Users\11705\.codex\memories\perf_smoke_output` 后执行 `python tools/perf_smoke.py` -> `compare=0.066s`，相对 baseline `0.108s` 在 `20%` 容差内通过
  - 结论：这是对 THS 指数列兼容链的一次低风险收口；没有增加系统复杂度，却把本地和 MySQL 两条路径的列语义进一步统一了

- 2026-04-05 Batch CL completed
  - `backtest/engine_batch_support.py` 已把 `JOBLIB_BACKEND` 环境变量归一化收口到单点 helper，避免 `engine_batch.py` 在主执行链里继续内联维护空值/非法值回退规则
  - `tests/test_batch_session_cache.py` 已补两类守卫：空值/非法值会稳定回退到 `loky`；共享 price cache 场景下，非法 backend 环境变量不会把批量回测带偏到非预期后端
  - 本轮没有改变并行调度策略、没有引入新的 backend manager，也没有改动线程安全 guard；只是把已有环境变量归一化规则收口成单点实现
  - 本轮 targeted regression：`python -m pytest tests/test_batch_session_cache.py -q` -> `32 passed`
  - 文档守卫：`python -m pytest tests/test_documentation_contracts.py -q` -> `3 passed`
  - 必跑验证：`python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`
  - 性能 smoke：在设置 `OFFLINE_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\offline_smoke_tmp`、`PERF_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\perf_smoke_tmp`、`PERF_SMOKE_OUTPUT_ROOT=C:\Users\11705\.codex\memories\perf_smoke_output` 后执行 `python tools/perf_smoke.py` -> `compare=0.067s`，相对 baseline `0.108s` 在 `20%` 容差内通过
  - 结论：这是对 batch backend 选择边界的一次低风险收口；没有增加系统复杂度，却把环境变量输入的行为进一步固定下来了

- 2026-04-05 Batch CM completed
  - `backtest/engine_one_stock_data.py` 已把交易日历缺口告警阈值解析收口到单点 helper，避免 `_check_trade_calendar()` 继续内联维护“空值回默认阈值”的兼容规则
  - 已新增 `tests/test_trade_calendar_gap_logging.py`，冻结两类边界：空阈值仍回退默认常量；显式覆盖阈值时，只有缺口比例达到阈值才输出 `[CALENDAR_GAP]` 告警
  - 本轮没有改变交易日历校验开关、没有修改缺口比例计算方式，也没有新增诊断框架；只是把阈值解析规则收口成单点实现并补了显式测试
  - 本轮 targeted regression：`python -m pytest tests/test_trade_calendar_gap_logging.py -q` -> `6 passed`
  - 文档守卫：`python -m pytest tests/test_documentation_contracts.py -q` -> `3 passed`
  - 必跑验证：`python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`
  - 性能 smoke：在设置 `OFFLINE_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\offline_smoke_tmp`、`PERF_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\perf_smoke_tmp`、`PERF_SMOKE_OUTPUT_ROOT=C:\Users\11705\.codex\memories\perf_smoke_output` 后执行 `python tools/perf_smoke.py` -> `compare=0.065s`，相对 baseline `0.108s` 在 `20%` 容差内通过
  - 结论：这是对交易日历告警阈值边界的一次低风险收口；没有增加系统复杂度，却把默认阈值与显式覆盖的行为固定下来了

- 2026-04-05 Batch CN completed
  - `data/trade_calendar.py` 已把本地 `trade_calendar.csv` 规范化收口到单点 helper，避免日期列别名解析、日期转换和稳定排序继续内联堆在 `get_trade_calendar()` 里
  - `tests/test_trade_calendar_local.py` 已补 `date` 别名守卫：本地交易日历支持 `date -> cal_date` 归一化，并保持稳定排序输出
  - 本轮没有新增共享本地数据 resolver、没有改变 Tushare 拉取路径，也没有修改交易日历缓存语义；只是把本地 CSV 规范化收口成单点实现
  - 本轮 targeted regression：`python -m pytest tests/test_trade_calendar_local.py -q` -> `3 passed`
  - 文档守卫：`python -m pytest tests/test_documentation_contracts.py -q` -> `3 passed`
  - 必跑验证：`python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`
  - 性能 smoke：在设置 `OFFLINE_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\offline_smoke_tmp`、`PERF_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\perf_smoke_tmp`、`PERF_SMOKE_OUTPUT_ROOT=C:\Users\11705\.codex\memories\perf_smoke_output` 后执行 `python tools/perf_smoke.py` -> `compare=0.068s`，相对 baseline `0.108s` 在 `20%` 容差内通过
  - 结论：这是对本地交易日历 CSV 兼容边界的一次低风险收口；没有增加系统复杂度，却把本地日期列别名与排序语义固定下来了

- 2026-04-05 Batch CO completed
  - `data/universe_utils.py` 已把本地 `stock_basic.csv` 规范化收口到单点 helper，统一 `ts_code -> stock_code`、`name -> stock_name` 的别名归一化与缺列报错
  - 已新增 `tests/test_stock_basic_local.py`，冻结两类边界：本地股票列表支持 `ts_code/name` 历史列名；缺少归一化后的关键列时会稳定抛出校验错误
  - 本轮没有新增股票列表 repository 层、没有改变 Tushare 获取路径，也没有修改返回 DataFrame 的原始附加列；只是把本地 CSV 兼容规则收口成单点实现
  - 本轮 targeted regression：`python -m pytest tests/test_stock_basic_local.py -q` -> `2 passed`
  - 文档守卫：`python -m pytest tests/test_documentation_contracts.py -q` -> `3 passed`
  - 必跑验证：`python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`
  - 性能 smoke：在设置 `OFFLINE_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\offline_smoke_tmp`、`PERF_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\perf_smoke_tmp`、`PERF_SMOKE_OUTPUT_ROOT=C:\Users\11705\.codex\memories\perf_smoke_output` 后执行 `python tools/perf_smoke.py` -> `compare=0.098s`，相对 baseline `0.108s` 在 `20%` 容差内通过
  - 结论：这是对本地股票列表 CSV 兼容边界的一次低风险收口；没有增加系统复杂度，却把列别名与缺列校验行为固定下来了

- 2026-04-05 Batch CP completed
  - `data/universe_utils.py` 已把 `select_time()` 的边界日期解析收口到单点 helper，避免时间切片函数继续内联维护边界解析规则
  - 已新增 `tests/test_select_time_contract.py`，冻结三类边界：`YYYYMMDD`/`Timestamp` 边界解析、`yy/mm/dd` 交易日字符串切片兼容、非法边界或缺少 `trade_date` 时的稳定报错
  - 本轮没有改变时间切片返回结构、没有新增通用日期解析层，也没有修改 `trade_date` 列的兼容格式；只是把已有边界解析规则收口成单点实现并补了显式测试
  - 本轮 targeted regression：`python -m pytest tests/test_select_time_contract.py -q` -> `3 passed`
  - 文档守卫：`python -m pytest tests/test_documentation_contracts.py -q` -> `3 passed`
  - 必跑验证：`python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`
  - 性能 smoke：在设置 `OFFLINE_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\offline_smoke_tmp`、`PERF_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\perf_smoke_tmp`、`PERF_SMOKE_OUTPUT_ROOT=C:\Users\11705\.codex\memories\perf_smoke_output` 后执行 `python tools/perf_smoke.py` -> `compare=0.104s`，相对 baseline `0.108s` 在 `20%` 容差内通过
  - 结论：这是对时间切片边界解析的一次低风险收口；没有增加系统复杂度，却把日期边界兼容与错误语义固定下来了

- 2026-04-05 Batch CQ completed
  - `backtest/engine_batch_support.py` 已把 ST 股票名判定收口到单点 helper，避免注册 ST 代码与 `exclude_st` 过滤继续各自维护一份相同正则逻辑
  - 已新增 `tests/test_engine_batch_support.py`，冻结两类边界：行业映射会规范化代码、过滤空白并保留首个重复值；批量股票池构建会先注册 ST 代码，再按 `exclude_bj` / `exclude_st` / `universe_prefixes` 组合过滤
  - 本轮没有改变 batch 主编排链、没有新增 universe manager，也没有修改股票池过滤顺序；只是把已有 ST 判定规则收口成单点实现并补了守卫测试
  - 本轮 targeted regression：`python -m pytest tests/test_engine_batch_support.py -q` -> `4 passed`
  - 文档守卫：`python -m pytest tests/test_documentation_contracts.py -q` -> `3 passed`
  - 必跑验证：`python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`
  - 性能 smoke：在设置 `OFFLINE_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\offline_smoke_tmp`、`PERF_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\perf_smoke_tmp`、`PERF_SMOKE_OUTPUT_ROOT=C:\Users\11705\.codex\memories\perf_smoke_output` 后执行 `python tools/perf_smoke.py` -> `compare=0.072s`，相对 baseline `0.108s` 在 `20%` 容差内通过
  - 结论：这是对 batch 股票池辅助边界的一次低风险收口；没有增加系统复杂度，却把 ST 判定和行业映射规范化行为固定下来了

- 2026-04-05 Batch CR completed
  - `backtest/engine_batch_support.py` 已把 price cache 覆盖检查统一改为大小写无关的股票代码规范化，避免 `price_cache` 键大小写与股票池代码大小写不一致时被误判为“未覆盖”
  - `tests/test_engine_batch_support.py` 已补守卫：映射缓存与 signature 缓存都会统一归一到大写股票代码；threading backend 的覆盖检查对大小写不敏感
  - 本轮没有改变 backend 选择策略、没有新增 cache facade，也没有改动覆盖不足时的告警文案；只是把缓存覆盖检查的代码比较规则收口成一致实现
  - 本轮 targeted regression：`python -m pytest tests/test_engine_batch_support.py -q` -> `4 passed`
  - 文档守卫：`python -m pytest tests/test_documentation_contracts.py -q` -> `3 passed`
  - 必跑验证：`python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`
  - 性能 smoke：在设置 `OFFLINE_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\offline_smoke_tmp`、`PERF_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\perf_smoke_tmp`、`PERF_SMOKE_OUTPUT_ROOT=C:\Users\11705\.codex\memories\perf_smoke_output` 后执行 `python tools/perf_smoke.py` -> `compare=0.075s`，相对 baseline `0.108s` 在 `20%` 容差内通过
  - 结论：这是对 batch cache 覆盖检查边界的一次低风险补强；没有增加系统复杂度，却把大小写不敏感的代码匹配行为固定下来了

- 2026-04-05 Batch CS completed
  - `data/market_data.py` 已把 `read_daily_from_mysql()` 的请求列规范化收口到单点 helper，统一 `stock_code -> ts_code` 的别名映射、`trade_date` 自动补入和大小写无关去重
  - 已新增 `tests/test_read_daily_aliases.py`，冻结两类边界：缺少 `trade_date` 时会自动补入查询列；重复 `stock_code` 别名请求只会查询一次 `ts_code`，且结果会稳定回填为 `stock_code` 输出列
  - 本轮没有改变 MySQL 查询失败语义、没有新增列选择抽象层，也没有修改结果集的日期排序逻辑；只是把已有请求列规范化规则收口成单点实现并补了显式测试
  - 本轮 targeted regression：`python -m pytest tests/test_read_daily_aliases.py -q` -> `2 passed`
  - 文档守卫：`python -m pytest tests/test_documentation_contracts.py -q` -> `3 passed`
  - 必跑验证：`python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`
  - 性能 smoke：在设置 `OFFLINE_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\offline_smoke_tmp`、`PERF_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\perf_smoke_tmp`、`PERF_SMOKE_OUTPUT_ROOT=C:\Users\11705\.codex\memories\perf_smoke_output` 后执行 `python tools/perf_smoke.py` -> `compare=0.072s`，相对 baseline `0.108s` 在 `20%` 容差内通过
  - 结论：这是对 daily MySQL 列请求边界的一次低风险收口；没有增加系统复杂度，却把列别名与自动补列行为固定下来了

- 2026-04-05 Batch CT completed
  - `backtest/engine_one_stock_data.py` 已把单票读取的 symbol type 候选判定收口到单点 helper，避免 `_read_price_df()` 继续内联维护“何时尝试 index 回退”的分支规则
  - 已新增 `tests/test_engine_one_stock_data_contract.py`，冻结三类边界：指数代码启发式判定、单票读取的 symbol type 候选顺序，以及缺行情错误 hint 的稳定识别语义
  - 本轮没有改变单票读取主流程、没有新增数据源 fallback 管理层，也没有修改异常重试策略；只是把已有启发式规则收口成单点实现并补了显式测试
  - 本轮 targeted regression：`python -m pytest tests/test_engine_one_stock_data_contract.py -q` -> `11 passed`
  - 文档守卫：`python -m pytest tests/test_documentation_contracts.py -q` -> `3 passed`
  - 必跑验证：`python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`
  - 性能 smoke：在设置 `OFFLINE_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\offline_smoke_tmp`、`PERF_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\perf_smoke_tmp`、`PERF_SMOKE_OUTPUT_ROOT=C:\Users\11705\.codex\memories\perf_smoke_output` 后执行 `python tools/perf_smoke.py` -> `compare=0.068s`，相对 baseline `0.108s` 在 `20%` 容差内通过
  - 结论：这是对单票读取 fallback 启发式边界的一次低风险收口；没有增加系统复杂度，却把指数代码识别与缺行情 hint 行为固定下来了

- 2026-04-05 Batch CU completed
  - `data/trade_calendar.py` 已把 offset clamp 告警文本收口到单点 helper，避免 `compute_trade_date_offset()` 继续内联拼接告警字符串
  - 已新增 `tests/test_trade_calendar_offsets.py`，冻结五类边界：日期解析兼容输入、`offset_days<=0` 的原样返回、超出交易日历且未允许 clamp 的报错、允许 clamp 且开启日志时只告警一次、关闭日志时不输出告警
  - 本轮没有改变交易日历缓存语义、没有新增 offset manager，也没有修改 clamp 结果的边界选择规则；只是把告警文本和关键边界行为收口成单点实现并补了显式测试
  - 本轮 targeted regression：`python -m pytest tests/test_trade_calendar_offsets.py -q` -> `10 passed`
  - 文档守卫：`python -m pytest tests/test_documentation_contracts.py -q` -> `3 passed`
  - 必跑验证：`python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`
  - 性能 smoke：在设置 `OFFLINE_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\offline_smoke_tmp`、`PERF_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\perf_smoke_tmp`、`PERF_SMOKE_OUTPUT_ROOT=C:\Users\11705\.codex\memories\perf_smoke_output` 后执行 `python tools/perf_smoke.py` -> `compare=0.075s`，相对 baseline `0.108s` 在 `20%` 容差内通过
  - 结论：这是对交易日历 offset clamp 边界的一次低风险收口；没有增加系统复杂度，却把告警文本与 clamp 关键语义固定下来了

- 2026-04-05 Batch CV completed
  - `data/market_data.py` 已把 THS 指数成分股表名映射收口到单点 helper，避免 `read_thsindex_member_from_mysql()` 继续内联维护 `lower() + replace('.', '_')` 的表名规则
  - 已新增 `tests/test_thsindex_member_contract.py`，冻结三类边界：表名映射规则、成功路径下的信息模式探测与查询表名、缺表时的 `TableNotFoundError` 文案
  - 本轮没有改变 THS 指数成分股读取主流程、没有新增 repository 层，也没有修改信息模式探测 SQL；只是把表名映射规则收口成单点实现并补了显式测试
  - 本轮 targeted regression：`python -m pytest tests/test_thsindex_member_contract.py -q` -> `3 passed`
  - 文档守卫：`python -m pytest tests/test_documentation_contracts.py -q` -> `3 passed`
  - 必跑验证：`python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`
  - 性能 smoke：在设置 `OFFLINE_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\offline_smoke_tmp`、`PERF_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\perf_smoke_tmp`、`PERF_SMOKE_OUTPUT_ROOT=C:\Users\11705\.codex\memories\perf_smoke_output` 后执行 `python tools/perf_smoke.py` -> `compare=0.075s`，相对 baseline `0.108s` 在 `20%` 容差内通过
  - 结论：这是对 THS 指数成分股表名映射边界的一次低风险收口；没有增加系统复杂度，却把表名映射与缺表错误语义固定下来了

- 2026-04-05 Batch CW completed
  - `data/mysql_support.py` 已把“主凭据与回退凭据是否相同”的判断收口到单点 helper，避免 `_get_mysql_engine()` 继续内联维护用户名/密码逐项比较逻辑
  - `tests/test_mysql_support.py` 已补两类守卫：凭据比较 helper 的真假边界；本地文件凭据与主凭据相同的场景下，不会再次尝试 fallback engine
  - 本轮没有改变 MySQL engine 创建路径、没有新增连接管理层，也没有修改认证失败后的报错语义；只是把凭据比较规则收口成单点实现并补了显式测试
  - 本轮 targeted regression：`python -m pytest tests/test_mysql_support.py -q` -> `5 passed`
  - 文档守卫：`python -m pytest tests/test_documentation_contracts.py -q` -> `3 passed`
  - 必跑验证：`python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`
  - 性能 smoke：在设置 `OFFLINE_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\offline_smoke_tmp`、`PERF_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\perf_smoke_tmp`、`PERF_SMOKE_OUTPUT_ROOT=C:\Users\11705\.codex\memories\perf_smoke_output` 后执行 `python tools/perf_smoke.py` -> `compare=0.067s`，相对 baseline `0.108s` 在 `20%` 容差内通过
  - 结论：这是对 MySQL 认证回退边界的一次低风险收口；没有增加系统复杂度，却把“何时允许 fallback”的规则固定下来了

- 2026-04-05 Batch CX completed
  - `data/market_data.py` 已把 THS 指数日线 MySQL 列候选链收口到单点 helper，避免 `read_thsindex_daily_from_mysql()` 继续内联维护“规范列 -> vol 回退 -> 去掉成交量”的候选顺序
  - `data/market_data.py` 同步把大小写无关去重提取为共享 helper，复用到 daily/THS 两条列规范化路径，减少重复循环但不新增运行时层级
  - `tests/test_read_thsindex_fallback.py` 已补两类守卫：候选链会稳定保持 `trade_date + ts_code + close + volume -> vol -> 无成交量` 顺序；全列读取请求只返回单个 `None` 候选，不会凭空扩展回退链
  - 本轮没有改变 THS 指数读取主流程、没有新增数据源 facade，也没有修改列缺失后的最终报错语义；只是把已有候选构造规则收口成单点实现并补了显式测试
  - 本轮 targeted regression：`python -m pytest tests/test_read_thsindex_fallback.py -q` -> `4 passed`；`python -m pytest tests/test_read_daily_aliases.py -q` -> `2 passed`
  - 文档守卫：`python -m pytest tests/test_documentation_contracts.py -q` -> `3 passed`
  - 必跑验证：`python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`
  - 性能 smoke：在设置 `OFFLINE_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\offline_smoke_tmp`、`PERF_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\perf_smoke_tmp`、`PERF_SMOKE_OUTPUT_ROOT=C:\Users\11705\.codex\memories\perf_smoke_output` 后执行 `python tools/perf_smoke.py` -> `compare=0.067s`，相对 baseline `0.108s` 在 `20%` 容差内通过
  - 结论：这是对 THS 指数 MySQL 列回退边界的一次低风险收口；没有增加系统复杂度，却把候选顺序与去重规则固定下来了

- 2026-04-05 Batch CY completed
  - `data/mysql_support.py` 已修正 `_format_sa_error()` 的空 `orig` / 缺失 `orig` 兜底逻辑，避免 `SQLAlchemyError.orig` 不存在时误返回字符串 `"None"`，把真实错误上下文吞掉
  - `tests/test_mysql_support.py` 已补两类守卫：`_format_sa_error()` 会优先使用 `orig`，但在 `orig` 为空字符串或缺失时稳定回退到 `str(exc)`；`_is_access_denied()` 继续保持大小写无关的认证失败识别
  - 本轮没有改变 MySQL engine 缓存策略、没有新增错误包装层，也没有修改认证回退分支；只是把已有错误格式化 helper 的兜底边界补齐并补了显式测试
  - 本轮 targeted regression：`python -m pytest tests/test_mysql_support.py -q` -> `7 passed`
  - 文档守卫：`python -m pytest tests/test_documentation_contracts.py -q` -> `3 passed`
  - 必跑验证：`python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`
  - 性能 smoke：在设置 `OFFLINE_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\offline_smoke_tmp`、`PERF_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\perf_smoke_tmp`、`PERF_SMOKE_OUTPUT_ROOT=C:\Users\11705\.codex\memories\perf_smoke_output` 后执行 `python tools/perf_smoke.py` -> `compare=0.067s`，相对 baseline `0.108s` 在 `20%` 容差内通过
  - 结论：这是对 MySQL 错误格式化边界的一次低风险收口；没有增加系统复杂度，却把真实错误信息的兜底规则固定下来了

- 2026-04-05 Batch CZ completed
  - `data/market_data.py` 已复用 `data/mysql_support.py` 的 `_format_sa_error()`，把 daily/THS 两条 MySQL 读取路径上的 SQLAlchemy 错误格式化收口到同一个 helper，去掉重复且不一致的 `exc.__dict__.get("orig")` 内联逻辑
  - `tests/test_read_daily_aliases.py` 已补边界守卫：当 `SQLAlchemyError` 没有 `orig` 属性时，`read_daily_from_mysql()` 仍会保留真实异常文案，不再把 `err=None` 写进 `DataSourceError`
  - 本轮没有改变 MySQL 查询 SQL、没有新增错误适配层，也没有修改列缺失/缺表分支；只是把错误文本提取逻辑与已修复 helper 对齐并补了显式测试
  - 本轮 targeted regression：`python -m pytest tests/test_read_daily_aliases.py -q` -> `3 passed`；`python -m pytest tests/test_read_thsindex_fallback.py -q` -> `4 passed`
  - 文档守卫：`python -m pytest tests/test_documentation_contracts.py -q` -> `3 passed`
  - 必跑验证：`python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`
  - 性能 smoke：在设置 `OFFLINE_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\offline_smoke_tmp`、`PERF_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\perf_smoke_tmp`、`PERF_SMOKE_OUTPUT_ROOT=C:\Users\11705\.codex\memories\perf_smoke_output` 后执行 `python tools/perf_smoke.py` -> `compare=0.100s`，相对 baseline `0.108s` 在 `20%` 容差内通过
  - 结论：这是对 MySQL 读取错误文案一致性的一次低风险收口；没有增加系统复杂度，却把 daily/THS 两条路径的异常上下文保真规则固定下来了

- 2026-04-05 Batch DA completed
  - `backtest/engine_batch_support.py` 已把 `_resolve_parallel_backend()` 对非法 backend 名称的归一化收口到 helper 内部，避免调用方必须先手动执行 `_normalize_parallel_backend_name()` 才能得到稳定结果
  - `tests/test_engine_batch_support.py` 已补三类守卫：只有不支持 `slice_df()` 的缓存对象才强制 thread backend；非法 backend 名称会稳定回退到 `loky`；`threading` 且未提供完整 `price_cache` 时会显式降级为 `serial`
  - 本轮没有改变 Joblib 执行链、没有新增 backend manager，也没有修改 MySQL 单连接池保护文案；只是把 backend 归一化边界内聚到单点 helper 并补了显式测试
  - 本轮 targeted regression：`python -m pytest tests/test_engine_batch_support.py -q` -> `7 passed`；`python -m pytest tests/test_batch_session_cache.py -q` -> `32 passed`
  - 文档守卫：`python -m pytest tests/test_documentation_contracts.py -q` -> `3 passed`
  - 必跑验证：`python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`
  - 性能 smoke：在设置 `OFFLINE_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\offline_smoke_tmp`、`PERF_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\perf_smoke_tmp`、`PERF_SMOKE_OUTPUT_ROOT=C:\Users\11705\.codex\memories\perf_smoke_output` 后执行 `python tools/perf_smoke.py` -> `compare=0.088s`，相对 baseline `0.108s` 在 `20%` 容差内通过
  - 结论：这是对批量回测 backend 选择边界的一次低风险收口；没有增加系统复杂度，却把 helper 自身的归一化与保护行为固定下来了

- 2026-04-05 Batch DB completed
  - `data/market_data.py` 已把 THS 指数日线 MySQL 的表名候选链收口到 `_ths_index_daily_table_candidates()`，避免 `read_thsindex_daily_from_mysql()` 继续内联维护“原始表名 -> 下划线回退表名”的选择规则
  - `tests/test_read_thsindex_fallback.py` 已补守卫：带点号的指数代码会稳定生成 `[原始名, 下划线名]` 候选顺序；本身已是下划线格式时不会重复追加冗余候选
  - 本轮没有改变 THS 日线查询 SQL、没有新增表路由层，也没有修改缺表时的最终报错文案；只是把已存在的表名回退规则收口成单点 helper 并补了显式测试
  - 本轮 targeted regression：`python -m pytest tests/test_read_thsindex_fallback.py -q` -> `5 passed`；`python -m pytest tests/test_read_daily_aliases.py -q` -> `3 passed`
  - 文档守卫：`python -m pytest tests/test_documentation_contracts.py -q` -> `3 passed`
  - 必跑验证：`python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`
  - 性能 smoke：在设置 `OFFLINE_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\offline_smoke_tmp`、`PERF_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\perf_smoke_tmp`、`PERF_SMOKE_OUTPUT_ROOT=C:\Users\11705\.codex\memories\perf_smoke_output` 后执行 `python tools/perf_smoke.py` -> `compare=0.067s`，相对 baseline `0.108s` 在 `20%` 容差内通过
  - 结论：这是对 THS 日线表名回退边界的一次低风险收口；没有增加系统复杂度，却把表名候选顺序固定下来了

- 2026-04-05 Batch DC completed
  - `backtest/engine_batch_support.py` 已让 `_load_stock_industry_map()` 在 `stock_code_list` 为空时直接返回空映射，避免行业分组已开启但股票池为空时仍然触发一次 `get_all_stocks()` 全量加载
  - `tests/test_engine_batch_support.py` 已补守卫：空股票池 + `universe_df=None` 的场景下不会访问数据源，直接返回 `{}`；同时保留现有批量 backend 回归覆盖
  - 本轮没有改变行业映射规则、没有新增缓存层，也没有修改非空股票池的行为；只是补齐一个空输入短路边界，减少无意义 I/O
  - 本轮 targeted regression：`python -m pytest tests/test_engine_batch_support.py -q` -> `8 passed`；`python -m pytest tests/test_batch_session_cache.py -q` -> `32 passed`
  - 文档守卫：`python -m pytest tests/test_documentation_contracts.py -q` -> `3 passed`
  - 必跑验证：`python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`
  - 性能 smoke：在设置 `OFFLINE_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\offline_smoke_tmp`、`PERF_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\perf_smoke_tmp`、`PERF_SMOKE_OUTPUT_ROOT=C:\Users\11705\.codex\memories\perf_smoke_output` 后执行 `python tools/perf_smoke.py` -> `compare=0.068s`，相对 baseline `0.108s` 在 `20%` 容差内通过
  - 结论：这是对行业映射加载边界的一次低风险收口；没有增加系统复杂度，却减少了空股票池场景下的无效数据读取

- 2026-04-05 Batch DD completed
  - `data/market_data.py` 已把 MySQL 日线结果的 `trade_date` 解析、NaT 校验、稳定排序与索引重置收口到 `_normalize_mysql_trade_date_frame()`，避免 daily/THS 两条读取路径继续维护同一段重复逻辑
  - `tests/test_read_daily_aliases.py` 已补守卫：当 MySQL 返回乱序日期且索引不是 `RangeIndex` 时，`read_daily_from_mysql()` 会稳定按 `trade_date` 升序重排并重置索引
  - 本轮没有改变 MySQL 查询 SQL、没有新增 DataFrame 包装层，也没有修改 NaT 报错语义；只是把已有结果规范化逻辑收口成单点 helper 并补了显式测试
  - 本轮 targeted regression：`python -m pytest tests/test_read_daily_aliases.py -q` -> `4 passed`；`python -m pytest tests/test_read_thsindex_fallback.py -q` -> `5 passed`
  - 文档守卫：`python -m pytest tests/test_documentation_contracts.py -q` -> `3 passed`
  - 必跑验证：`python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`
  - 性能 smoke：在设置 `OFFLINE_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\offline_smoke_tmp`、`PERF_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\perf_smoke_tmp`、`PERF_SMOKE_OUTPUT_ROOT=C:\Users\11705\.codex\memories\perf_smoke_output` 后执行 `python tools/perf_smoke.py` -> `compare=0.083s`，相对 baseline `0.108s` 在 `20%` 容差内通过
  - 结论：这是对 MySQL 日线结果规范化边界的一次低风险收口；没有增加系统复杂度，却把日期排序与索引修复规则固定下来了

- 2026-04-05 Batch DE completed
  - `backtest/engine_batch_support.py` 已把“股票代码规范化并过滤空值”的重复循环收口到 `_normalized_nonempty_stock_codes()`，复用到行业映射过滤、ST 注册和 threading 覆盖检查三条路径，减少重复归一化调用
  - `tests/test_engine_batch_support.py` 已补守卫：helper 会保持顺序、过滤空白并统一大写；现有批量 backend 与缓存边界回归继续覆盖不变
  - 本轮没有改变股票代码匹配规则、没有新增缓存结构，也没有修改 backend guard 语义；只是把已有代码规范化逻辑收口成单点 helper 并补了显式测试
  - 本轮 targeted regression：`python -m pytest tests/test_engine_batch_support.py -q` -> `9 passed`；`python -m pytest tests/test_batch_session_cache.py -q` -> `32 passed`
  - 文档守卫：`python -m pytest tests/test_documentation_contracts.py -q` -> `3 passed`
  - 必跑验证：`python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`
  - 性能 smoke：在设置 `OFFLINE_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\offline_smoke_tmp`、`PERF_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\perf_smoke_tmp`、`PERF_SMOKE_OUTPUT_ROOT=C:\Users\11705\.codex\memories\perf_smoke_output` 后执行 `python tools/perf_smoke.py` -> `compare=0.074s`，相对 baseline `0.108s` 在 `20%` 容差内通过
  - 结论：这是对批量回测股票代码规范化边界的一次低风险收口；没有增加系统复杂度，却减少了重复字符串处理和分散实现

- 2026-04-05 Batch DF completed
  - `data/market_data.py` 已把 daily/THS 两条 MySQL 读取路径共用的时间窗 SQL 条件拼装收口到 `_build_trade_date_where_clause()`，避免继续分别内联维护 `start_date>=` / `end_date<next_day` 规则
  - `tests/test_read_daily_aliases.py` 已补守卫：helper 会稳定生成“起始日含当日、结束日按次日排他”的 SQL 条件与参数，固定 `20240131 -> end_excl=20240201` 的边界
  - 本轮没有改变 MySQL 查询路径、没有新增 query builder 层，也没有修改现有时间过滤语义；只是把已有 where 条件构造逻辑收口成单点 helper 并补了显式测试
  - 本轮 targeted regression：`python -m pytest tests/test_read_daily_aliases.py -q` -> `5 passed`；`python -m pytest tests/test_read_thsindex_fallback.py -q` -> `5 passed`
  - 文档守卫：`python -m pytest tests/test_documentation_contracts.py -q` -> `3 passed`
  - 必跑验证：`python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`
  - 性能 smoke：在设置 `OFFLINE_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\offline_smoke_tmp`、`PERF_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\perf_smoke_tmp`、`PERF_SMOKE_OUTPUT_ROOT=C:\Users\11705\.codex\memories\perf_smoke_output` 后执行 `python tools/perf_smoke.py` -> `compare=0.086s`，相对 baseline `0.108s` 在 `20%` 容差内通过
  - 结论：这是对 MySQL 时间窗查询边界的一次低风险收口；没有增加系统复杂度，却把时间过滤参数的生成规则固定下来了

- 2026-04-05 Batch DG completed
  - `data/market_data.py` 已把 `vol -> volume` 的列别名提升收口到 `_promote_volume_alias_column()`，复用到 daily 读取、THS 指数读取和 OHLCV 收尾三条路径，避免继续散落三份重复逻辑
  - `tests/test_read_daily_aliases.py` 已补守卫：当 daily MySQL 只返回 `vol` 时，读取结果会稳定补出 `volume`，同时保留原始 `vol` 列
  - 本轮没有改变成交量列优先级、没有新增列映射层，也没有修改 THS/ohlcv 的既有 fallback 语义；只是把已有别名提升逻辑收口成单点 helper 并补了显式测试
  - 本轮 targeted regression：`python -m pytest tests/test_read_daily_aliases.py -q` -> `6 passed`；`python -m pytest tests/test_read_thsindex_fallback.py -q` -> `5 passed`
  - 文档守卫：`python -m pytest tests/test_documentation_contracts.py -q` -> `3 passed`
  - 必跑验证：`python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`
  - 性能 smoke：在设置 `OFFLINE_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\offline_smoke_tmp`、`PERF_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\perf_smoke_tmp`、`PERF_SMOKE_OUTPUT_ROOT=C:\Users\11705\.codex\memories\perf_smoke_output` 后执行 `python tools/perf_smoke.py` -> `compare=0.091s`，相对 baseline `0.108s` 在 `20%` 容差内通过
  - 结论：这是对成交量列别名边界的一次低风险收口；没有增加系统复杂度，却把 `vol/volume` 的提升规则固定下来了

- 2026-04-05 Batch DH completed
  - `backtest/engine_batch_support.py` 已把 price cache 覆盖检查里“映射缓存键收集”和“signature 条目收集”分别收口到 `_mapping_price_cache_codes()` 与 `_signature_price_cache_codes()`，避免 `_available_price_cache_codes()` 继续内联维护两段不同的遍历容错逻辑
  - `tests/test_engine_batch_support.py` 已补守卫：映射缓存会跳过 `None` value 并在 `items()` 异常时返回 `None`；signature 缓存会接受 tuple 条目并在遇到畸形条目时稳定返回 `None`
  - 本轮没有改变 price cache 覆盖判定语义、没有新增 cache 抽象层，也没有修改 threading guard 的最终文案；只是把已有代码路径拆成两个单点 helper 并补了显式测试
  - 本轮 targeted regression：`python -m pytest tests/test_engine_batch_support.py -q` -> `11 passed`；`python -m pytest tests/test_batch_session_cache.py -q` -> `32 passed`
  - 文档守卫：`python -m pytest tests/test_documentation_contracts.py -q` -> `3 passed`
  - 必跑验证：`python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`
  - 性能 smoke：在设置 `OFFLINE_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\offline_smoke_tmp`、`PERF_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\perf_smoke_tmp`、`PERF_SMOKE_OUTPUT_ROOT=C:\Users\11705\.codex\memories\perf_smoke_output` 后执行 `python tools/perf_smoke.py` -> `compare=0.076s`，相对 baseline `0.108s` 在 `20%` 容差内通过
  - 结论：这是对 price cache 覆盖检查边界的一次低风险收口；没有增加系统复杂度，却把映射缓存与 signature 缓存的容错规则固定下来了

- 2026-04-05 Batch DI completed
  - `data/market_data.py` 已把 OHLCV MySQL 读取时的探测列序列收口到 `_build_ohlcv_mysql_probe_columns()`，避免 `read_ohlcv_from_mysql()` 继续内联维护“先尝试 `stock_name+volume`，再回退到 `stock_name+vol`，最后去掉 `stock_name`”的顺序
  - `tests/test_read_ohlcv_fallback.py` 已补守卫：helper 会稳定生成四步探测序列，固定 `stock_name` 与 `volume/vol` 的优先级
  - 本轮没有改变 OHLCV 主流程、没有新增读取 facade，也没有修改列缺失时的 fallback 语义；只是把已有探测序列构造逻辑收口成单点 helper 并补了显式测试
  - 本轮 targeted regression：`python -m pytest tests/test_read_ohlcv_fallback.py -q` -> `5 passed`
  - 文档守卫：`python -m pytest tests/test_documentation_contracts.py -q` -> `3 passed`
  - 必跑验证：`python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`
  - 性能 smoke：在设置 `OFFLINE_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\offline_smoke_tmp`、`PERF_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\perf_smoke_tmp`、`PERF_SMOKE_OUTPUT_ROOT=C:\Users\11705\.codex\memories\perf_smoke_output` 后执行 `python tools/perf_smoke.py` -> `compare=0.099s`，相对 baseline `0.108s` 在 `20%` 容差内通过
  - 结论：这是对 OHLCV 列探测边界的一次低风险收口；没有增加系统复杂度，却把探测顺序固定下来了

- 2026-04-05 Batch DJ completed
  - `data/market_data.py` 已把批量预加载中“去空白 + 去重 + 保持首次出现顺序”的股票代码遍历收口到 `_iter_unique_nonempty_symbol_codes()`，避免 `preload_ohlcv_frames()` 继续内联维护这段标准化逻辑
  - `tests/test_preload_ohlcv_frames.py` 已补守卫：helper 会稳定保留首个出现顺序，并过滤空白与重复代码；现有预加载回归继续覆盖不变
  - 本轮没有改变 preload 主流程、没有新增批量 reader 层，也没有修改 `allow_missing` 语义；只是把已有代码标准化逻辑收口成单点 helper 并补了显式测试
  - 本轮 targeted regression：`python -m pytest tests/test_preload_ohlcv_frames.py -q` -> `3 passed`；`python -m pytest tests/test_read_ohlcv_fallback.py -q` -> `5 passed`
  - 文档守卫：`python -m pytest tests/test_documentation_contracts.py -q` -> `3 passed`
  - 必跑验证：`python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`
  - 性能 smoke：在设置 `OFFLINE_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\offline_smoke_tmp`、`PERF_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\perf_smoke_tmp`、`PERF_SMOKE_OUTPUT_ROOT=C:\Users\11705\.codex\memories\perf_smoke_output` 后执行 `python tools/perf_smoke.py` -> `compare=0.089s`，相对 baseline `0.108s` 在 `20%` 容差内通过
  - 结论：这是对批量预加载输入规范化边界的一次低风险收口；没有增加系统复杂度，却把去重与顺序规则固定下来了

- 2026-04-05 Batch DK completed
  - `data/market_data.py` 已把 daily/THS 两条 MySQL 读取路径共用的列 SQL 拼装收口到 `_quoted_column_list_sql()`，避免继续在两处重复维护列顺序与 SQL identifier quoting 的 join 逻辑
  - `tests/test_read_daily_aliases.py` 已补守卫：helper 会稳定保留请求列顺序并生成 `` `trade_date`, `close`, `ts_code` `` 这种规范 SQL 片段；现有 daily/THS/OHLCV 回归继续覆盖不变
  - 本轮没有改变 MySQL 查询语义、没有新增 query abstraction 层，也没有修改列别名与 fallback 行为；只是把已有列 SQL 拼装逻辑收口成单点 helper 并补了显式测试
  - 本轮 targeted regression：`python -m pytest tests/test_read_daily_aliases.py -q` -> `7 passed`；`python -m pytest tests/test_read_thsindex_fallback.py -q` -> `5 passed`；`python -m pytest tests/test_read_ohlcv_fallback.py -q` -> `5 passed`
  - 文档守卫：`python -m pytest tests/test_documentation_contracts.py -q` -> `3 passed`
  - 必跑验证：`python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`
  - 性能 smoke：在设置 `OFFLINE_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\offline_smoke_tmp`、`PERF_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\perf_smoke_tmp`、`PERF_SMOKE_OUTPUT_ROOT=C:\Users\11705\.codex\memories\perf_smoke_output` 后执行 `python tools/perf_smoke.py` -> `compare=0.073s`，相对 baseline `0.108s` 在 `20%` 容差内通过
  - 结论：这是对 MySQL 列 SQL 拼装边界的一次低风险收口；没有增加系统复杂度，却把列顺序与 quoting 规则固定下来了

- 2026-04-05 Batch DL completed
  - `backtest/engine_batch_support.py` 已把 threading backend 的覆盖提示正文收口到 `_thread_backend_coverage_message()`，避免 `_thread_backend_mysql_guard_message()` 继续同时维护“缺缓存 / 覆盖不足 / 无法证明覆盖”三类分支文案
  - `tests/test_engine_batch_support.py` 已补守卫：部分覆盖时会稳定输出去重排序后的 sample；缺少 `price_cache` 或缓存类型不可证明时会返回固定提示文案
  - 本轮没有改变 threading guard 的触发条件、没有新增 backend policy 层，也没有修改最终串行回退语义；只是把已有覆盖提示分支收口成单点 helper 并补了显式测试
  - 本轮 targeted regression：`python -m pytest tests/test_engine_batch_support.py -q` -> `13 passed`；`python -m pytest tests/test_batch_session_cache.py -q` -> `32 passed`
  - 文档守卫：`python -m pytest tests/test_documentation_contracts.py -q` -> `3 passed`
  - 必跑验证：`python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`
  - 性能 smoke：在设置 `OFFLINE_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\offline_smoke_tmp`、`PERF_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\perf_smoke_tmp`、`PERF_SMOKE_OUTPUT_ROOT=C:\Users\11705\.codex\memories\perf_smoke_output` 后执行 `python tools/perf_smoke.py` -> `compare=0.098s`，相对 baseline `0.108s` 在 `20%` 容差内通过
  - 结论：这是对 threading 覆盖提示边界的一次低风险收口；没有增加系统复杂度，却把覆盖提示文案的分支规则固定下来了

- 2026-04-05 Batch DM completed
  - `data/market_data.py` 已把 MySQL 缺表/缺列匹配和“是否属于列缺失校验错误”的判断收口到 `_is_mysql_table_missing_error()`、`_is_mysql_unknown_column_error()`、`_is_missing_column_validation_error()`，避免 daily/THS/OHLCV 三条路径继续重复维护同一组字符串匹配规则
  - `tests/test_read_daily_aliases.py` 已补守卫：缺表/缺列错误会稳定命中大小写兼容的匹配规则；列缺失校验 helper 会接受“查询列不存在”和“行情缺少列”两类文案，但不会误吞其他校验错误
  - 本轮没有改变 MySQL 报错语义、没有新增异常包装层，也没有修改 fallback 触发条件；只是把已有错误识别逻辑收口成单点 helper 并补了显式测试
  - 本轮 targeted regression：`python -m pytest tests/test_read_daily_aliases.py -q` -> `9 passed`；`python -m pytest tests/test_read_thsindex_fallback.py -q` -> `5 passed`；`python -m pytest tests/test_read_ohlcv_fallback.py -q` -> `5 passed`
  - 文档守卫：`python -m pytest tests/test_documentation_contracts.py -q` -> `3 passed`
  - 必跑验证：`python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`
  - 性能 smoke：在设置 `OFFLINE_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\offline_smoke_tmp`、`PERF_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\perf_smoke_tmp`、`PERF_SMOKE_OUTPUT_ROOT=C:\Users\11705\.codex\memories\perf_smoke_output` 后执行 `python tools/perf_smoke.py` -> `compare=0.124s`，相对 baseline `0.108s` 在 `20%` 容差内通过
  - 结论：这是对 MySQL 错误识别边界的一次低风险收口；没有增加系统复杂度，却把缺表/缺列/列缺失校验的判定规则固定下来了

- 2026-04-05 Batch DN completed
  - `data/market_data.py` 已把 THS 指数日线读取完成前的收尾逻辑收口到 `_finalize_ths_index_daily_frame()`，统一 `ts_code/stock_code -> ths_index_code` 归一化、`vol -> volume` 提升与最终列选择
  - `tests/test_read_thsindex_fallback.py` 已补守卫：helper 会稳定把 `ts_code + vol` 输入收口成 `ths_index_code + volume` 输出；`tests/test_thsindex_local_source.py` 回归继续覆盖本地数据源路径不变
  - 本轮没有改变 THS 日线读取主流程、没有新增数据源 facade，也没有修改本地/MySQL fallback 语义；只是把已有收尾逻辑收口成单点 helper 并补了显式测试
  - 本轮 targeted regression：`python -m pytest tests/test_read_thsindex_fallback.py -q` -> `6 passed`；`python -m pytest tests/test_thsindex_local_source.py -q` -> `2 passed`
  - 文档守卫：`python -m pytest tests/test_documentation_contracts.py -q` -> `3 passed`
  - 必跑验证：`python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`
  - 性能 smoke：在设置 `OFFLINE_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\offline_smoke_tmp`、`PERF_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\perf_smoke_tmp`、`PERF_SMOKE_OUTPUT_ROOT=C:\Users\11705\.codex\memories\perf_smoke_output` 后执行 `python tools/perf_smoke.py` -> `compare=0.074s`，相对 baseline `0.108s` 在 `20%` 容差内通过
  - 结论：这是对 THS 日线收尾边界的一次低风险收口；没有增加系统复杂度，却把 code/volume 归一化和最终列选择规则固定下来了

- 2026-04-05 Batch DO completed
  - `backtest/engine_batch_support.py` 已在 `build_backtest_universe_df()` 中复用同一份 `st_mask`，避免股票池同时需要 ST 注册与 `exclude_st` 过滤时重复执行一次相同的 ST 正则匹配
  - `tests/test_engine_batch_support.py` 已补守卫：当 `stock_name` 存在且开启 `exclude_st` 时，`_st_stock_mask()` 只调用一次，同时过滤结果保持不变
  - 本轮没有改变 ST 判定规则、没有新增缓存层，也没有修改缺少 `stock_name` 时的现有行为；只是把已有 mask 复用到第二个分支，减少重复计算并补了显式测试
  - 本轮 targeted regression：`python -m pytest tests/test_engine_batch_support.py -q` -> `14 passed`；`python -m pytest tests/test_batch_session_cache.py -q` -> `32 passed`
  - 文档守卫：`python -m pytest tests/test_documentation_contracts.py -q` -> `3 passed`
  - 必跑验证：`python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`
  - 性能 smoke：在设置 `OFFLINE_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\offline_smoke_tmp`、`PERF_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\perf_smoke_tmp`、`PERF_SMOKE_OUTPUT_ROOT=C:\Users\11705\.codex\memories\perf_smoke_output` 后执行 `python tools/perf_smoke.py` -> `compare=0.105s`，相对 baseline `0.108s` 在 `20%` 容差内通过
  - 结论：这是对批量股票池 ST 过滤边界的一次低风险收口；没有增加系统复杂度，却减少了重复正则匹配

- 2026-04-05 Batch DP completed
  - `backtest/engine_batch_support.py` 已在 `build_backtest_universe_df()` 中复用同一份 `stock_code` 字符串序列，避免 `exclude_bj` 与 `universe_prefixes` 两个过滤分支在热路径里重复执行 `astype(str)`
  - `tests/test_engine_batch_support.py` 已补守卫：当同时启用北交所过滤与前缀过滤时，`stock_code` 列只做一次字符串转换，同时过滤结果保持不变
  - 本轮没有改变股票池过滤语义、没有新增缓存或中间 DataFrame，也没有修改 ST 注册逻辑；只是把已有 `stock_code` 字符串视图复用到两个过滤分支，减少重复转换并补了显式测试
  - 本轮 targeted regression：`python -m pytest tests/test_engine_batch_support.py -q` -> `15 passed`；`python -m pytest tests/test_batch_session_cache.py -q` -> `32 passed`
  - 文档守卫：`python -m pytest tests/test_documentation_contracts.py -q` -> `3 passed`
  - 必跑验证：在设置 `OFFLINE_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\offline_smoke_tmp` 后执行 `python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`
  - 性能 smoke：在设置 `PERF_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\perf_smoke_tmp`、`PERF_SMOKE_OUTPUT_ROOT=C:\Users\11705\.codex\memories\perf_smoke_output` 后执行 `python tools/perf_smoke.py` -> `compare=0.075s`，相对 baseline `0.108s` 在 `20%` 容差内通过
  - 结论：这是对批量股票池过滤热路径的一次低风险收口；没有增加系统复杂度，却减少了重复字符串转换

- 2026-04-05 Batch DQ completed
  - `data/market_data.py` 已把 MySQL 读取路径共用的“engine 缺失”与“查询结果为空”报文收口到 `_missing_mysql_engine_message()` 与 `_empty_mysql_result_message()`，避免 daily / THS daily / THS member 三条路径继续散落维护相同上下文字段
  - `tests/test_read_daily_aliases.py` 已补守卫：缺少 engine 时会稳定保留 `symbol_code` 标签；空结果报文 helper 会稳定保留 `db/table/code_label/start_date/end_date` 上下文
  - 本轮没有改变 MySQL 读取逻辑、没有新增异常包装层，也没有修改 fallback 触发条件；只是把已有报文格式收口成单点 helper 并补了显式测试
  - 本轮 targeted regression：`python -m pytest tests/test_read_daily_aliases.py -q` -> `11 passed`；`python -m pytest tests/test_read_thsindex_fallback.py -q` -> `6 passed`；`python -m pytest tests/test_read_ohlcv_fallback.py -q` -> `5 passed`
  - 文档守卫：`python -m pytest tests/test_documentation_contracts.py -q` -> `3 passed`
  - 必跑验证：在设置 `OFFLINE_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\offline_smoke_tmp` 后执行 `python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`
  - 性能 smoke：在设置 `PERF_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\perf_smoke_tmp`、`PERF_SMOKE_OUTPUT_ROOT=C:\Users\11705\.codex\memories\perf_smoke_output` 后执行 `python tools/perf_smoke.py` -> `compare=0.086s`，相对 baseline `0.108s` 在 `20%` 容差内通过
  - 结论：这是对 MySQL 读取报文边界的一次低风险收口；没有增加系统复杂度，却把关键上下文字段的格式固定下来了

- 2026-04-05 Batch DR completed
  - `data/market_data.py` 已把 daily / THS daily 两条 MySQL 读取路径共用的 `SELECT ... FROM ... WHERE ...` 拼装收口到 `_build_mysql_select_query()`，避免继续在主流程和内部闭包中重复维护相同的 SQL 片段拼接
  - `tests/test_read_daily_aliases.py` 已补守卫：helper 会在无筛选条件时只生成基础 `SELECT`，有时间窗条件时稳定按原顺序追加 `WHERE ... AND ...`
  - 本轮没有改变 MySQL 查询列、没有新增 query builder 层，也没有修改时间窗过滤语义；只是把已有 SQL 拼装逻辑收口成单点 helper 并补了显式测试
  - 本轮 targeted regression：`python -m pytest tests/test_read_daily_aliases.py -q` -> `12 passed`；`python -m pytest tests/test_read_thsindex_fallback.py -q` -> `6 passed`；`python -m pytest tests/test_read_ohlcv_fallback.py -q` -> `5 passed`
  - 文档守卫：`python -m pytest tests/test_documentation_contracts.py -q` -> `3 passed`
  - 必跑验证：在设置 `OFFLINE_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\offline_smoke_tmp` 后执行 `python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`
  - 性能 smoke：在设置 `PERF_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\perf_smoke_tmp`、`PERF_SMOKE_OUTPUT_ROOT=C:\Users\11705\.codex\memories\perf_smoke_output` 后执行 `python tools/perf_smoke.py` -> `compare=0.092s`，相对 baseline `0.108s` 在 `20%` 容差内通过
  - 结论：这是对 MySQL 查询拼装边界的一次低风险收口；没有增加系统复杂度，却把基础 SQL 拼装规则固定下来了

- 2026-04-05 Batch DS completed
  - `data/market_data.py` 已把 daily / THS daily / OHLCV 三条本地数据读取路径共用的 `LOCAL_DATA_DIR` 解析与 `_read_local_daily()` 调用收口到 `_try_read_local_market_daily()`，避免继续在三个主流程里重复维护相同的本地读取入口
  - `tests/test_read_daily_aliases.py` 已补守卫：helper 在未配置本地目录时会稳定返回 `None`；配置本地目录后会原样转发 `symbol_code/start_date/end_date/columns`
  - 本轮没有改变本地 CSV fallback 语义、没有新增数据源抽象层，也没有修改 THS/OHLCV 的收尾逻辑；只是把已有本地读取入口收口成单点 helper 并补了显式测试
  - 本轮 targeted regression：`python -m pytest tests/test_read_daily_aliases.py -q` -> `14 passed`；`python -m pytest tests/test_read_thsindex_fallback.py -q` -> `6 passed`；`python -m pytest tests/test_read_ohlcv_fallback.py -q` -> `5 passed`
  - 文档守卫：`python -m pytest tests/test_documentation_contracts.py -q` -> `3 passed`
  - 必跑验证：在设置 `OFFLINE_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\offline_smoke_tmp` 后执行 `python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`
  - 性能 smoke：在设置 `PERF_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\perf_smoke_tmp`、`PERF_SMOKE_OUTPUT_ROOT=C:\Users\11705\.codex\memories\perf_smoke_output` 后执行 `python tools/perf_smoke.py` -> `compare=0.083s`，相对 baseline `0.108s` 在 `20%` 容差内通过
  - 结论：这是对本地行情读取入口边界的一次低风险收口；没有增加系统复杂度，却减少了重复的本地目录判定与参数转发

- 2026-04-05 Batch DT completed
  - `backtest/engine_batch_support.py` 已让 `build_backtest_universe_df()` 在注册 ST 股票代码时直接把 `stock_code` 列切片传给 `_normalized_nonempty_stock_codes()`，避免热路径先 `.tolist()` 再二次遍历的中间列表分配
  - `tests/test_engine_batch_support.py` 已补守卫：ST 注册路径会直接接收 `pd.Series` 输入，注册结果保持不变
  - 本轮没有改变 ST 判定规则、没有新增缓存结构，也没有修改股票池过滤行为；只是去掉了注册前的多余列表物化并补了显式测试
  - 本轮 targeted regression：`python -m pytest tests/test_engine_batch_support.py -q` -> `16 passed`；`python -m pytest tests/test_batch_session_cache.py -q` -> `32 passed`
  - 文档守卫：`python -m pytest tests/test_documentation_contracts.py -q` -> `3 passed`
  - 必跑验证：在设置 `OFFLINE_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\offline_smoke_tmp` 后执行 `python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`
  - 性能 smoke：在设置 `PERF_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\perf_smoke_tmp`、`PERF_SMOKE_OUTPUT_ROOT=C:\Users\11705\.codex\memories\perf_smoke_output` 后执行 `python tools/perf_smoke.py` -> `compare=0.092s`，相对 baseline `0.108s` 在 `20%` 容差内通过
  - 结论：这是对批量股票池 ST 注册热路径的一次低风险收口；没有增加系统复杂度，却去掉了一次不必要的中间列表分配

- 2026-04-05 Batch DU completed
  - `data/market_data.py` 已把 daily / THS daily 两条 MySQL 读取路径共用的“请求列 -> `wanted_cols + cols_sql`”解析收口到 `_resolve_mysql_select_columns()`，避免继续在主流程和 THS 内部回退循环里重复维护同一段列解析逻辑
  - `tests/test_read_daily_aliases.py` 已补守卫：helper 对 `None` 会稳定回退到 `*`，对显式列列表会保持去重后的列顺序并生成一致的 SQL 片段
  - 本轮没有改变 MySQL 列请求语义、没有新增 query abstraction 层，也没有修改 THS 的列回退链；只是把已有列解析逻辑收口成单点 helper 并补了显式测试
  - 本轮 targeted regression：`python -m pytest tests/test_read_daily_aliases.py -q` -> `15 passed`；`python -m pytest tests/test_read_thsindex_fallback.py -q` -> `6 passed`；`python -m pytest tests/test_read_ohlcv_fallback.py -q` -> `5 passed`
  - 文档守卫：`python -m pytest tests/test_documentation_contracts.py -q` -> `3 passed`
  - 必跑验证：在设置 `OFFLINE_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\offline_smoke_tmp` 后执行 `python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`
  - 性能 smoke：在设置 `PERF_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\perf_smoke_tmp`、`PERF_SMOKE_OUTPUT_ROOT=C:\Users\11705\.codex\memories\perf_smoke_output` 后执行 `python tools/perf_smoke.py` -> `compare=0.093s`，相对 baseline `0.108s` 在 `20%` 容差内通过
  - 结论：这是对 MySQL 请求列解析边界的一次低风险收口；没有增加系统复杂度，却把 `wanted_cols` 与 SQL 列片段的生成规则固定下来了

- 2026-04-05 Batch DV completed
  - `data/market_data.py` 已把 daily / THS daily / THS member 三条 MySQL 读取路径共用的 engine 获取与空 engine 失败逻辑收口到 `_require_mysql_engine()`，避免继续在三处重复维护同一段 `_get_mysql_engine() + DataSourceError` 分支
  - `tests/test_read_daily_aliases.py` 已补守卫：helper 在 engine 存在时会原样返回，在缺失时会稳定保留 `db/code_label/code_value` 上下文
  - 本轮没有改变 MySQL engine 选择逻辑、没有新增连接管理层，也没有修改 fallback 语义；只是把已有“必需 engine”检查收口成单点 helper 并补了显式测试
  - 本轮 targeted regression：`python -m pytest tests/test_read_daily_aliases.py -q` -> `16 passed`；`python -m pytest tests/test_read_thsindex_fallback.py -q` -> `6 passed`；`python -m pytest tests/test_read_ohlcv_fallback.py -q` -> `5 passed`
  - 文档守卫：`python -m pytest tests/test_documentation_contracts.py -q` -> `3 passed`
  - 必跑验证：在设置 `OFFLINE_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\offline_smoke_tmp` 后执行 `python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`
  - 性能 smoke：在设置 `PERF_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\perf_smoke_tmp`、`PERF_SMOKE_OUTPUT_ROOT=C:\Users\11705\.codex\memories\perf_smoke_output` 后执行 `python tools/perf_smoke.py` -> `compare=0.073s`，相对 baseline `0.108s` 在 `20%` 容差内通过
  - 结论：这是对 MySQL engine 前置校验边界的一次低风险收口；没有增加系统复杂度，却把缺失 engine 的失败入口固定下来了

- 2026-04-05 Batch DW completed
  - `data/market_data.py` 已把 daily / THS daily 两条 MySQL 读取路径共用的 SQLAlchemy 错误分类与上抛逻辑收口到 `_raise_mysql_query_error()`，避免继续在两处分别维护“缺表 / 缺列 / 通用查询失败”的分支
  - `tests/test_read_daily_aliases.py` 已补守卫：helper 会稳定把缺表映射成 `FileNotFoundError`、把缺列映射成 `DataValidationError`，并在通用失败时保留 `db/table/code_label/err` 上下文
  - 本轮没有改变 MySQL 报错语义、没有新增异常层级，也没有修改 THS 的回退链；只是把已有错误映射逻辑收口成单点 helper 并补了显式测试
  - 本轮 targeted regression：`python -m pytest tests/test_read_daily_aliases.py -q` -> `17 passed`；`python -m pytest tests/test_read_thsindex_fallback.py -q` -> `6 passed`；`python -m pytest tests/test_read_ohlcv_fallback.py -q` -> `5 passed`
  - 文档守卫：`python -m pytest tests/test_documentation_contracts.py -q` -> `3 passed`
  - 必跑验证：在设置 `OFFLINE_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\offline_smoke_tmp` 后执行 `python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`
  - 性能 smoke：在设置 `PERF_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\perf_smoke_tmp`、`PERF_SMOKE_OUTPUT_ROOT=C:\Users\11705\.codex\memories\perf_smoke_output` 后执行 `python tools/perf_smoke.py` -> `compare=0.127s`，相对 baseline `0.108s` 在 `20%` 容差内通过
  - 结论：这是对 MySQL 读取错误映射边界的一次低风险收口；没有增加系统复杂度，却把异常分类规则固定下来了

- 2026-04-05 Batch DX completed
  - `data/market_data.py` 已把 daily / THS 请求列规范化共用的 `trade_date` 自动补入逻辑收口到 `_ensure_trade_date_requested()`，避免两条列规范化路径继续分别维护同一段“缺少 trade_date 时插到首列”的规则
  - `tests/test_read_daily_aliases.py` 已补守卫：helper 仅在缺少 `trade_date` 时补到首位，已有 `trade_date` 时保持原顺序不变
  - 本轮没有改变列别名语义、没有新增列 schema 层，也没有修改 THS 的 volume/code 归一化规则；只是把已有 `trade_date` 自动补入逻辑收口成单点 helper 并补了显式测试
  - 本轮 targeted regression：`python -m pytest tests/test_read_daily_aliases.py -q` -> `18 passed`；`python -m pytest tests/test_read_thsindex_fallback.py -q` -> `6 passed`；`python -m pytest tests/test_read_ohlcv_fallback.py -q` -> `5 passed`
  - 文档守卫：`python -m pytest tests/test_documentation_contracts.py -q` -> `3 passed`
  - 必跑验证：在设置 `OFFLINE_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\offline_smoke_tmp` 后执行 `python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`
  - 性能 smoke：在设置 `PERF_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\perf_smoke_tmp`、`PERF_SMOKE_OUTPUT_ROOT=C:\Users\11705\.codex\memories\perf_smoke_output` 后执行 `python tools/perf_smoke.py` -> `compare=0.067s`，相对 baseline `0.108s` 在 `20%` 容差内通过
  - 结论：这是对请求列规范化边界的一次低风险收口；没有增加系统复杂度，却把 `trade_date` 自动补入规则固定下来了

- 2026-04-05 Batch DY completed
  - `data/market_data.py` 已把 daily / THS daily 两条 MySQL 读取路径共用的 `pd.read_sql(text(query), ...) + SQLAlchemyError` 捕获入口收口到 `_read_mysql_query_frame()`，避免继续在主流程和 THS 内部闭包里分别维护同一段查询执行逻辑
  - `tests/test_read_daily_aliases.py` 已补守卫：helper 会稳定转发 `query/engine/params`，同时保留现有错误映射链不变
  - 本轮没有改变 MySQL 查询语义、没有新增数据访问层，也没有修改缺表/缺列/通用失败的分类规则；只是把已有查询执行入口收口成单点 helper 并补了显式测试
  - 本轮 targeted regression：`python -m pytest tests/test_read_daily_aliases.py -q` -> `19 passed`；`python -m pytest tests/test_read_thsindex_fallback.py -q` -> `6 passed`；`python -m pytest tests/test_read_ohlcv_fallback.py -q` -> `5 passed`
  - 文档守卫：`python -m pytest tests/test_documentation_contracts.py -q` -> `3 passed`
  - 必跑验证：在设置 `OFFLINE_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\offline_smoke_tmp` 后执行 `python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`
  - 性能 smoke：在设置 `PERF_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\perf_smoke_tmp`、`PERF_SMOKE_OUTPUT_ROOT=C:\Users\11705\.codex\memories\perf_smoke_output` 后执行 `python tools/perf_smoke.py` -> `compare=0.074s`，相对 baseline `0.108s` 在 `20%` 容差内通过
  - 结论：这是对 MySQL 查询执行入口边界的一次低风险收口；没有增加系统复杂度，却把查询执行与错误捕获的入口固定下来了

- 2026-04-05 Batch DZ completed
  - `data/market_data.py` 已把 daily / THS daily 两条 MySQL 读取路径共用的“空结果 -> `PriceDataError`”上抛逻辑收口到 `_raise_empty_mysql_result()`，避免继续在两处重复维护同一段报错构造分支
  - `tests/test_read_daily_aliases.py` 已补守卫：helper 会稳定保留 `db/table/code_label/start_date/end_date` 上下文
  - 本轮没有改变空结果报错语义、没有新增异常层级，也没有修改 MySQL 查询路径；只是把已有空结果上抛逻辑收口成单点 helper 并补了显式测试
  - 本轮 targeted regression：`python -m pytest tests/test_read_daily_aliases.py -q` -> `20 passed`；`python -m pytest tests/test_read_thsindex_fallback.py -q` -> `6 passed`；`python -m pytest tests/test_read_ohlcv_fallback.py -q` -> `5 passed`
  - 文档守卫：`python -m pytest tests/test_documentation_contracts.py -q` -> `3 passed`
  - 必跑验证：在设置 `OFFLINE_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\offline_smoke_tmp` 后执行 `python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`
  - 性能 smoke：在设置 `PERF_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\perf_smoke_tmp`、`PERF_SMOKE_OUTPUT_ROOT=C:\Users\11705\.codex\memories\perf_smoke_output` 后执行 `python tools/perf_smoke.py` -> `compare=0.075s`，相对 baseline `0.108s` 在 `20%` 容差内通过
  - 结论：这是对 MySQL 空结果边界的一次低风险收口；没有增加系统复杂度，却把空结果失败入口固定下来了

- 2026-04-05 Batch EA completed
  - `data/market_data.py` 已把 daily / THS 请求列规范化共用的“去空白 + 去 None + strip”预清洗逻辑收口到 `_clean_requested_columns()`，避免两条列规范化路径继续分别维护同一段基础清洗循环
  - `tests/test_read_daily_aliases.py` 已补守卫：helper 会稳定去掉空字符串与 `None`，并保留去空白后的原始列顺序
  - 本轮没有改变列别名映射语义、没有新增列 schema 抽象，也没有修改 `trade_date`/`volume` 补入规则；只是把已有列预清洗逻辑收口成单点 helper 并补了显式测试
  - 本轮 targeted regression：`python -m pytest tests/test_read_daily_aliases.py -q` -> `21 passed`；`python -m pytest tests/test_read_thsindex_fallback.py -q` -> `6 passed`；`python -m pytest tests/test_read_ohlcv_fallback.py -q` -> `5 passed`
  - 文档守卫：`python -m pytest tests/test_documentation_contracts.py -q` -> `3 passed`
  - 必跑验证：在设置 `OFFLINE_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\offline_smoke_tmp` 后执行 `python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`
  - 性能 smoke：在设置 `PERF_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\perf_smoke_tmp`、`PERF_SMOKE_OUTPUT_ROOT=C:\Users\11705\.codex\memories\perf_smoke_output` 后执行 `python tools/perf_smoke.py` -> `compare=0.072s`，相对 baseline `0.108s` 在 `20%` 容差内通过
  - 结论：这是对请求列预清洗边界的一次低风险收口；没有增加系统复杂度，却把基础列清洗入口固定下来了

- 2026-04-05 Batch EB completed
  - `data/local_source.py` 已把本地行情列请求规范化共用的“去空白 + 去 None + strip”预清洗逻辑收口到 `_clean_local_requested_columns()`，避免 `_normalize_local_requested_columns()` 继续内联维护同一段基础清洗循环
  - `tests/test_local_source.py` 已补守卫：helper 会稳定去掉空字符串与 `None`，并保留去空白后的原始列顺序
  - 本轮没有改变本地 CSV 列别名语义、没有新增跨模块共享层，也没有修改 `trade_date` 自动补入与 `stock_code/volume` 归一化规则；只是把已有列预清洗逻辑收口成单点 helper 并补了显式测试
  - 本轮 targeted regression：`python -m pytest tests/test_local_source.py -q` -> `5 passed`；`python -m pytest tests/test_read_daily_aliases.py -q` -> `21 passed`
  - 文档守卫：`python -m pytest tests/test_documentation_contracts.py -q` -> `3 passed`
  - 必跑验证：在设置 `OFFLINE_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\offline_smoke_tmp` 后执行 `python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`
  - 性能 smoke：在设置 `PERF_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\perf_smoke_tmp`、`PERF_SMOKE_OUTPUT_ROOT=C:\Users\11705\.codex\memories\perf_smoke_output` 后执行 `python tools/perf_smoke.py` -> `compare=0.088s`，相对 baseline `0.108s` 在 `20%` 容差内通过
  - 结论：这是对本地行情列预清洗边界的一次低风险收口；没有增加系统复杂度，却把本地列清洗入口固定下来了

- 2026-04-05 Batch EC completed
  - `data/local_source.py` 已把本地 CSV 读取路径里 `usecols` 所需的 alias 扩展收口到 `_build_local_read_usecols_folded()`，避免 `_read_local_daily()` 继续内联维护 `stock_code -> ts_code` 与 `volume -> vol` 的读取列补充规则
  - `tests/test_local_source.py` 已补守卫：helper 会稳定为 `stock_code/volume` 请求补入 `ts_code/vol`，并保持大小写无关的列匹配集合
  - 本轮没有改变本地 CSV 列选择语义、没有新增读取抽象层，也没有修改 `trade_date` 过滤、排序或最终输出列规则；只是把已有读取列扩展逻辑收口成单点 helper 并补了显式测试
  - 本轮 targeted regression：`python -m pytest tests/test_local_source.py -q` -> `6 passed`；`python -m pytest tests/test_read_daily_aliases.py -q` -> `21 passed`
  - 文档守卫：`python -m pytest tests/test_documentation_contracts.py -q` -> `3 passed`
  - 必跑验证：在设置 `OFFLINE_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\offline_smoke_tmp` 后执行 `python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`
  - 性能 smoke：在设置 `PERF_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\perf_smoke_tmp`、`PERF_SMOKE_OUTPUT_ROOT=C:\Users\11705\.codex\memories\perf_smoke_output` 后执行 `python tools/perf_smoke.py` -> `compare=0.074s`，相对 baseline `0.108s` 在 `20%` 容差内通过
  - 结论：这是对本地 CSV 读取列扩展边界的一次低风险收口；没有增加系统复杂度，却把 alias 列补入规则固定下来了

- 2026-04-05 Batch ED completed
  - `data/local_source.py` 已把本地行情结果里的 `ts_code -> stock_code` 与 `vol -> volume` 回填逻辑收口到 `_promote_local_alias_columns()`，避免 `_read_local_daily()` 继续内联维护同一段别名回填规则
  - `tests/test_local_source.py` 已补守卫：helper 在存在 `ts_code/vol` 时会稳定回填 `stock_code/volume`，在缺少 `ts_code` 时则回退到 `symbol_code`
  - 本轮没有改变本地 CSV 输出列语义、没有新增结果封装层，也没有修改日期过滤、排序或缺列报错规则；只是把已有别名回填逻辑收口成单点 helper 并补了显式测试
  - 本轮 targeted regression：`python -m pytest tests/test_local_source.py -q` -> `7 passed`；`python -m pytest tests/test_read_daily_aliases.py -q` -> `21 passed`
  - 文档守卫：`python -m pytest tests/test_documentation_contracts.py -q` -> `3 passed`
  - 必跑验证：在设置 `OFFLINE_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\offline_smoke_tmp` 后执行 `python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`
  - 性能 smoke：在设置 `PERF_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\perf_smoke_tmp`、`PERF_SMOKE_OUTPUT_ROOT=C:\Users\11705\.codex\memories\perf_smoke_output` 后执行 `python tools/perf_smoke.py` -> `compare=0.070s`，相对 baseline `0.108s` 在 `20%` 容差内通过
  - 结论：这是对本地行情别名回填边界的一次低风险收口；没有增加系统复杂度，却把输出列补齐规则固定下来了

- 2026-04-05 Batch EE completed
  - `data/universe_utils.py` 已把 `select_time()` 中 `trade_date` 序列解析收口到 `_coerce_select_time_trade_dates()`，避免主函数继续内联维护 `YYYYMMDD`、`yy/mm/dd` 与通用日期字符串三种解析分支
  - `tests/test_select_time_contract.py` 已补守卫：helper 会稳定兼容 `YYYYMMDD` 与 `yy/mm/dd` 两类字符串输入，保持原有解析结果不变
  - 本轮没有改变 `select_time()` 的时间窗口语义、没有新增时间切片抽象层，也没有修改索引分支或异常边界；只是把已有日期序列解析逻辑收口成单点 helper 并补了显式测试
  - 本轮 targeted regression：`python -m pytest tests/test_select_time_contract.py -q` -> `4 passed`
  - 文档守卫：`python -m pytest tests/test_documentation_contracts.py -q` -> `3 passed`
  - 必跑验证：在设置 `OFFLINE_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\offline_smoke_tmp` 后执行 `python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`
  - 性能 smoke：在设置 `PERF_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\perf_smoke_tmp`、`PERF_SMOKE_OUTPUT_ROOT=C:\Users\11705\.codex\memories\perf_smoke_output` 后执行 `python tools/perf_smoke.py` -> `compare=0.074s`，相对 baseline `0.108s` 在 `20%` 容差内通过
  - 结论：这是对时间切片日期解析边界的一次低风险收口；没有增加系统复杂度，却把 `trade_date` 序列解析入口固定下来了

- 2026-04-05 Batch EF completed
  - `data/market_data.py` 已把日线 MySQL 结果里的 `ts_code -> stock_code` 归一化与 `vol -> volume` 提升收口到 `_finalize_daily_frame()`，避免 `read_daily_from_mysql()` 继续内联维护同一段收尾规则
  - `tests/test_read_daily_aliases.py` 已补守卫：helper 会稳定把 `ts_code` 输出收口为 `stock_code`，并在存在 `vol` 时补出 `volume`
  - 本轮没有改变日线 MySQL 查询语义、没有新增数据访问抽象层，也没有修改时间窗、排序或空结果报错规则；只是把已有结果收尾逻辑收口成单点 helper 并补了显式测试
  - 本轮 targeted regression：`python -m pytest tests/test_read_daily_aliases.py -q` -> `22 passed`
  - 文档守卫：`python -m pytest tests/test_documentation_contracts.py -q` -> `3 passed`
  - 必跑验证：在设置 `OFFLINE_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\offline_smoke_tmp` 后执行 `python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`
  - 性能 smoke：在设置 `PERF_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\perf_smoke_tmp`、`PERF_SMOKE_OUTPUT_ROOT=C:\Users\11705\.codex\memories\perf_smoke_output` 后执行 `python tools/perf_smoke.py` -> `compare=0.088s`，相对 baseline `0.108s` 在 `20%` 容差内通过
  - 结论：这是对日线结果收尾边界的一次低风险收口；没有增加系统复杂度，却把列归一化与成交量别名提升入口固定下来了

- 2026-04-05 Batch EG completed
  - `data/market_data.py` 已把 OHLCV 收尾中的列保留顺序收口到 `_build_ohlcv_keep_columns()`，避免 `_finalize_ohlcv_frame()` 继续内联维护“基础列 + 可选 `stock_name/volume/vol`”的拼接规则
  - `tests/test_read_ohlcv_fallback.py` 已补守卫：helper 会稳定保留基础 OHLCV 列顺序，并在存在时按固定顺序追加 `stock_name`、`volume`、`vol`
  - 本轮没有改变 OHLCV fallback 语义、没有新增读取抽象层，也没有修改本地/MySQL 回退链；只是把已有列保留规则收口成单点 helper 并补了显式测试
  - 本轮 targeted regression：`python -m pytest tests/test_read_ohlcv_fallback.py -q` -> `6 passed`；`python -m pytest tests/test_read_daily_aliases.py -q` -> `22 passed`
  - 文档守卫：`python -m pytest tests/test_documentation_contracts.py -q` -> `3 passed`
  - 必跑验证：在设置 `OFFLINE_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\offline_smoke_tmp` 后执行 `python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`
  - 性能 smoke：在设置 `PERF_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\perf_smoke_tmp`、`PERF_SMOKE_OUTPUT_ROOT=C:\Users\11705\.codex\memories\perf_smoke_output` 后执行 `python tools/perf_smoke.py` -> `compare=0.076s`，相对 baseline `0.108s` 在 `20%` 容差内通过
  - 结论：这是对 OHLCV 输出列顺序边界的一次低风险收口；没有增加系统复杂度，却把列保留规则固定下来了

- 2026-04-05 Batch EH completed
  - `data/local_source.py` 已把本地 CSV 读取末尾的 `trade_date` 排序与索引重置收口到 `_normalize_local_trade_date_order()`，避免 `_read_local_daily()` 继续内联维护同一段顺序归一化逻辑
  - `tests/test_local_source.py` 已补守卫：helper 会在本地行情日期乱序且索引非 `RangeIndex` 时稳定按 `trade_date` 升序重排并重置索引
  - 本轮没有改变本地 CSV 过滤语义、没有新增读取抽象层，也没有修改列别名回填或缺列报错规则；只是把已有顺序归一化逻辑收口成单点 helper 并补了显式测试
  - 本轮 targeted regression：`python -m pytest tests/test_local_source.py -q` -> `8 passed`；`python -m pytest tests/test_read_daily_aliases.py -q` -> `22 passed`
  - 文档守卫：`python -m pytest tests/test_documentation_contracts.py -q` -> `3 passed`
  - 必跑验证：在设置 `OFFLINE_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\offline_smoke_tmp` 后执行 `python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`
  - 性能 smoke：在设置 `PERF_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\perf_smoke_tmp`、`PERF_SMOKE_OUTPUT_ROOT=C:\Users\11705\.codex\memories\perf_smoke_output` 后执行 `python tools/perf_smoke.py` -> `compare=0.074s`，相对 baseline `0.108s` 在 `20%` 容差内通过
  - 结论：这是对本地行情顺序归一化边界的一次低风险收口；没有增加系统复杂度，却把排序与索引重置入口固定下来了

- 2026-04-05 Batch EI completed
  - `data/universe_utils.py` 已把本地 `stock_basic.csv` 的 `ts_code/name -> stock_code/stock_name` 别名提升收口到 `_promote_local_stock_basic_aliases()`，避免 `_normalize_local_stock_basic_frame()` 继续内联维护同一段历史列名兼容逻辑
  - `tests/test_stock_basic_local.py` 已补守卫：helper 会稳定把历史列名收口到 `stock_code/stock_name`，并保持其他列顺序不变
  - 本轮没有改变本地股票列表读取语义、没有新增数据源抽象层，也没有修改缺列报错规则；只是把已有别名提升逻辑收口成单点 helper 并补了显式测试
  - 本轮 targeted regression：`python -m pytest tests/test_stock_basic_local.py -q` -> `3 passed`；`python -m pytest tests/test_select_time_contract.py -q` -> `4 passed`
  - 文档守卫：`python -m pytest tests/test_documentation_contracts.py -q` -> `3 passed`
  - 必跑验证：在设置 `OFFLINE_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\offline_smoke_tmp` 后执行 `python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`
  - 性能 smoke：在设置 `PERF_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\perf_smoke_tmp`、`PERF_SMOKE_OUTPUT_ROOT=C:\Users\11705\.codex\memories\perf_smoke_output` 后执行 `python tools/perf_smoke.py` -> `compare=0.074s`，相对 baseline `0.108s` 在 `20%` 容差内通过
  - 结论：这是对本地股票列表别名兼容边界的一次低风险收口；没有增加系统复杂度，却把本地列名提升入口固定下来了

- 2026-04-05 Batch EJ completed
  - `backtest/engine_batch_support.py` 已把股票行业映射构建前的 `stock_code/industry` 预清洗收口到 `_normalize_stock_industry_frame()`，避免 `_build_stock_industry_map_from_df()` 继续内联维护必需列检查、代码归一化与空白过滤逻辑
  - `tests/test_engine_batch_support.py` 已补守卫：helper 会稳定只保留 `stock_code/industry` 两列，统一大写股票代码，并过滤空白代码
  - 本轮没有改变行业映射过滤语义、没有新增缓存或抽象层，也没有修改保留首个重复值的规则；只是把已有预清洗逻辑收口成单点 helper 并补了显式测试
  - 本轮 targeted regression：`python -m pytest tests/test_engine_batch_support.py -q` -> `17 passed`；`python -m pytest tests/test_batch_session_cache.py -q` -> `32 passed`
  - 文档守卫：`python -m pytest tests/test_documentation_contracts.py -q` -> `3 passed`
  - 必跑验证：在设置 `OFFLINE_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\offline_smoke_tmp` 后执行 `python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`
  - 性能 smoke：在设置 `PERF_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\perf_smoke_tmp`、`PERF_SMOKE_OUTPUT_ROOT=C:\Users\11705\.codex\memories\perf_smoke_output` 后执行 `python tools/perf_smoke.py` -> `compare=0.080s`，相对 baseline `0.108s` 在 `20%` 容差内通过
  - 结论：这是对股票行业映射预清洗边界的一次低风险收口；没有增加系统复杂度，却把行业映射入口的数据整理规则固定下来了

- 2026-04-05 Batch EK completed
  - `backtest/engine_batch_support.py` 已把 threading 覆盖检查中的缺失股票代码整理收口到 `_missing_price_cache_codes()`，避免 `_thread_backend_coverage_message()` 继续内联维护“标准化、去重、排序缺失代码”的规则
  - `tests/test_engine_batch_support.py` 已补守卫：helper 会稳定过滤空白、统一大小写、去重并按字母序返回缺失股票代码
  - 本轮没有改变 threading 安全降级语义、没有新增并发抽象层，也没有修改 coverage/guard 文案规则；只是把已有缺失代码整理逻辑收口成单点 helper 并补了显式测试
  - 本轮 targeted regression：`python -m pytest tests/test_engine_batch_support.py -q` -> `18 passed`；`python -m pytest tests/test_batch_session_cache.py -q` -> `32 passed`
  - 文档守卫：`python -m pytest tests/test_documentation_contracts.py -q` -> `3 passed`
  - 必跑验证：在设置 `OFFLINE_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\offline_smoke_tmp` 后执行 `python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`
  - 性能 smoke：在设置 `PERF_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\perf_smoke_tmp`、`PERF_SMOKE_OUTPUT_ROOT=C:\Users\11705\.codex\memories\perf_smoke_output` 后执行 `python tools/perf_smoke.py` -> `compare=0.079s`，相对 baseline `0.108s` 在 `20%` 容差内通过
  - 结论：这是对 threading 覆盖检查边界的一次低风险收口；没有增加系统复杂度，却把缺失代码整理入口固定下来了

- 2026-04-05 Batch EL completed
  - `backtest/engine_batch_support.py` 已把股票池 ST 注册所需的代码集合整理收口到 `_registered_st_stock_codes()`，避免 `build_backtest_universe_df()` 继续内联维护“按 `st_mask` 切片 + 代码标准化 + set 去重”的组合逻辑
  - `tests/test_engine_batch_support.py` 已补守卫：helper 会稳定只从命中的 ST 行提取股票代码、过滤空白值并统一成大写集合
  - 本轮没有改变 ST 识别语义、没有新增缓存或抽象层，也没有修改股票池过滤规则；只是把已有 ST 注册代码整理逻辑收口成单点 helper 并补了显式测试
  - 本轮 targeted regression：`python -m pytest tests/test_engine_batch_support.py -q` -> `19 passed`；`python -m pytest tests/test_batch_session_cache.py -q` -> `32 passed`
  - 文档守卫：`python -m pytest tests/test_documentation_contracts.py -q` -> `3 passed`
  - 必跑验证：在设置 `OFFLINE_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\offline_smoke_tmp` 后执行 `python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`
  - 性能 smoke：在设置 `PERF_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\perf_smoke_tmp`、`PERF_SMOKE_OUTPUT_ROOT=C:\Users\11705\.codex\memories\perf_smoke_output` 后执行 `python tools/perf_smoke.py` -> `compare=0.088s`，相对 baseline `0.108s` 在 `20%` 容差内通过
  - 结论：这是对 ST 注册代码整理边界的一次低风险收口；没有增加系统复杂度，却把 ST 代码提取入口固定下来了

- 2026-04-05 Batch EM completed
  - `backtest/engine_batch_support.py` 已把股票池 DataFrame 转代码列表的边界收口到 `_backtest_stock_code_list()`，避免 `resolve_backtest_stock_codes()` 继续内联维护 `stock_code.astype(str).tolist()` 这段转换逻辑
  - `tests/test_engine_batch_support.py` 已补守卫：helper 会稳定保持股票池顺序，并把非字符串 `stock_code` 值转成字符串输出
  - 本轮没有改变股票池筛选语义、没有新增缓存或抽象层，也没有修改并发/backend 判定规则；只是把已有代码列表转换逻辑收口成单点 helper 并补了显式测试
  - 本轮 targeted regression：`python -m pytest tests/test_engine_batch_support.py -q` -> `20 passed`；`python -m pytest tests/test_batch_session_cache.py -q` -> `32 passed`
  - 文档守卫：`python -m pytest tests/test_documentation_contracts.py -q` -> `3 passed`
  - 必跑验证：在设置 `OFFLINE_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\offline_smoke_tmp` 后执行 `python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`
  - 性能 smoke：在设置 `PERF_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\perf_smoke_tmp`、`PERF_SMOKE_OUTPUT_ROOT=C:\Users\11705\.codex\memories\perf_smoke_output` 后执行 `python tools/perf_smoke.py` -> `compare=0.075s`，相对 baseline `0.108s` 在 `20%` 容差内通过
  - 结论：这是对股票池代码列表边界的一次低风险收口；没有增加系统复杂度，却把代码列表转换入口固定下来了

- 2026-04-05 Batch EN completed
  - `data/market_data.py` 已把 THS 指数列候选链中的 volume 回退生成逻辑收口到 `_build_ths_index_volume_fallback_candidates()`，避免 `_build_ths_index_mysql_column_candidates()` 继续内联维护“`volume -> vol -> 去掉成交量`”的候选拼装规则
  - `tests/test_read_thsindex_fallback.py` 已补守卫：helper 会稳定保持“先替换为 `vol`，再删除成交量列”的回退顺序
  - 本轮没有改变 THS 指数 MySQL fallback 语义、没有新增读取抽象层，也没有修改表名探测或最终列收尾规则；只是把已有 volume 回退候选逻辑收口成单点 helper 并补了显式测试
  - 本轮 targeted regression：`python -m pytest tests/test_read_thsindex_fallback.py -q` -> `7 passed`；`python -m pytest tests/test_read_daily_aliases.py -q` -> `22 passed`；`python -m pytest tests/test_read_ohlcv_fallback.py -q` -> `6 passed`
  - 文档守卫：`python -m pytest tests/test_documentation_contracts.py -q` -> `3 passed`
  - 必跑验证：在设置 `OFFLINE_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\offline_smoke_tmp` 后执行 `python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`
  - 性能 smoke：在设置 `PERF_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\perf_smoke_tmp`、`PERF_SMOKE_OUTPUT_ROOT=C:\Users\11705\.codex\memories\perf_smoke_output` 后执行 `python tools/perf_smoke.py` -> `compare=0.084s`，相对 baseline `0.108s` 在 `20%` 容差内通过
  - 结论：这是对 THS 指数列候选回退边界的一次低风险收口；没有增加系统复杂度，却把 volume 回退候选入口固定下来了

- 2026-04-05 Batch EO completed
  - `data/local_source.py` 已把本地行情文件候选路径构造收口到 `_local_price_path_candidates()`，避免 `_resolve_local_price_path()` 继续内联维护“`prices/<symbol>.csv` -> 根目录 -> 下划线别名”的固定优先级
  - `tests/test_local_source.py` 已补守卫：helper 会稳定返回四段候选路径顺序，保持 `prices` 目录优先于根目录、原始文件名优先于下划线别名
  - 本轮没有改变本地行情文件解析语义、没有新增文件系统抽象层，也没有修改实际命中的优先级规则；只是把已有候选路径拼装逻辑收口成单点 helper 并补了显式测试
  - 本轮 targeted regression：`python -m pytest tests/test_local_source.py -q` -> `9 passed`；`python -m pytest tests/test_read_daily_aliases.py -q` -> `22 passed`
  - 文档守卫：`python -m pytest tests/test_documentation_contracts.py -q` -> `3 passed`
  - 必跑验证：在设置 `OFFLINE_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\offline_smoke_tmp` 后执行 `python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`
  - 性能 smoke：在设置 `PERF_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\perf_smoke_tmp`、`PERF_SMOKE_OUTPUT_ROOT=C:\Users\11705\.codex\memories\perf_smoke_output` 后执行 `python tools/perf_smoke.py` -> `compare=0.074s`，相对 baseline `0.108s` 在 `20%` 容差内通过
  - 结论：这是对本地行情文件候选路径边界的一次低风险收口；没有增加系统复杂度，却把路径优先级入口固定下来了

- 2026-04-05 Batch EP completed
  - `backtest/engine_batch.py` 已在 `run_backtest_all_stocks()` 中复用 `_backtest_stock_code_list()`，避免主调度路径继续内联维护 `universe_df["stock_code"].astype(str).tolist()` 这一段 DataFrame -> 股票列表转换
  - `tests/test_batch_session_cache.py` 已补守卫：当上下文未预置 `stock_code_list` 时，主流程会稳定调用共享 helper，并按 helper 输出顺序驱动批量回测
  - 本轮没有改变股票池来源、没有修改过滤规则、没有新增新的调度抽象；只是把已存在的“股票池 DataFrame 转代码列表”边界复用到主流程
  - 本轮 targeted regression：`python -m pytest tests/test_batch_session_cache.py -q` -> `33 passed`；`python -m pytest tests/test_engine_batch_support.py -q` -> `20 passed`
  - 文档守卫：`python -m pytest tests/test_documentation_contracts.py -q` -> `3 passed`
  - 必跑验证：在设置 `OFFLINE_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\offline_smoke_tmp` 后执行 `python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`
  - 性能 smoke：在设置 `PERF_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\perf_smoke_tmp`、`PERF_SMOKE_OUTPUT_ROOT=C:\Users\11705\.codex\memories\perf_smoke_output` 后执行 `python tools/perf_smoke.py` -> `compare=0.079s`，相对 baseline `0.108s` 在 `20%` 容差内通过
  - 结论：这是对批量回测股票代码列表边界的一次低风险收口；没有增加系统复杂度，却减少了主流程与 support helper 之间的重复转换逻辑

- 2026-04-05 Batch EQ completed
  - `data/local_source.py` 已把本地行情请求列的大小写无关去重收口到 `_dedupe_local_requested_columns()`，避免 `_normalize_local_requested_columns()` 继续内联维护“保留首个出现列名”的稳定去重规则
  - `tests/test_local_source.py` 已补守卫：helper 会稳定按首个出现顺序保留 `trade_date/close/Volume`，同时折叠后续大小写重复列
  - 本轮没有改变本地 CSV 列别名归一化、没有改动 `trade_date` 自动补列规则、没有新增跨模块依赖；只是把已有的去重边界固定成单点 helper
  - 本轮 targeted regression：`python -m pytest tests/test_local_source.py -q` -> `10 passed`；`python -m pytest tests/test_read_daily_aliases.py -q` -> `22 passed`
  - 文档守卫：`python -m pytest tests/test_documentation_contracts.py -q` -> `3 passed`
  - 必跑验证：在设置 `OFFLINE_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\offline_smoke_tmp` 后执行 `python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`
  - 性能 smoke：在设置 `PERF_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\perf_smoke_tmp`、`PERF_SMOKE_OUTPUT_ROOT=C:\Users\11705\.codex\memories\perf_smoke_output` 后执行 `python tools/perf_smoke.py` -> `compare=0.082s`，相对 baseline `0.108s` 在 `20%` 容差内通过
  - 结论：这是对本地列请求去重边界的一次低风险收口；没有增加系统复杂度，却把首个列名保留规则固定下来了

- 2026-04-05 Batch ER completed
  - `backtest/engine_batch.py` 已把批量回测中的预热不足诊断收口到 `_unique_warmup_shortfalls()`，避免主流程继续分两段扫描 `all_results/skip_items` 并内联维护“按 `stock_code` 去重、空代码保持独立项”的规则
  - `tests/test_batch_session_cache.py` 已补守卫：helper 会稳定让同一 `stock_code` 使用最后一次预热信息，同时保留空 `stock_code` 项的独立记录
  - 本轮没有改变预热阈值判断、没有修改日志排序规则、没有新增新的诊断层；只是把现有 warmup 诊断去重边界提炼成单点 helper
  - 本轮 targeted regression：`python -m pytest tests/test_batch_session_cache.py -q` -> `34 passed`
  - 文档守卫：`python -m pytest tests/test_documentation_contracts.py -q` -> `3 passed`
  - 必跑验证：在设置 `OFFLINE_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\offline_smoke_tmp` 后执行 `python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`
  - 性能 smoke：在设置 `PERF_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\perf_smoke_tmp`、`PERF_SMOKE_OUTPUT_ROOT=C:\Users\11705\.codex\memories\perf_smoke_output` 后执行 `python tools/perf_smoke.py` -> `compare=0.071s`，相对 baseline `0.108s` 在 `20%` 容差内通过
  - 结论：这是对 warmup 诊断汇总边界的一次低风险收口；没有增加系统复杂度，却把去重规则固定下来了

- 2026-04-05 Batch ES completed
  - `backtest/engine_one_stock_data.py` 已把映射型 `price_cache` 的窗口裁剪收口到 `_slice_mapping_price_cache_frame()`，避免 `_read_price_df()` 继续内联维护“校验 `trade_date`、按 `YYYYMMDD` 边界做闭区间过滤并重置索引”的规则
  - `tests/test_batch_session_cache.py` 已补守卫：helper 会稳定按起止日期闭区间过滤字符串 `trade_date`，并在返回结果上重置为 `RangeIndex`
  - 本轮没有改变共享缓存 `slice_df` 路径、没有修改缺失缓存报错语义、没有增加新的缓存抽象；只是把映射缓存窗口切片边界提炼成单点 helper
  - 本轮 targeted regression：`python -m pytest tests/test_batch_session_cache.py -q` -> `35 passed`；`python -m pytest tests/test_engine_one_stock_data_contract.py -q` -> `11 passed`
  - 文档守卫：`python -m pytest tests/test_documentation_contracts.py -q` -> `3 passed`
  - 必跑验证：在设置 `OFFLINE_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\offline_smoke_tmp` 后执行 `python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`
  - 性能 smoke：在设置 `PERF_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\perf_smoke_tmp`、`PERF_SMOKE_OUTPUT_ROOT=C:\Users\11705\.codex\memories\perf_smoke_output` 后执行 `python tools/perf_smoke.py` -> `compare=0.067s`，相对 baseline `0.108s` 在 `20%` 容差内通过
  - 结论：这是对映射型价格缓存切片边界的一次低风险收口；没有增加系统复杂度，却把窗口过滤规则固定下来了

- 2026-04-05 Batch ET completed
  - `backtest/engine_one_stock_data.py` 已把 `price_cache` 读取分支收口到 `_read_cached_price_frame()`，避免 `_read_price_df()` 继续内联维护“标准化 cache key、区分 `slice_df`/mapping、校验 `trade_date` 并保持 reset_index`”这一组缓存读取边界
  - `tests/test_batch_session_cache.py` 已补守卫：helper 会稳定把带空白的 `stock_code` 规整后传给 `slice_df()`，并在返回结果上保持 `RangeIndex`
  - 本轮没有改变缓存缺失时的 MySQL 回退逻辑、没有修改 `price_cache` 空结果报错语义、没有新增新的缓存层；只是把已有缓存读取分支提炼成单点 helper
  - 本轮 targeted regression：`python -m pytest tests/test_batch_session_cache.py -q` -> `36 passed`；`python -m pytest tests/test_engine_one_stock_data_contract.py -q` -> `11 passed`
  - 文档守卫：`python -m pytest tests/test_documentation_contracts.py -q` -> `3 passed`
  - 必跑验证：在设置 `OFFLINE_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\offline_smoke_tmp` 后执行 `python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`
  - 性能 smoke：在设置 `PERF_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\perf_smoke_tmp`、`PERF_SMOKE_OUTPUT_ROOT=C:\Users\11705\.codex\memories\perf_smoke_output` 后执行 `python tools/perf_smoke.py` -> `compare=0.068s`，相对 baseline `0.108s` 在 `20%` 容差内通过
  - 结论：这是对价格缓存读取边界的一次低风险收口；没有增加系统复杂度，却把缓存入口规则固定下来了

- 2026-04-05 Batch EU completed
  - `backtest/engine_one_stock_data.py` 已把 `YYYYMMDD -> normalize()` 的交易日解析收口到 `_parse_trade_day_yyyymmdd()`，避免 `_resolve_trade_window()` 与 `_slice_mapping_price_cache_frame()` 继续分别内联维护相同的日期解析规则
  - `tests/test_engine_one_stock_data_contract.py` 已补守卫：helper 会稳定把 `20240102` 解析成 `2024-01-02 00:00:00`
  - 本轮没有改变 offset 窗口扩展逻辑、没有修改缓存切片边界、没有新增跨模块日期工具；只是把已有的交易日解析边界固定成单点 helper
  - 本轮 targeted regression：`python -m pytest tests/test_batch_session_cache.py -q` -> `36 passed`；`python -m pytest tests/test_engine_one_stock_data_contract.py -q` -> `12 passed`
  - 文档守卫：`python -m pytest tests/test_documentation_contracts.py -q` -> `3 passed`
  - 必跑验证：在设置 `OFFLINE_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\offline_smoke_tmp` 后执行 `python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`
  - 性能 smoke：在设置 `PERF_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\perf_smoke_tmp`、`PERF_SMOKE_OUTPUT_ROOT=C:\Users\11705\.codex\memories\perf_smoke_output` 后执行 `python tools/perf_smoke.py` -> `compare=0.111s`，相对 baseline `0.108s` 在 `20%` 容差内通过
  - 结论：这是对交易日解析边界的一次低风险收口；没有增加系统复杂度，却把 `YYYYMMDD` 解析入口固定下来了

- 2026-04-05 Batch EV completed
  - `backtest/engine_one_stock_data.py` 已把运行期 `trade_date` 序列规整收口到 `_coerce_runtime_trade_dates()`，避免 `_check_trade_calendar()`、`_collect_warmup_shortfall()` 与 `_slice_mapping_price_cache_frame()` 继续分别内联维护“datetime 直接保留，字符串按 `to_datetime(...).normalize()` 解析”的同一规则
  - `tests/test_engine_one_stock_data_contract.py` 已补守卫：helper 会稳定保留已有 datetime 序列，同时把字符串日期规整到归一化日频时间戳
  - 本轮没有改变交易日历告警阈值、没有修改 warmup 统计逻辑、没有改变缓存切片语义；只是把既有 `trade_date` 规整边界提炼成单点 helper
  - 本轮 targeted regression：`python -m pytest tests/test_batch_session_cache.py -q` -> `36 passed`；`python -m pytest tests/test_engine_one_stock_data_contract.py -q` -> `13 passed`
  - 文档守卫：`python -m pytest tests/test_documentation_contracts.py -q` -> `3 passed`
  - 必跑验证：在设置 `OFFLINE_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\offline_smoke_tmp` 后执行 `python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`
  - 性能 smoke：在设置 `PERF_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\perf_smoke_tmp`、`PERF_SMOKE_OUTPUT_ROOT=C:\Users\11705\.codex\memories\perf_smoke_output` 后执行 `python tools/perf_smoke.py` -> `compare=0.095s`，相对 baseline `0.108s` 在 `20%` 容差内通过
  - 结论：这是对运行期 `trade_date` 规整边界的一次低风险收口；没有增加系统复杂度，却把解析入口固定下来了

- 2026-04-05 Batch EW completed
  - `backtest/engine_batch_support.py` 已把行业表按股票池过滤的边界收口到 `_filter_stock_industry_frame_by_codes()`，避免 `_build_stock_industry_map_from_df()` 继续内联维护“标准化 `stock_code_list` 后再按 `isin` 过滤”的规则
  - `tests/test_engine_batch_support.py` 已补守卫：helper 会稳定规整带空白和空值的股票代码，同时保持原始行业表顺序不变
  - 本轮没有改变行业映射去重逻辑、没有修改股票池来源、没有新增新的 universe 抽象；只是把行业表过滤边界提炼成单点 helper
  - 本轮 targeted regression：`python -m pytest tests/test_engine_batch_support.py -q` -> `21 passed`；`python -m pytest tests/test_batch_session_cache.py -q` -> `36 passed`
  - 文档守卫：`python -m pytest tests/test_documentation_contracts.py -q` -> `3 passed`
  - 必跑验证：在设置 `OFFLINE_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\offline_smoke_tmp` 后执行 `python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`
  - 性能 smoke：在设置 `PERF_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\perf_smoke_tmp`、`PERF_SMOKE_OUTPUT_ROOT=C:\Users\11705\.codex\memories\perf_smoke_output` 后执行 `python tools/perf_smoke.py` -> `compare=0.073s`，相对 baseline `0.108s` 在 `20%` 容差内通过
  - 结论：这是对行业表过滤边界的一次低风险收口；没有增加系统复杂度，却把代码过滤入口固定下来了

- 2026-04-05 Batch EX completed
  - `data/local_source.py` 已把本地行情日期窗口过滤收口到 `_filter_local_trade_date_window()`，避免 `_read_local_daily()` 在字符串日期与通用日期两条分支里继续分别内联维护相同的起止日期闭区间过滤逻辑
  - `tests/test_local_source.py` 已补守卫：helper 会稳定按闭区间保留命中行，并保持 `DataFrame` 与 `trade_dates` 的索引对齐
  - 本轮没有改变 `YYYYMMDD` 快路径筛选语义、没有修改本地 CSV 解析规则、没有新增新的日期层；只是把已有窗口过滤边界提炼成单点 helper
  - 本轮 targeted regression：`python -m pytest tests/test_local_source.py -q` -> `11 passed`；`python -m pytest tests/test_read_daily_aliases.py -q` -> `22 passed`
  - 文档守卫：`python -m pytest tests/test_documentation_contracts.py -q` -> `3 passed`
  - 必跑验证：在设置 `OFFLINE_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\offline_smoke_tmp` 后执行 `python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`
  - 性能 smoke：在设置 `PERF_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\perf_smoke_tmp`、`PERF_SMOKE_OUTPUT_ROOT=C:\Users\11705\.codex\memories\perf_smoke_output` 后执行 `python tools/perf_smoke.py` -> `compare=0.073s`，相对 baseline `0.108s` 在 `20%` 容差内通过
  - 结论：这是对本地行情日期窗口边界的一次低风险收口；没有增加系统复杂度，却把过滤入口固定下来了

- 2026-04-05 Batch EY completed
  - `data/universe_utils.py` 已在 `get_all_stocks()` 的 Tushare 路径复用 `_promote_local_stock_basic_aliases()`，避免远端 `stock_basic` 输出继续单独内联维护 `ts_code/name -> stock_code/stock_name` 的列名收口规则
  - `tests/test_stock_basic_local.py` 已补守卫：在不走本地 CSV 时，fake Tushare `stock_basic` 返回的 `ts_code/name` 会稳定收口为 `stock_code/stock_name`，且 token 仍按原样传递给 `pro_api()`
  - 本轮没有改变本地 `stock_basic.csv` 校验规则、没有修改 Tushare 请求字段、没有新增新的 stock_basic 抽象；只是把已有 alias 收口规则复用到远端读取路径
  - 本轮 targeted regression：`python -m pytest tests/test_stock_basic_local.py -q` -> `4 passed`；`python -m pytest tests/test_engine_batch_support.py -q` -> `21 passed`
  - 文档守卫：`python -m pytest tests/test_documentation_contracts.py -q` -> `3 passed`
  - 必跑验证：在设置 `OFFLINE_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\offline_smoke_tmp` 后执行 `python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`
  - 性能 smoke：在设置 `PERF_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\perf_smoke_tmp`、`PERF_SMOKE_OUTPUT_ROOT=C:\Users\11705\.codex\memories\perf_smoke_output` 后执行 `python tools/perf_smoke.py` -> `compare=0.075s`，相对 baseline `0.108s` 在 `20%` 容差内通过
  - 结论：这是对 stock_basic 列名收口边界的一次低风险复用；没有增加系统复杂度，却把远端与本地的输出规则重新对齐了

- 2026-04-05 Batch EZ completed
  - `data/universe_utils.py` 已把 `trade_date` 列驱动的时间窗口筛选收口到 `_select_time_from_trade_date_column()`，避免 `select_time()` 继续内联维护“复制 DataFrame、解析 `trade_date`、构造闭区间 mask、保留原列结构”的整段逻辑
  - `tests/test_select_time_contract.py` 已补守卫：helper 会稳定对 `yy/mm/dd` 字符串日期做解析，并按闭区间 `[start, end]` 过滤结果
  - 本轮没有改变 DatetimeIndex 路径、没有修改边界日期解析规则、没有新增新的时间筛选抽象；只是把 `trade_date` 列路径提炼成单点 helper
  - 本轮 targeted regression：`python -m pytest tests/test_select_time_contract.py -q` -> `5 passed`；`python -m pytest tests/test_stock_basic_local.py -q` -> `4 passed`
  - 文档守卫：`python -m pytest tests/test_documentation_contracts.py -q` -> `3 passed`
  - 必跑验证：在设置 `OFFLINE_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\offline_smoke_tmp` 后执行 `python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`
  - 性能 smoke：在设置 `PERF_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\perf_smoke_tmp`、`PERF_SMOKE_OUTPUT_ROOT=C:\Users\11705\.codex\memories\perf_smoke_output` 后执行 `python tools/perf_smoke.py` -> `compare=0.074s`，相对 baseline `0.108s` 在 `20%` 容差内通过
  - 结论：这是对 `select_time()` 的列筛选边界的一次低风险收口；没有增加系统复杂度，却把 `trade_date` 列路径固定下来了

- 2026-04-05 Batch FA completed
  - `data/universe_utils.py` 已把 DatetimeIndex 驱动的时间窗口筛选收口到 `_select_time_from_datetime_index()`，避免 `select_time()` 继续内联维护“检查 `NaT` 并按闭区间过滤索引”的剩余分支
  - `tests/test_select_time_contract.py` 已补守卫：helper 会稳定按闭区间 `[start, end]` 过滤 DatetimeIndex 数据
  - 本轮没有改变 `trade_date` 列路径、没有修改边界日期解析规则、没有新增新的时间筛选层；只是把 DatetimeIndex 路径提炼成单点 helper
  - 本轮 targeted regression：`python -m pytest tests/test_select_time_contract.py -q` -> `6 passed`；`python -m pytest tests/test_stock_basic_local.py -q` -> `4 passed`
  - 文档守卫：`python -m pytest tests/test_documentation_contracts.py -q` -> `3 passed`
  - 必跑验证：在设置 `OFFLINE_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\offline_smoke_tmp` 后执行 `python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`
  - 性能 smoke：在设置 `PERF_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\perf_smoke_tmp`、`PERF_SMOKE_OUTPUT_ROOT=C:\Users\11705\.codex\memories\perf_smoke_output` 后执行 `python tools/perf_smoke.py` -> `compare=0.091s`，相对 baseline `0.108s` 在 `20%` 容差内通过
  - 结论：这是对 `select_time()` 的 DatetimeIndex 路径的一次低风险收口；没有增加系统复杂度，却把索引过滤入口固定下来了

- 2026-04-05 Batch FB completed
  - `data/market_data.py` 已把字符串起止日期解析与 SQL `WHERE` 片段构造收口到 `_build_trade_date_query_window()`，避免 `read_daily_from_mysql()` 与 `read_thsindex_daily_from_mysql()` 继续分别内联维护“解析 `start_date/end_date` 后再构造 `trade_date` 查询条件”的同一边界
  - `tests/test_read_daily_aliases.py` 已补守卫：helper 会稳定兼容 `YYYY-MM-DD` 与 `YYYYMMDD` 两种输入，并产出一致的 `start_date/end_excl` 查询参数
  - 本轮没有改变 SQL 条件语义、没有修改 `trade_date` 的闭开区间规则、没有新增新的查询层；只是把既有时间窗解析边界提炼成单点 helper
  - 本轮 targeted regression：`python -m pytest tests/test_read_daily_aliases.py -q` -> `23 passed`；`python -m pytest tests/test_read_thsindex_fallback.py -q` -> `7 passed`
  - 文档守卫：`python -m pytest tests/test_documentation_contracts.py -q` -> `3 passed`
  - 必跑验证：在设置 `OFFLINE_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\offline_smoke_tmp` 后执行 `python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`
  - 性能 smoke：在设置 `PERF_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\perf_smoke_tmp`、`PERF_SMOKE_OUTPUT_ROOT=C:\Users\11705\.codex\memories\perf_smoke_output` 后执行 `python tools/perf_smoke.py` -> `compare=0.063s`，相对 baseline `0.108s` 在 `20%` 容差内通过
  - 结论：这是对行情 SQL 时间窗入口的一次低风险收口；没有增加系统复杂度，却把查询参数构造入口固定下来了

- 2026-04-05 Batch FC completed
  - `data/universe_utils.py` 已把 `stock_basic` 别名收口前的列名字符串化与 alias 提升收口到 `_finalize_stock_basic_aliases()`，避免本地 CSV 与 Tushare 两条路径继续分别维护“`columns.astype(str)` + alias promotion”的同一小段逻辑
  - `tests/test_stock_basic_local.py` 已补守卫：helper 会先把非字符串列名规范成字符串，再稳定把 `ts_code/name` 收口成 `stock_code/stock_name`
  - 本轮没有改变 `stock_basic` 缺列校验规则、没有修改 Tushare 字段列表、没有新增新的 stock_basic 管理层；只是把已有 alias 前处理边界提炼成单点 helper
  - 本轮 targeted regression：`python -m pytest tests/test_stock_basic_local.py -q` -> `5 passed`；`python -m pytest tests/test_select_time_contract.py -q` -> `6 passed`
  - 文档守卫：`python -m pytest tests/test_documentation_contracts.py -q` -> `3 passed`
  - 必跑验证：在设置 `OFFLINE_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\offline_smoke_tmp` 后执行 `python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`
  - 性能 smoke：在设置 `PERF_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\perf_smoke_tmp`、`PERF_SMOKE_OUTPUT_ROOT=C:\Users\11705\.codex\memories\perf_smoke_output` 后执行 `python tools/perf_smoke.py` -> `compare=0.074s`，相对 baseline `0.108s` 在 `20%` 容差内通过
  - 结论：这是对 `stock_basic` 别名前处理入口的一次低风险收口；没有增加系统复杂度，却把本地与远端的列规范化入口固定下来了

- 2026-04-05 Batch FD completed
  - `data/market_data.py` 已把 MySQL 空结果守卫收口到 `_ensure_nonempty_mysql_result()`，避免 `read_daily_from_mysql()` 与 `read_thsindex_daily_from_mysql()` 继续分别内联维护“空 DataFrame -> 组装上下文齐全的 `PriceDataError`”这一段逻辑
  - `tests/test_read_daily_aliases.py` 已补守卫：helper 在非空 DataFrame 时会原样返回，在空结果时会稳定保留 `db/table/code_label/start_date/end_date` 上下文
  - 本轮没有改变空结果报错语义、没有修改查询执行顺序、没有新增新的 MySQL 封装层；只是把已有空结果边界提炼成单点 helper
  - 本轮 targeted regression：`python -m pytest tests/test_read_daily_aliases.py -q` -> `24 passed`；`python -m pytest tests/test_read_thsindex_fallback.py -q` -> `7 passed`
  - 文档守卫：`python -m pytest tests/test_documentation_contracts.py -q` -> `3 passed`
  - 必跑验证：在设置 `OFFLINE_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\offline_smoke_tmp` 后执行 `python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`
  - 性能 smoke：在设置 `PERF_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\perf_smoke_tmp`、`PERF_SMOKE_OUTPUT_ROOT=C:\Users\11705\.codex\memories\perf_smoke_output` 后执行 `python tools/perf_smoke.py` -> `compare=0.082s`，相对 baseline `0.108s` 在 `20%` 容差内通过
  - 结论：这是对 MySQL 空结果边界的一次低风险收口；没有增加系统复杂度，却把报错入口固定下来了

- 2026-04-05 Batch FE completed
  - `data/market_data.py` 已把 THS 指数 MySQL 候选探测收口到 `_probe_ths_index_mysql_candidates()`，避免 `read_thsindex_daily_from_mysql()` 继续内联维护“主表/下划线别名表切换、列候选回退、缺表/缺列错误优先级”的整段探测逻辑
  - `tests/test_read_thsindex_fallback.py` 已补守卫：当主表 `883300.TI` 不存在时，读取会稳定回退到下划线别名表 `883300_TI`，并继续保持 `vol -> volume` 的既有收口结果
  - 本轮没有改变 THS 指数查询顺序、没有修改 `volume -> vol -> 删除成交量列` 的列回退规则、没有新增新的 MySQL 抽象层；只是把既有候选探测边界提炼成单点 helper
  - 本轮 targeted regression：`python -m pytest tests/test_read_thsindex_fallback.py -q` -> `8 passed`；`python -m pytest tests/test_read_daily_aliases.py -q` -> `24 passed`
  - 文档守卫：`python -m pytest tests/test_documentation_contracts.py -q` -> `3 passed`
  - 必跑验证：在设置 `OFFLINE_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\offline_smoke_tmp` 后执行 `python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`
  - 性能 smoke：在设置 `PERF_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\perf_smoke_tmp`、`PERF_SMOKE_OUTPUT_ROOT=C:\Users\11705\.codex\memories\perf_smoke_output` 后执行 `python tools/perf_smoke.py` -> `compare=0.065s`，相对 baseline `0.108s` 在 `20%` 容差内通过
  - 结论：这是对 THS 指数 MySQL 候选探测边界的一次低风险收口；没有增加系统复杂度，却把表/列回退入口固定下来了

- 2026-04-05 Batch FG completed
  - `data/market_data.py` 已把 OHLCV MySQL 列候选探测收口到 `_probe_ohlcv_mysql_candidates()`，避免 `read_ohlcv_from_mysql()` 继续内联维护“依次探测 `stock_name/volume/vol` 候选、保留最后一个缺列错误、最终回退报错”的整段逻辑
  - `tests/test_read_ohlcv_fallback.py` 已补守卫：当四组 OHLCV 列候选全部缺失时，读取会稳定重抛最后一条缺列 `DataValidationError`，并保持原有候选探测顺序不变
  - 本轮没有改变 OHLCV 列探测顺序、没有修改本地优先逻辑、没有新增新的行情读取层；只是把既有列候选探测边界提炼成单点 helper
  - 本轮 targeted regression：`python -m pytest tests/test_read_ohlcv_fallback.py -q` -> `7 passed`；`python -m pytest tests/test_read_thsindex_fallback.py -q` -> `8 passed`；`python -m pytest tests/test_read_daily_aliases.py -q` -> `24 passed`
  - 文档守卫：`python -m pytest tests/test_documentation_contracts.py -q` -> `3 passed`
  - 必跑验证：在设置 `OFFLINE_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\offline_smoke_tmp` 后执行 `python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`
  - 性能 smoke：在设置 `PERF_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\perf_smoke_tmp`、`PERF_SMOKE_OUTPUT_ROOT=C:\Users\11705\.codex\memories\perf_smoke_output` 后执行 `python tools/perf_smoke.py` -> `compare=0.062s`，相对 baseline `0.108s` 在 `20%` 容差内通过
  - 结论：这是对 OHLCV MySQL 列探测边界的一次低风险收口；没有增加系统复杂度，却把缺列回退入口固定下来了

- 2026-04-05 Batch FH completed
  - `data/universe_utils.py` 已把 Tushare `stock_basic` 远端读取收口到 `_read_tushare_stock_basic()`，避免 `get_all_stocks()` 继续内联维护“导入 tushare、按 token 选择 `pro_api()`、请求 `stock_basic`、debug 打印、别名收口”的整段远端路径
  - `tests/test_stock_basic_local.py` 已补守卫：当 `cfg.tushare.token` 为空时，远端读取会稳定调用无参 `ts.pro_api()`，同时继续把 `ts_code/name` 收口为 `stock_code/stock_name`
  - 本轮没有改变本地 `stock_basic.csv` 优先级、没有修改 Tushare 请求字段、没有新增新的股票池抽象层；只是把既有远端读取边界提炼成单点 helper
  - 本轮 targeted regression：`python -m pytest tests/test_stock_basic_local.py -q` -> `6 passed`；`python -m pytest tests/test_engine_batch_support.py -q` -> `21 passed`；`python -m pytest tests/test_select_time_contract.py -q` -> `6 passed`
  - 文档守卫：`python -m pytest tests/test_documentation_contracts.py -q` -> `3 passed`
  - 必跑验证：在设置 `OFFLINE_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\offline_smoke_tmp` 后执行 `python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`
  - 性能 smoke：在设置 `PERF_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\perf_smoke_tmp`、`PERF_SMOKE_OUTPUT_ROOT=C:\Users\11705\.codex\memories\perf_smoke_output` 后执行 `python tools/perf_smoke.py` -> `compare=0.073s`，相对 baseline `0.108s` 在 `20%` 容差内通过
  - 结论：这是对 `stock_basic` 远端读取入口的一次低风险收口；没有增加系统复杂度，却把 token 选择与远端别名收口边界固定下来了

- 2026-04-05 Batch FI completed
  - `data/universe_utils.py` 已把本地 `stock_basic.csv` 读取收口到 `_read_local_stock_basic()`，避免 `get_all_stocks()` 继续内联维护“拼接本地路径、检查文件存在、读取 CSV、做列名校验”的整段本地路径
  - `tests/test_stock_basic_local.py` 已补守卫：当本地目录存在但缺少 `stock_basic.csv` 时，读取会稳定抛出带具体文件路径的 `DataSourceError`
  - 本轮没有改变本地优先级、没有修改 `stock_basic.csv` 列校验规则、没有新增新的股票池管理层；只是把既有本地读取边界提炼成单点 helper
  - 本轮 targeted regression：`python -m pytest tests/test_stock_basic_local.py -q` -> `7 passed`；`python -m pytest tests/test_engine_batch_support.py -q` -> `21 passed`；`python -m pytest tests/test_select_time_contract.py -q` -> `6 passed`
  - 文档守卫：`python -m pytest tests/test_documentation_contracts.py -q` -> `3 passed`
  - 必跑验证：在设置 `OFFLINE_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\offline_smoke_tmp` 后执行 `python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`
  - 性能 smoke：在设置 `PERF_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\perf_smoke_tmp`、`PERF_SMOKE_OUTPUT_ROOT=C:\Users\11705\.codex\memories\perf_smoke_output` 后执行 `python tools/perf_smoke.py` -> `compare=0.063s`，相对 baseline `0.108s` 在 `20%` 容差内通过
  - 结论：这是对 `stock_basic` 本地读取入口的一次低风险收口；没有增加系统复杂度，却把本地文件存在性守卫固定下来了

- 2026-04-05 Batch FJ completed
  - `data/market_data.py` 已把 THS 成分表存在性检查收口到 `_ensure_thsindex_member_mysql_table_exists()`，避免 `read_thsindex_member_from_mysql()` 继续内联维护“连库、查询 `information_schema.tables`、按映射表名抛出 `TableNotFoundError`”的整段守卫逻辑
  - `tests/test_thsindex_member_contract.py` 已补守卫：当映射后的成分表不存在时，流程会在存在性检查阶段直接失败，不再继续调用 `pd.read_sql()` 读取数据表
  - 本轮没有改变 THS 成分表名映射规则、没有修改存在性查询 SQL、没有新增新的 MySQL 访问层；只是把既有存在性守卫边界提炼成单点 helper
  - 本轮 targeted regression：`python -m pytest tests/test_thsindex_member_contract.py -q` -> `4 passed`；`python -m pytest tests/test_read_thsindex_fallback.py -q` -> `8 passed`；`python -m pytest tests/test_read_daily_aliases.py -q` -> `24 passed`
  - 文档守卫：`python -m pytest tests/test_documentation_contracts.py -q` -> `3 passed`
  - 必跑验证：在设置 `OFFLINE_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\offline_smoke_tmp` 后执行 `python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`
  - 性能 smoke：在设置 `PERF_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\perf_smoke_tmp`、`PERF_SMOKE_OUTPUT_ROOT=C:\Users\11705\.codex\memories\perf_smoke_output` 后执行 `python tools/perf_smoke.py` -> `compare=0.073s`，相对 baseline `0.108s` 在 `20%` 容差内通过
  - 结论：这是对 THS 成分表存在性守卫的一次低风险收口；没有增加系统复杂度，却把缺表失败边界固定下来了

- 2026-04-05 Batch FK completed
  - `data/universe_utils.py` 已把 `select_time()` 的时间窗解析与顺序校验收口到 `_resolve_select_time_window()`，避免主函数继续内联维护“解析 `start_time/end_time` 并校验 `start <= end`”的边界
  - `tests/test_select_time_contract.py` 已补守卫：helper 会稳定兼容 `YYYYMMDD` 与 ISO 日期混用输入，并在起止倒置时直接抛出 `DataValidationError`
  - 本轮没有改变 `trade_date` 列筛选逻辑、没有修改 DatetimeIndex 路径、没有新增新的时间筛选层；只是把既有时间窗入口提炼成单点 helper
  - 本轮 targeted regression：`python -m pytest tests/test_select_time_contract.py -q` -> `7 passed`；`python -m pytest tests/test_stock_basic_local.py -q` -> `7 passed`
  - 文档守卫：`python -m pytest tests/test_documentation_contracts.py -q` -> `3 passed`
  - 必跑验证：在设置 `OFFLINE_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\offline_smoke_tmp` 后执行 `python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`
  - 性能 smoke：在设置 `PERF_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\perf_smoke_tmp`、`PERF_SMOKE_OUTPUT_ROOT=C:\Users\11705\.codex\memories\perf_smoke_output` 后执行 `python tools/perf_smoke.py` -> `compare=0.079s`，相对 baseline `0.108s` 在 `20%` 容差内通过
  - 结论：这是对 `select_time()` 时间窗入口的一次低风险收口；没有增加系统复杂度，却把日期窗口解析边界固定下来了

- 2026-04-05 Batch FL completed
  - `backtest/engine_batch_support.py` 已把 price cache 缺口文案收口到 `_format_missing_price_cache_coverage_message()`，避免 `_thread_backend_coverage_message()` 继续内联维护“空缺失列表直接返回、sample 截断前 5 个代码、拼装固定告警文案”的边界
  - `tests/test_engine_batch_support.py` 已补守卫：helper 会在无缺失代码时返回 `None`，并在缺失超过 5 支时稳定只截取前 5 个样本代码
  - 本轮没有改变 backend 降级规则、没有修改缺失代码排序逻辑、没有新增新的并发策略层；只是把既有告警格式化边界提炼成单点 helper
  - 本轮 targeted regression：`python -m pytest tests/test_engine_batch_support.py -q` -> `22 passed`；`python -m pytest tests/test_stock_basic_local.py -q` -> `7 passed`
  - 文档守卫：`python -m pytest tests/test_documentation_contracts.py -q` -> `3 passed`
  - 必跑验证：在设置 `OFFLINE_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\offline_smoke_tmp` 后执行 `python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`
  - 性能 smoke：在设置 `PERF_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\perf_smoke_tmp`、`PERF_SMOKE_OUTPUT_ROOT=C:\Users\11705\.codex\memories\perf_smoke_output` 后执行 `python tools/perf_smoke.py` -> `compare=0.085s`，相对 baseline `0.108s` 在 `20%` 容差内通过
  - 结论：这是对 threading 覆盖告警文案的一次低风险收口；没有增加系统复杂度，却把缺口提示边界固定下来了

- 2026-04-05 Batch FM completed
  - `data/market_data.py` 已把批量预加载中的单票读取/缺失跳过边界收口到 `_read_preload_ohlcv_frame()`，避免 `preload_ohlcv_frames()` 继续内联维护“调用 `read_ohlcv_from_mysql()`、按 `allow_missing` 决定跳过还是重抛”的逻辑
  - `tests/test_preload_ohlcv_frames.py` 已补守卫：helper 会在 `allow_missing=True` 且读到 `PriceDataError` 时返回 `None`，并在 `allow_missing=False` 且缺文件时继续重抛 `FileNotFoundError`
  - 本轮没有改变去重后的股票遍历顺序、没有修改 `allow_missing` 默认值、没有新增新的批量预加载层；只是把既有缺失处理边界提炼成单点 helper
  - 本轮 targeted regression：`python -m pytest tests/test_preload_ohlcv_frames.py -q` -> `4 passed`；`python -m pytest tests/test_read_ohlcv_fallback.py -q` -> `7 passed`
  - 文档守卫：`python -m pytest tests/test_documentation_contracts.py -q` -> `3 passed`
  - 必跑验证：在设置 `OFFLINE_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\offline_smoke_tmp` 后执行 `python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`
  - 性能 smoke：在设置 `PERF_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\perf_smoke_tmp`、`PERF_SMOKE_OUTPUT_ROOT=C:\Users\11705\.codex\memories\perf_smoke_output` 后执行 `python tools/perf_smoke.py` -> `compare=0.082s`，相对 baseline `0.108s` 在 `20%` 容差内通过
  - 结论：这是对批量预加载缺失处理入口的一次低风险收口；没有增加系统复杂度，却把跳过/重抛边界固定下来了

- 2026-04-05 Batch FN completed
  - `data/market_data.py` 已把 MySQL 行情结果的“非空守卫 + trade_date 归一化”收口到 `_finalize_nonempty_mysql_trade_date_frame()`，避免 `read_daily_from_mysql()` 与 `read_thsindex_daily_from_mysql()` 继续分别内联维护同一段收尾边界
  - `tests/test_read_daily_aliases.py` 已补守卫：helper 会在非空结果上稳定按 `trade_date` 升序重排并重置索引，也会在空结果时继续保留完整上下文抛出 `PriceDataError`
  - 本轮没有改变日线/THS 指数查询顺序、没有修改空结果报错语义、没有新增新的 MySQL 访问层；只是把既有结果收尾边界提炼成单点 helper
  - 本轮 targeted regression：`python -m pytest tests/test_read_daily_aliases.py -q` -> `25 passed`；`python -m pytest tests/test_read_thsindex_fallback.py -q` -> `8 passed`
  - 文档守卫：`python -m pytest tests/test_documentation_contracts.py -q` -> `3 passed`
  - 必跑验证：在设置 `OFFLINE_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\offline_smoke_tmp` 后执行 `python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`
  - 性能 smoke：在设置 `PERF_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\perf_smoke_tmp`、`PERF_SMOKE_OUTPUT_ROOT=C:\Users\11705\.codex\memories\perf_smoke_output` 后执行 `python tools/perf_smoke.py` -> `compare=0.085s`，相对 baseline `0.108s` 在 `20%` 容差内通过
  - 结论：这是对 MySQL 行情结果收尾边界的一次低风险收口；没有增加系统复杂度，却把非空守卫与日期归一化入口固定下来了

- 2026-04-05 Batch FO completed
  - `data/universe_utils.py` 已把 `select_time()` 的结构分派收口到 `_select_time_by_frame_structure()`，避免主函数继续内联维护“优先走 `trade_date` 列，其次走 DatetimeIndex，否则报错”的选择边界
  - `tests/test_select_time_contract.py` 已补守卫：当 `trade_date` 列与 DatetimeIndex 同时存在时，helper 会稳定优先使用 `trade_date` 列路径进行筛选
  - 本轮没有改变时间窗解析逻辑、没有修改 `trade_date`/DatetimeIndex 各自的过滤规则、没有新增新的时间筛选层；只是把既有结构分派边界提炼成单点 helper
  - 本轮 targeted regression：`python -m pytest tests/test_select_time_contract.py -q` -> `8 passed`；`python -m pytest tests/test_stock_basic_local.py -q` -> `7 passed`
  - 文档守卫：`python -m pytest tests/test_documentation_contracts.py -q` -> `3 passed`
  - 必跑验证：在设置 `OFFLINE_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\offline_smoke_tmp` 后执行 `python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`
  - 性能 smoke：在设置 `PERF_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\perf_smoke_tmp`、`PERF_SMOKE_OUTPUT_ROOT=C:\Users\11705\.codex\memories\perf_smoke_output` 后执行 `python tools/perf_smoke.py` -> `compare=0.082s`，相对 baseline `0.108s` 在 `20%` 容差内通过
  - 结论：这是对 `select_time()` 结构分派边界的一次低风险收口；没有增加系统复杂度，却把列路径与索引路径的选择入口固定下来了

- 2026-04-05 Batch FP completed
  - `backtest/engine_batch_support.py` 已把 threading + MySQL 串行回退告警文案收口到 `_format_thread_backend_mysql_guard_message()`，避免 `_thread_backend_mysql_guard_message()` 继续内联维护整段固定说明文本
  - `tests/test_engine_batch_support.py` 已补守卫：helper 会稳定保留 `backend=threading`、覆盖缺口上下文以及 `pool_size=1, max_overflow=0` 的诊断信息，并保持建议尾句不变
  - 本轮没有改变 backend 降级判定、没有修改 price cache 覆盖检查逻辑、没有新增新的并发抽象层；只是把既有告警文案边界提炼成单点 helper
  - 本轮 targeted regression：`python -m pytest tests/test_engine_batch_support.py -q` -> `23 passed`；`python -m pytest tests/test_stock_basic_local.py -q` -> `7 passed`
  - 文档守卫：`python -m pytest tests/test_documentation_contracts.py -q` -> `3 passed`
  - 必跑验证：在设置 `OFFLINE_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\offline_smoke_tmp` 后执行 `python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`
  - 性能 smoke：在设置 `PERF_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\perf_smoke_tmp`、`PERF_SMOKE_OUTPUT_ROOT=C:\Users\11705\.codex\memories\perf_smoke_output` 后执行 `python tools/perf_smoke.py` -> `compare=0.097s`，相对 baseline `0.108s` 在 `20%` 容差内通过
  - 结论：这是对线程后端告警文案的一次低风险收口；没有增加系统复杂度，却把回退说明边界固定下来了

- 2026-04-05 Batch FQ completed
  - `data/market_data.py` 已把批量预加载中的进度迭代器选择收口到 `_build_preload_ohlcv_iterator()`，避免 `preload_ohlcv_frames()` 继续内联维护“是否包裹 `tqdm`、默认文案、`unit/dynamic_ncols` 参数”的边界
  - `tests/test_preload_ohlcv_frames.py` 已补守卫：helper 在 `show_progress=False` 时会原样返回输入迭代器，在 `show_progress=True` 时会稳定按既有参数包裹 `tqdm`
  - 本轮没有改变股票去重顺序、没有修改默认进度文案、没有新增新的预加载层；只是把既有进度包装边界提炼成单点 helper
  - 本轮 targeted regression：`python -m pytest tests/test_preload_ohlcv_frames.py -q` -> `5 passed`；`python -m pytest tests/test_read_ohlcv_fallback.py -q` -> `7 passed`
  - 文档守卫：`python -m pytest tests/test_documentation_contracts.py -q` -> `3 passed`
  - 必跑验证：在设置 `OFFLINE_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\offline_smoke_tmp` 后执行 `python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`
  - 性能 smoke：在设置 `PERF_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\perf_smoke_tmp`、`PERF_SMOKE_OUTPUT_ROOT=C:\Users\11705\.codex\memories\perf_smoke_output` 后执行 `python tools/perf_smoke.py` -> `compare=0.082s`，相对 baseline `0.108s` 在 `20%` 容差内通过
  - 结论：这是对批量预加载进度包装边界的一次低风险收口；没有增加系统复杂度，却把 `tqdm` 包装入口固定下来了

- 2026-04-06 Batch FR completed
  - `tests_support/local_data.py` 已新增 `build_price_frame()`，把测试侧反复出现的 OHLCV DataFrame 装配收口到单点 helper，避免 `tests/test_basic.py`、`tests/test_e2e_smoke_single_mode.py`、`tests/test_factor_runner_offline.py` 和 `tests/test_tests_support_helpers.py` 继续分别内联维护同一组 `trade_date/stock_code/open/high/low/close/volume` 列构造
  - `tests_support/__init__.py` 已导出该 helper，`tests/test_tests_support_helpers.py` 已补守卫：helper 会稳定输出 `YYYYMMDD` 格式的 `trade_date`，并在传入 `stock_name` 时保持既有列顺序
  - 本轮没有改变任何生产代码路径、没有修改离线样本数据的数值模式、没有新增新的运行时抽象层；只是把测试夹具里的重复 DataFrame 装配边界提炼成单点 helper
  - 本轮 targeted regression：`python -m pytest tests/test_tests_support_helpers.py -q` -> `4 passed`；`python -m pytest tests/test_basic.py -q` -> `6 passed`；`python -m pytest tests/test_e2e_smoke_single_mode.py -q` -> `1 passed`；`python -m pytest tests/test_factor_runner_offline.py -q` -> `1 passed`
  - 文档守卫：`python -m pytest tests/test_documentation_contracts.py -q` -> `3 passed`
  - 必跑验证：在设置 `OFFLINE_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\offline_smoke_tmp` 后执行 `python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`
  - 性能 smoke：在设置 `PERF_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\perf_smoke_tmp`、`PERF_SMOKE_OUTPUT_ROOT=C:\Users\11705\.codex\memories\perf_smoke_output` 后执行 `python tools/perf_smoke.py` -> `compare=0.082s`，相对 baseline `0.108s` 在 `20%` 容差内通过
  - 结论：这是对测试数据装配重复代码的一次低风险收口；没有增加系统复杂度，却把测试夹具边界统一下来了

- 2026-04-06 Batch FS completed
  - `tests/test_factor_bridge.py` 已复用 `tests_support.local_data.build_price_frame()`，把这条测试里最后一处重复的 OHLCV DataFrame 装配收口到共享 helper，避免因字段顺序或日期格式漂移而继续单独维护一份构造逻辑
  - `tests/test_factor_bridge.py` 与 `tests/test_tests_support_helpers.py` 已补回归守卫：前者继续验证因子桥接输出不打乱 `trade_date` 顺序，后者继续约束共享 helper 的列顺序和日期格式
  - 本轮没有改变因子桥接逻辑、没有修改价格序列数值模式、没有新增新的测试抽象层；只是把测试侧残余的一处重复 DataFrame 装配切换为既有 helper
  - 本轮 targeted regression：`python -m pytest tests/test_factor_bridge.py -q` -> `3 passed`；`python -m pytest tests/test_tests_support_helpers.py -q` -> `4 passed`
  - 文档守卫：`python -m pytest tests/test_documentation_contracts.py -q` -> `3 passed`
  - 必跑验证：在设置 `OFFLINE_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\offline_smoke_tmp` 后执行 `python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`
  - 性能 smoke：在设置 `PERF_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\perf_smoke_tmp`、`PERF_SMOKE_OUTPUT_ROOT=C:\Users\11705\.codex\memories\perf_smoke_output` 后执行 `python tools/perf_smoke.py` -> `compare=0.066s`，相对 baseline `0.108s` 在 `20%` 容差内通过
  - 结论：这是对测试侧残余重复价格夹具的一次低风险收尾；没有增加系统复杂度，却把共享测试数据装配入口进一步统一了

- 2026-04-06 Batch FT completed
  - `tests/test_preload_ohlcv_frames.py` 与 `tests/test_read_ohlcv_fallback.py` 已复用 `tests_support.local_data.build_price_frame()`，把这两条 OHLCV 读取测试里残余的手工 DataFrame 装配收口到共享 helper，避免继续分别维护相同的 `trade_date/stock_code/open/high/low/close/volume` 夹具
  - `tests/test_preload_ohlcv_frames.py`、`tests/test_read_ohlcv_fallback.py` 与 `tests/test_tests_support_helpers.py` 继续形成守卫：前两者分别覆盖预加载去重/缺失回退与 OHLCV 列回退行为，后者继续约束共享 helper 的日期格式和列顺序
  - 本轮没有改变任何生产代码路径、没有修改 OHLCV fallback 顺序、没有新增新的测试抽象层；只是把测试侧最后一批明显重复的价格夹具切换为既有 helper
  - 本轮 targeted regression：`python -m pytest tests/test_preload_ohlcv_frames.py -q` -> `5 passed`；`python -m pytest tests/test_read_ohlcv_fallback.py -q` -> `7 passed`；`python -m pytest tests/test_tests_support_helpers.py -q` -> `4 passed`
  - 文档守卫：`python -m pytest tests/test_documentation_contracts.py -q` -> `3 passed`
  - 必跑验证：在设置 `OFFLINE_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\offline_smoke_tmp` 后执行 `python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`
  - 性能 smoke：在设置 `PERF_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\perf_smoke_tmp`、`PERF_SMOKE_OUTPUT_ROOT=C:\Users\11705\.codex\memories\perf_smoke_output` 后执行 `python tools/perf_smoke.py` -> `compare=0.066s`，相对 baseline `0.108s` 在 `20%` 容差内通过
  - 结论：这是对测试侧 OHLCV 价格夹具重复代码的最后一轮低风险尾扫；没有增加系统复杂度，也避免把进一步提炼推进到过度设计

- 2026-04-06 Batch FU completed
  - 已在 `docs/architecture/TECH_DEBT_REMEDIATION_PLAN_2026-04-04.md` 内补充本轮低风险清债主线的归档结论，集中盘点“已完成范围 / 明确延期范围 / 停线原因”，把执行文档从进行中 checklist 收口为可追溯执行记录
  - 本轮明确确认停线条件已触发：继续往下做只剩零散、局部、边际收益很低的微型 helper 提炼，再推进会开始增加跳转成本并逼近过度设计
  - 本轮继续保留在计划内但不在本线处理的大债包括：运行时全局状态与缓存框架替换、`engine_batch`/worker 并发主链整理、`allocator`/`netvalue`/`signal` 热路径深拆、`ai/iteration_engine.py` 重编排、策略模板版本化、diagnostics 自动清理，以及配置默认值/性能遗留的一次性中心化改造
  - 本轮只变更文档，不触碰运行时代码；验证按文档批次缩小为 `python -m pytest tests/test_documentation_contracts.py -q` -> `3 passed`
  - 结论：这条低风险清债线到此归档收线；后续如要继续推进，应另开新主线处理中高风险但收益明确的问题，而不是继续在当前主线里做碎片化提炼

- 2026-04-06 Batch FV completed
  - `backtest/engine_batch.py` 已把 Joblib 并发启动中的 `loky -> threading -> serial` `PermissionError` 回退链收口到 `_run_parallel_results_with_fallback()`，避免 `run_backtest_all_stocks()` 继续内联维护多层嵌套的 backend 启动/降级分支
  - `tests/test_batch_session_cache.py` 已补 focused guard：helper 会在 `loky` 初始化失败后按既有语义优先重试 `threading`，在线程后端被 guard 禁止时直接回退 `serial`，并在非 `loky` backend 初始化失败时继续保留“告警后串行”的旧行为
  - 本轮没有改变 backend 选择策略、没有修改 `_resolve_parallel_backend()` 的 guard 语义、没有触碰交易窗口或回测结果聚合；只是把批量并发回退链收口成单点 helper，作为新中风险主线的第一批
  - 本轮 targeted regression：`python -m pytest tests/test_batch_session_cache.py -q -k "run_parallel_results_with_fallback or switches_to_threading_when_price_cache_present or blocks_unsafe_threading_mysql_reads or invalid_backend_env_falls_back_to_loky or falls_back_to_threading_when_loky_init_denied or falls_back_to_serial_when_joblib_backends_denied or normalize_parallel_backend_name_defaults_invalid_values_to_loky"` -> `9 passed`；`python -m pytest tests/test_engine_batch_support.py -q` -> `23 passed`
  - 文档守卫：`python -m pytest tests/test_documentation_contracts.py -q` -> `3 passed`
  - 必跑验证：在设置 `OFFLINE_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\offline_smoke_tmp` 后执行 `python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`
  - 性能 smoke：在设置 `PERF_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\perf_smoke_tmp`、`PERF_SMOKE_OUTPUT_ROOT=C:\Users\11705\.codex\memories\perf_smoke_output` 后执行 `python tools/perf_smoke.py` -> `compare=0.123s`，相对 baseline `0.108s` 在 `20%` 容差内通过
  - 结论：这是新中风险主线的起始批次；先冻结并发启动/降级语义，再继续评估 `engine_batch` 与 worker 状态链中下一处值得收口的复杂分支

- 2026-04-06 Batch FW completed
  - `backtest/engine_batch.py` 已把批量回测启动前的 backend 选择与 threading guard 收口到 `_resolve_joblib_backend()`，避免 `run_backtest_all_stocks()` 继续把“读 `JOBLIB_BACKEND`、非法值归一化、非 `slice_df` cache 强制切到 threading、再交给 guard 判定是否串行”的整段前置逻辑混在主 orchestration 里
  - `tests/test_batch_session_cache.py` 已补 focused guard：helper 会在 `n_jobs<=1` 时稳定直接返回 `serial`，在 mapping `price_cache` 场景下把默认 `loky` 切到 `threading`，并在显式 `threading` 但缺少可证明完整 `price_cache` 时继续返回 guard 驱动的串行回退
  - 本轮没有改变环境变量优先级、没有修改 `_resolve_parallel_backend()` / `_requires_thread_backend()` 的既有语义、没有触碰任何 worker initargs 或结果聚合；只是把初始 backend 决策链收口成单点 helper，继续压缩 `engine_batch` 主流程的并发分支噪音
  - 本轮 targeted regression：`python -m pytest tests/test_batch_session_cache.py -q -k "resolve_joblib_backend or run_parallel_results_with_fallback or switches_to_threading_when_price_cache_present or blocks_unsafe_threading_mysql_reads or invalid_backend_env_falls_back_to_loky or falls_back_to_threading_when_loky_init_denied or falls_back_to_serial_when_joblib_backends_denied or normalize_parallel_backend_name_defaults_invalid_values_to_loky"` -> `12 passed`；`python -m pytest tests/test_engine_batch_support.py -q` -> `23 passed`
  - 文档守卫：`python -m pytest tests/test_documentation_contracts.py -q` -> `3 passed`
  - 必跑验证：在设置 `OFFLINE_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\offline_smoke_tmp` 后执行 `python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`
  - 性能 smoke：在设置 `PERF_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\perf_smoke_tmp`、`PERF_SMOKE_OUTPUT_ROOT=C:\Users\11705\.codex\memories\perf_smoke_output` 后执行 `python tools/perf_smoke.py` -> `compare=0.069s`，相对 baseline `0.108s` 在 `20%` 容差内通过
  - 结论：这是新中风险主线中“backend 选择 + guard 告警”分支的收口批次；下一步再继续评估 worker 参数装配与共享 proxy 复用边界

- 2026-04-06 Batch FX completed
  - `backtest/engine_batch_worker.py` 已把 `_init_batch_worker()` 里的共享 price cache proxy 复用/清空逻辑收口到 `_resolve_worker_price_cache_state()`，并把静态 worker 参数字典装配收口到 `_build_batch_worker_params()`，避免 worker 初始化继续把“共享代理复用边界 + 参数骨架构造”混在同一段全局状态赋值代码里
  - `tests/test_batch_session_cache.py` 已补 focused guard：helper 会在 shared-cache signature 不变时复用既有 proxy，在非共享 cache 场景下清空 proxy 状态，并保证 worker 参数装配会复制 `stock_industry_map` 且继续把 `strategy/spec/strategy_module_name` 初始化为空
  - 本轮没有改变 worker runtime reset 规则、没有修改 shared proxy 的 signature 判定、没有触碰 `backtest_one_stock()` 调用链；只是把 worker 初始化里的静态状态装配边界提炼成单点 helper，继续缩小 `_init_batch_worker()` 的职责面
  - 本轮 targeted regression：`python -m pytest tests/test_batch_session_cache.py -q -k "resolve_worker_price_cache_state or build_batch_worker_params or init_batch_worker or ensure_batch_worker_runtime or worker_shared_price_cache_proxy_reuses_slice or worker_df_cache_limit_scales_with_universe_size or build_parallel_worker_cfg_normalizes_strategy_specific_paths or uses_stable_loky_initargs_across_strategies"` -> `13 passed`；`python -m pytest tests/test_engine_batch_support.py -q` -> `23 passed`
  - 文档守卫：`python -m pytest tests/test_documentation_contracts.py -q` -> `3 passed`
  - 必跑验证：在设置 `OFFLINE_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\offline_smoke_tmp` 后执行 `python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`
  - 性能 smoke：在设置 `PERF_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\perf_smoke_tmp`、`PERF_SMOKE_OUTPUT_ROOT=C:\Users\11705\.codex\memories\perf_smoke_output` 后执行 `python tools/perf_smoke.py` -> `compare=0.068s`，相对 baseline `0.108s` 在 `20%` 容差内通过
  - 结论：这是新中风险主线中 worker 初始化边界的收口批次；下一步如继续推进，可评估 `engine_batch` / `engine_batch_worker` 之间剩余最重的参数转发与 runtime key 计算分支

- 2026-04-06 Batch FY completed
  - `backtest/engine_batch_worker.py` 已把 worker runtime key 计算收口到 `_build_batch_worker_runtime_key()`，避免 `_ensure_batch_worker_runtime()` 继续内联维护“模块名 strip/空串归一化 + start/end 时间串 + `cfg.backtest.offset_days`”这组 runtime 切换判定字段
  - `tests/test_batch_session_cache.py` 已补 focused guard：helper 会把空白策略模块名稳定归一成 `None`，并把 `offset_days` 纳入 runtime key，继续冻结“同模块但预热窗口变化也必须 reset runtime”的既有语义
  - 本轮没有改变 runtime key 结构、没有修改 reset 时机、没有触碰策略缓存加载链；只是把 runtime 切换判定边界提炼成单点 helper，继续降低 `_ensure_batch_worker_runtime()` 的阅读成本
  - 本轮 targeted regression：`python -m pytest tests/test_batch_session_cache.py -q -k "build_batch_worker_runtime_key or build_batch_worker_params or resolve_worker_price_cache_state or init_batch_worker or ensure_batch_worker_runtime or worker_shared_price_cache_proxy_reuses_slice or worker_df_cache_limit_scales_with_universe_size or build_parallel_worker_cfg_normalizes_strategy_specific_paths or uses_stable_loky_initargs_across_strategies"` -> `14 passed`；`python -m pytest tests/test_engine_batch_support.py -q` -> `23 passed`
  - 文档守卫：`python -m pytest tests/test_documentation_contracts.py -q` -> `3 passed`
  - 必跑验证：在设置 `OFFLINE_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\offline_smoke_tmp` 后执行 `python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`
  - 性能 smoke：在设置 `PERF_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\perf_smoke_tmp`、`PERF_SMOKE_OUTPUT_ROOT=C:\Users\11705\.codex\memories\perf_smoke_output` 后执行 `python tools/perf_smoke.py` -> `compare=0.070s`，相对 baseline `0.108s` 在 `20%` 容差内通过
  - 结论：这是新中风险主线中 runtime key 判定边界的收口批次；下一步如继续推进，可重点评估 `engine_batch.py` loky initargs/单票参数转发链是否还值得继续收口

- 2026-04-06 Batch FZ completed
  - `backtest/engine_batch.py` 已把 loky 并发启动所需的 `initializer + initargs + inner_max_num_threads` 装配收口到 `_build_loky_parallel_kwargs()`，避免 `_run_parallel_results()` 继续直接维护一长段位置敏感的 initargs tuple
  - `tests/test_batch_session_cache.py` 已补 focused guard：helper 会稳定保留 `_init_batch_worker` 作为 initializer，维持 `resolved_window` / `worker_cfg` / `shared_worker_df_cache_limit` / `stock_industry_map` 的既有传参顺序；原有“不同策略但 loky initargs 保持稳定”的回归继续覆盖不变
  - 本轮没有改变 loky backend 的并发参数语义、没有修改 worker initargs 内容、没有触碰 threading/serial 分支；只是把位置敏感的 loky 参数装配边界提炼成单点 helper，继续降低 `engine_batch` 并发分支的维护风险
  - 本轮 targeted regression：`python -m pytest tests/test_batch_session_cache.py -q -k "build_loky_parallel_kwargs or uses_stable_loky_initargs_across_strategies or resolve_joblib_backend or run_parallel_results_with_fallback or switches_to_threading_when_price_cache_present or blocks_unsafe_threading_mysql_reads or invalid_backend_env_falls_back_to_loky or falls_back_to_threading_when_loky_init_denied or falls_back_to_serial_when_joblib_backends_denied or normalize_parallel_backend_name_defaults_invalid_values_to_loky"` -> `14 passed`；`python -m pytest tests/test_engine_batch_support.py -q` -> `23 passed`
  - 文档守卫：`python -m pytest tests/test_documentation_contracts.py -q` -> `3 passed`
  - 必跑验证：在设置 `OFFLINE_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\offline_smoke_tmp` 后执行 `python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`
  - 性能 smoke：在设置 `PERF_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\perf_smoke_tmp`、`PERF_SMOKE_OUTPUT_ROOT=C:\Users\11705\.codex\memories\perf_smoke_output` 后执行 `python tools/perf_smoke.py` -> `compare=0.069s`，相对 baseline `0.108s` 在 `20%` 容差内通过
  - 结论：这是新中风险主线中 loky initargs 装配边界的收口批次；如果还要继续，应优先评估单票回测公共参数转发链是否仍有足够收益

- 2026-04-06 Batch GA completed
  - `backtest/engine_batch.py` 已把 serial/threading 直调 `_run_batch_single_stock()` 共用的 keyword 参数装配收口到 `_build_single_stock_run_kwargs()`，避免 `run_backtest_all_stocks()` 继续在两个分支重复维护同一组必须保持一致的单票回测调用参数
  - `tests/test_batch_session_cache.py` 已补 focused guard：helper 会稳定保留 `return_payload` / `return_status` / `aggregate_t1_stats` / `offset_clamp_log` 的既有开关，并继续直传 `strategy_module_name` / `spec` / `price_cache` / `stock_industry_map`
  - 本轮没有改变 serial/threading 路径的调用顺序、没有修改策略对象注入方式、没有触碰 loky worker init 链；只是把公共单票参数转发链收口成单点 helper，继续压缩 `engine_batch` 主 orchestration 的重复样板
  - 本轮 targeted regression：`python -m pytest tests/test_batch_session_cache.py -q -k "build_single_stock_run_kwargs or build_loky_parallel_kwargs or uses_stable_loky_initargs_across_strategies or resolve_joblib_backend or run_parallel_results_with_fallback or switches_to_threading_when_price_cache_present or blocks_unsafe_threading_mysql_reads or invalid_backend_env_falls_back_to_loky or falls_back_to_threading_when_loky_init_denied or falls_back_to_serial_when_joblib_backends_denied or normalize_parallel_backend_name_defaults_invalid_values_to_loky or run_backtest_all_stocks_serial_path_does_not_import_joblib"` -> `16 passed`；`python -m pytest tests/test_engine_batch_support.py -q` -> `23 passed`
  - 文档守卫：`python -m pytest tests/test_documentation_contracts.py -q` -> `3 passed`
  - 必跑验证：在设置 `OFFLINE_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\offline_smoke_tmp` 后执行 `python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`
  - 性能 smoke：在设置 `PERF_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\perf_smoke_tmp`、`PERF_SMOKE_OUTPUT_ROOT=C:\Users\11705\.codex\memories\perf_smoke_output` 后执行 `python tools/perf_smoke.py` -> `compare=0.071s`，相对 baseline `0.108s` 在 `20%` 容差内通过
  - 结论：这是本条 `engine_batch` 中风险清债线里仍然“收益大于复杂度”的最后一类明显重复参数转发收口；若再继续，剩余候选更接近抽象噪音而非真实维护收益，应优先停线

- 2026-04-06 Batch GB completed
  - 已开启新的 `allocator` 中风险清债线；`backtest/allocation/allocator.py` 把候选股票在热路径里的 `price_df -> price_meta -> trade_date/window` 可分配判定收口到 `_resolve_assignable_price_meta()`，避免 `_try_assign_slot_from_signals()` 继续直接维护缺行情、窗口越界与 `next_open` 无 next_bar 的整段前置检查
  - `tests/test_allocator_progress.py` 已补 focused guard：helper 会在合法 `next_open` 候选上稳定返回 `meta/idx/window_last_idx`，在末根 bar 的 `next_open` 场景继续返回 `no_next_bar`，并保持“缺行情禁放行时 fail-fast、允许缺行情时降级为 missing_price skip”的既有契约
  - 本轮没有改变 group-cap strict/relax 语义、没有修改 `check_meta()` / `check_group()` fast path、没有触碰 slot assignment 顺序或 segment 写回行为；只是把 allocator 热路径里仍然混杂的一段候选可分配判定边界提炼成单点 helper
  - 本轮 targeted regression：`python -m pytest tests/test_allocator_progress.py tests/test_allocator_group_cap.py tests/test_allocator_empty_reentry_mode.py tests/test_allocator_slot_assignment_mode.py tests/test_trading_allocator_basic.py tests/test_window_end_next_open.py tests/test_slot_cash_regressions.py -q` -> `32 passed`
  - 文档守卫：`python -m pytest tests/test_documentation_contracts.py -q` -> `3 passed`
  - 必跑验证：在设置 `OFFLINE_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\offline_smoke_tmp` 后执行 `python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`
  - 性能 smoke：在设置 `PERF_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\perf_smoke_tmp`、`PERF_SMOKE_OUTPUT_ROOT=C:\Users\11705\.codex\memories\perf_smoke_output` 后执行 `python tools/perf_smoke.py` -> `compare=0.086s`，相对 baseline `0.108s` 在 `20%` 容差内通过
  - 结论：这是新的 `allocator` 中风险主线的第一批；当前收益来自把热路径候选预检边界单点化，同时 perf 仍在安全区，后续若继续可再评估剩余局部判定链是否还有类似收益

- 2026-04-06 Batch GC completed
  - `backtest/allocation/allocator.py` 已把 trade-day 派生运行时结构装配收口到 `_build_trade_day_runtime()`，统一生成 `next_date_map`、`trade_days_np`、`trade_day_index`、`full_window_end_np` 与 `avail_by_day_idx`，避免 `build_trade_segments()` 继续直接维护这段日历运行时初始化样板
  - `tests/test_allocator_progress.py` 已补 focused guard：helper 会继续保留稳定的 next-date 映射与 numpy day-index，并把 `full_window_end_ts` 归一到日期粒度的 `ns` 时间戳；已有 `_resolve_assignable_price_meta()` 守卫与 allocator 集成回归继续覆盖不变
  - 本轮没有改变日循环调度、没有修改 slot revisit 规则、没有触碰 group-cap strict/relax、`check_meta()` / `check_group()` fast path 或 segment 写回行为；只是把 allocator 前置 runtime 装配边界继续提炼成单点 helper
  - 本轮 targeted regression：`python -m pytest tests/test_allocator_progress.py tests/test_allocator_group_cap.py tests/test_allocator_empty_reentry_mode.py tests/test_allocator_slot_assignment_mode.py tests/test_trading_allocator_basic.py tests/test_window_end_next_open.py tests/test_slot_cash_regressions.py -q` -> `33 passed`
  - 文档守卫：`python -m pytest tests/test_documentation_contracts.py -q` -> `3 passed`
  - 必跑验证：在设置 `OFFLINE_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\offline_smoke_tmp` 后执行 `python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`
  - 性能 smoke：在设置 `PERF_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\perf_smoke_tmp`、`PERF_SMOKE_OUTPUT_ROOT=C:\Users\11705\.codex\memories\perf_smoke_output` 后执行 `python tools/perf_smoke.py` -> `compare=0.105s`，相对 baseline `0.108s` 在 `20%` 容差内通过
  - 结论：这是新的 `allocator` 中风险主线里仍然收益明确的一批前置 runtime 收口；当前 perf 仍在容差内，但余量已收窄，后续如继续应更谨慎优先选择“主循环外”的剩余重复边界

- 2026-04-06 Batch GD completed
  - `backtest/allocation/allocator.py` 已把 `prepare_portfolio_signals()` 调用结果的解包与窗口末日过滤告警收口到 `_prepare_allocator_signal_runtime()`，避免 `build_trade_segments()` 继续直接维护 `signal_df/trade_days/full_window_end_ts` 解包和两段 end-day warning 文案
  - `tests/test_allocator_progress.py` 已补 focused guard：helper 会继续透传 `prepare_portfolio_signals()` 返回的 `signal_df` 与 `trade_days_idx`，并稳定输出窗口末日 `trade_date=YYYY-MM-DD` 的 topn/candidate 告警；已有 day-runtime 与 assignable-meta helper 守卫继续覆盖不变
  - 本轮没有改变窗口末日过滤语义、没有修改 signal queue 构造、没有触碰 group-cap 行为、slot revisit 规则或主日循环分配结果；只是把 allocator 前置信号运行时装配边界继续提炼成单点 helper
  - 本轮 targeted regression：`python -m pytest tests/test_allocator_progress.py tests/test_allocator_group_cap.py tests/test_allocator_empty_reentry_mode.py tests/test_allocator_slot_assignment_mode.py tests/test_trading_allocator_basic.py tests/test_window_end_next_open.py tests/test_slot_cash_regressions.py -q` -> `34 passed`
  - 文档守卫：`python -m pytest tests/test_documentation_contracts.py -q` -> `3 passed`
  - 必跑验证：在设置 `OFFLINE_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\offline_smoke_tmp` 后执行 `python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`
  - 性能 smoke：在设置 `PERF_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\perf_smoke_tmp`、`PERF_SMOKE_OUTPUT_ROOT=C:\Users\11705\.codex\memories\perf_smoke_output` 后执行 `python tools/perf_smoke.py` -> `compare=0.123s`，相对 baseline `0.108s` 在 `20%` 容差内通过
  - 结论：这是新的 `allocator` 中风险主线里仍属“主循环外、收益明确”的最后一类前置装配收口；perf 已逼近容差边缘，后续若再继续必须非常克制，避免进入抽象噪音区

- 2026-04-06 Batch GE completed
  - 已开启新的“全局缓存 / reset 契约”主线；`core/market_timing.py` 已把 `_INDEX_TIMING_CACHE` 的读取 / miss 构建 / copy 返回边界收口到 `_resolve_cached_timing_index_frame()`，避免 `apply_timing_filter()` 继续直接维护 timing cache 的 key 解析、规范化与副本隔离逻辑
  - `tests/test_market_timing.py` 已补 focused guard：helper 会继续在默认模式下跨股票复用同一 cache entry、返回与缓存隔离的 DataFrame 副本，并支持 `_timing_cache_by_stock=True` 的逐股票隔离契约；`tests/test_runtime_reset.py` 与 `tests/test_reset_registry.py` 回归继续覆盖 reset 链不变
  - 本轮没有改变 timing 对齐语义、没有修改 reset 路径、没有触碰 board cache 行为或 `apply_timing_filter()` 的最终输出；只是把 timing 全局缓存访问边界提炼成单点 helper，降低进程级缓存逻辑在主流程中的分散度
  - 本轮 targeted regression：`python -m pytest tests/test_market_timing.py tests/test_runtime_reset.py tests/test_reset_registry.py -q` -> `21 passed`
  - 文档守卫：`python -m pytest tests/test_documentation_contracts.py -q` -> `3 passed`
  - 必跑验证：在设置 `OFFLINE_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\offline_smoke_tmp` 后执行 `python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`
  - 性能 smoke：在设置 `PERF_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\perf_smoke_tmp`、`PERF_SMOKE_OUTPUT_ROOT=C:\Users\11705\.codex\memories\perf_smoke_output` 后执行 `python tools/perf_smoke.py` -> `compare=0.084s`，相对 baseline `0.108s` 在 `20%` 容差内通过
  - 结论：这是这条全局缓存 / reset 新主线的第一批；当前收益来自冻结 `_INDEX_TIMING_CACHE` 的访问契约，同时保持 reset 语义与 perf 基线稳定，后续如继续可再评估 `reset_registry` 或 `board_cache` 是否还有同类小切口

- 2026-04-06 Batch GF completed
  - `core/reset_registry.py` 已把全局 reset 回调表的排序与按名解析边界收口到 `_list_sorted_reset_callback_names()`、`_list_sorted_reset_callback_items()` 与 `_resolve_registered_reset_callback_items()`，避免 `list_reset_callbacks()`、`reset_all()` 与 `run_reset_callbacks()` 继续分别内联维护同类 registry 访问逻辑
  - `tests/test_reset_registry.py` 已补 focused guard：helper 会继续按 `casefold` 顺序列出已注册回调，并保持按调用方给定顺序解析/执行具名 callback 列表；`tests/test_runtime_reset.py` 与 `tests/test_market_timing.py` 回归继续覆盖 reset 链与缓存清理边界不变
  - 本轮没有改变默认 callback 装载策略、没有修改 reset 执行顺序契约、没有触碰 runtime reset 行为或 market/board cache 的清理结果；只是把 reset registry 访问边界提炼成单点 helper，继续缩小全局状态访问逻辑的分散度
  - 本轮 targeted regression：`python -m pytest tests/test_reset_registry.py tests/test_runtime_reset.py tests/test_market_timing.py -q` -> `23 passed`
  - 文档守卫：`python -m pytest tests/test_documentation_contracts.py -q` -> `3 passed`
  - 必跑验证：在设置 `OFFLINE_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\offline_smoke_tmp` 后执行 `python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`
  - 性能 smoke：在设置 `PERF_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\perf_smoke_tmp`、`PERF_SMOKE_OUTPUT_ROOT=C:\Users\11705\.codex\memories\perf_smoke_output` 后执行 `python tools/perf_smoke.py` -> `compare=0.086s`，相对 baseline `0.108s` 在 `20%` 容差内通过
  - 结论：这是这条全局缓存 / reset 主线里仍然收益明确的一批 registry 边界收口；当前 reset 与 cache 契约已明显更集中，后续若继续应只考虑 `board_cache` 这类同级小切口，而不应转向状态容器化

- 2026-04-06 Batch GH completed
  - `backtest/signal/board_cache.py` 已把板块 timing cache 的 key 构造与 Series 规范化边界收口到 `_build_board_time_cache_key()` 与 `_build_board_time_series()`，避免 `get_board_time_series_cached()` 继续同时维护缓存作用域与 board timing DataFrame 归一化逻辑
  - `tests/test_market_timing.py` 已补 focused guard：helper 会继续接受 `time_ok` 作为 `board_time_ok` 别名，并在重复 `trade_date` 场景下保留最后一条记录；`tests/test_runtime_reset.py` 与 `tests/test_reset_registry.py` 回归继续覆盖 board cache 清理链不变
  - 本轮没有改变 cache 复用范围、没有修改 reset 清理路径、没有触碰 timing 对齐输出或 board timing 的最终布尔结果；只是把 board cache 访问边界提炼成单点 helper，作为这条主线的尾扫批次
  - 本轮 targeted regression：`python -m pytest tests/test_market_timing.py tests/test_runtime_reset.py tests/test_reset_registry.py -q` -> `24 passed`
  - 文档守卫：`python -m pytest tests/test_documentation_contracts.py -q` -> `3 passed`
  - 必跑验证：在设置 `OFFLINE_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\offline_smoke_tmp` 后执行 `python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`
  - 性能 smoke：在设置 `PERF_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\perf_smoke_tmp`、`PERF_SMOKE_OUTPUT_ROOT=C:\Users\11705\.codex\memories\perf_smoke_output` 后执行 `python tools/perf_smoke.py` -> `compare=0.070s`，相对 baseline `0.108s` 在 `20%` 容差内通过
  - 结论：这是这条全局缓存 / reset 主线的最后一批尾扫；`market_timing` / `reset_registry` / `board_cache` 三处核心边界已完成单点化，再往下继续收益会明显低于复杂度，应在这里停线

- 2026-04-06 Batch GI completed
  - 已切换到新的“数据源入口 / local-MySQL 回退契约”主线；`data/market_data.py` 已把 MySQL 读取路径里的 engine + trade window 装配收口到 `_build_mysql_read_runtime()`，避免 `read_daily_from_mysql()` 与 `read_thsindex_daily_from_mysql()` 继续分别内联维护 `_require_mysql_engine()` + `_build_trade_date_query_window()` 的同类读路径样板
  - `tests/test_read_daily_aliases.py` 已补 focused guard：helper 会继续透传 `db_name/code_label/code_value` 到 engine guard，并稳定保留 `start_date/end_date` 解析后的 where/params 结果；`tests/test_read_thsindex_fallback.py`、`tests/test_read_ohlcv_fallback.py` 与 `tests/test_thsindex_local_source.py` 回归继续覆盖 local/MySQL fallback 契约不变
  - 本轮没有改变本地 CSV 优先级、没有修改 query 生成、没有触碰 THS index fallback 顺序、OHLCV fallback 链或最终 DataFrame 规范化结果；只是把 MySQL runtime 装配边界提炼成单点 helper，作为这条新主线的第一批
  - 本轮 targeted regression：`python -m pytest tests/test_read_daily_aliases.py tests/test_read_thsindex_fallback.py tests/test_read_ohlcv_fallback.py tests/test_thsindex_local_source.py -q` -> `43 passed`
  - 文档守卫：`python -m pytest tests/test_documentation_contracts.py -q` -> `3 passed`
  - 必跑验证：在设置 `OFFLINE_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\offline_smoke_tmp` 后执行 `python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`
  - 性能 smoke：在设置 `PERF_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\perf_smoke_tmp`、`PERF_SMOKE_OUTPUT_ROOT=C:\Users\11705\.codex\memories\perf_smoke_output` 后执行 `python tools/perf_smoke.py` -> `compare=0.089s`，相对 baseline `0.108s` 在 `20%` 容差内通过
  - 结论：这是新的数据源入口主线的第一批；当前收益来自把 local/MySQL 读路径的 MySQL runtime 契约单点化，同时 perf 仍在安全区，后续可继续评估 query context 或 local fallback 边界里是否还有同级小切口

- 2026-04-06 Batch GJ completed
  - `data/market_data.py` 已把 `read_daily_from_mysql()` 里的表名映射、请求列规范化与 `SELECT ... WHERE ...` 拼装收口到 `_build_daily_mysql_query_context()`，避免主流程继续把 query context 装配与查询执行/结果收尾混在一起维护
  - `tests/test_read_daily_aliases.py` 已补 focused guard：helper 会稳定把 `AAA.SZ` 映射到 `AAA_SZ`，继续保留 `stock_code -> ts_code` 的别名收口，并生成带 `trade_date` 过滤条件的既有 SQL 形状；`tests/test_read_thsindex_fallback.py`、`tests/test_read_ohlcv_fallback.py` 与 `tests/test_thsindex_local_source.py` 回归继续覆盖 local/MySQL fallback 契约不变
  - 本轮没有改变本地 CSV 优先级、没有修改 query 执行入口、没有触碰 THS index fallback 顺序、OHLCV fallback 链或最终 DataFrame 规范化结果；只是把 daily MySQL query context 装配边界提炼成单点 helper，继续沿着这条主线做同级收口
  - 本轮 targeted regression：`python -m pytest tests/test_read_daily_aliases.py tests/test_read_thsindex_fallback.py tests/test_read_ohlcv_fallback.py tests/test_thsindex_local_source.py -q` -> `44 passed`
  - 文档守卫：`python -m pytest tests/test_documentation_contracts.py -q` -> `3 passed`
  - 必跑验证：在设置 `OFFLINE_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\offline_smoke_tmp` 后执行 `python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`
  - 性能 smoke：在设置 `PERF_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\perf_smoke_tmp`、`PERF_SMOKE_OUTPUT_ROOT=C:\Users\11705\.codex\memories\perf_smoke_output` 后执行 `python tools/perf_smoke.py` -> `compare=0.090s`，相对 baseline `0.108s` 在 `20%` 容差内通过
  - 结论：这批仍然处在“收益明显大于复杂度”的区间；目前 MySQL 读路径里 runtime 与 daily query context 两个边界都已单点化，接下来若继续应只看同级 query context / local fallback 小切口，不应引入统一 repository 或额外转发层

- 2026-04-06 Batch GK completed
  - `data/market_data.py` 已把两条本地 fallback 入口边界同时收口到 `_try_read_local_thsindex_daily()` 与 `_try_read_local_ohlcv_frame()`，避免 `read_thsindex_daily_from_mysql()` 与 `read_ohlcv_from_mysql()` 继续在主流程里散落维护“先全量读取本地 CSV，再做别名归一化/列投影”的同类契约
  - `tests/test_read_thsindex_fallback.py` 与 `tests/test_read_ohlcv_fallback.py` 已补 focused guard：两个 helper 都会继续以 `columns=None` 调用底层本地读取入口，并在拿到本地结果后分别复用 `_finalize_ths_index_daily_frame()`、`_finalize_ohlcv_frame()` 做既有输出收口；`tests/test_read_daily_aliases.py` 与 `tests/test_thsindex_local_source.py` 回归继续覆盖同主线契约不变
  - 本轮没有改变本地 CSV 优先级、没有修改 MySQL probe/探测顺序、没有触碰 `stock_name/volume/vol` 回退链或最终 DataFrame 规范化结果；只是把 THS index / OHLCV 的本地 fallback 入口边界一起提炼成单点 helper，作为这条主线最后一个仍然明显有收益的对称收口
  - 本轮 targeted regression：`python -m pytest tests/test_read_daily_aliases.py tests/test_read_thsindex_fallback.py tests/test_read_ohlcv_fallback.py tests/test_thsindex_local_source.py -q` -> `46 passed`
  - 文档守卫：`python -m pytest tests/test_documentation_contracts.py -q` -> `3 passed`
  - 必跑验证：在设置 `OFFLINE_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\offline_smoke_tmp` 后执行 `python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`
  - 性能 smoke：在设置 `PERF_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\perf_smoke_tmp`、`PERF_SMOKE_OUTPUT_ROOT=C:\Users\11705\.codex\memories\perf_smoke_output` 后执行 `python tools/perf_smoke.py` -> `compare=0.094s`，相对 baseline `0.108s` 在 `20%` 容差内通过
  - 结论：这条“数据源入口 / local-MySQL 回退契约”主线在低风险范围内已接近收口完成；继续往下大多只剩更细碎的样板提取，已经逼近过度设计区，应在这里停线，把更大的数据层债务继续留在计划里而不是继续打散成噪音提交

- 2026-04-06 Batch GL completed
  - 已切换到新的高风险主线：`ai/iteration_engine.py` 单文件编排债；`IterationEngine` 已把候选生成运行时解析收口到 `_resolve_candidate_generation_runtime()`，并把“串行/线程池生成候选代码并收集错误”的编排边界收口到 `_generate_iteration_candidates()`，避免 `run()` 继续同时内联维护候选数封顶、worker 归一化和线程池生成分支
  - `tests/test_ai_client_factory.py` 已补 focused guard：helper 会继续把请求值裁剪到 `MAX_ALLOWED_CANDIDATES`，稳定约束生成 worker 上界，并在候选生成阶段按 candidate 索引保留成功结果与异常文本；`tests/test_iteration_engine_quality_gates.py` 与 `tests/test_ai_web_jobs.py` 回归继续覆盖质量门槛和 Web job 编排契约不变
  - 本轮没有改变温度分布、没有修改回测执行或质量门槛判断、没有触碰成功策略落盘/失败反馈语义；只是把 `run()` 里最外层的一段候选生成 orchestration 边界提炼成单点 helper，作为高风险主线的第一批
  - 本轮 targeted regression：`python -m pytest tests/test_ai_client_factory.py tests/test_iteration_engine_quality_gates.py tests/test_ai_web_jobs.py -q` -> `16 passed`
  - 文档守卫：`python -m pytest tests/test_documentation_contracts.py -q` -> `3 passed`
  - 必跑验证：在设置 `OFFLINE_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\offline_smoke_tmp` 后执行 `python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`
  - 性能 smoke：在设置 `PERF_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\perf_smoke_tmp`、`PERF_SMOKE_OUTPUT_ROOT=C:\Users\11705\.codex\memories\perf_smoke_output` 后执行 `python tools/perf_smoke.py` -> `compare=0.094s`，相对 baseline `0.108s` 在 `20%` 容差内通过
  - 结论：这是高风险清债线的起始批次；当前收益来自先把 `IterationEngine.run()` 的候选生成边界单点化，同时严格不碰 AI 主循环语义，后续如继续应只沿同一文件内的 orchestration 片段小步收口

- 2026-04-06 Batch GM completed
  - `ai/iteration_engine.py` 已把“本轮候选全部失败时的失败反馈归并 + 首个可复用代码回填”收口到 `_resolve_failed_iteration_state()`，并把“成功候选里挑选下一轮基准与已满足约束 winner”的边界收口到 `_select_iteration_records()`，避免 `run()` 继续内联维护两段结果选择逻辑
  - `tests/test_ai_client_factory.py` 已补 focused guard：helper 会继续优先收集有文本的失败原因、回填首个可用生成代码，并在成功候选中稳定按 `cum_return` 选出下一轮基准与约束 winner；`tests/test_iteration_engine_quality_gates.py` 与 `tests/test_ai_web_jobs.py` 回归继续覆盖质量门槛和 Web job 编排契约不变
  - 本轮没有改变失败反馈顺序、没有修改 winner 语义、没有触碰 best-metrics 更新或成功策略落盘行为；只是把 `run()` 里下一段结果归并/选择 orchestration 边界提炼成单点 helper，继续沿同一高风险主线小步收口
  - 本轮 targeted regression：`python -m pytest tests/test_ai_client_factory.py tests/test_iteration_engine_quality_gates.py tests/test_ai_web_jobs.py -q` -> `18 passed`
  - 文档守卫：`python -m pytest tests/test_documentation_contracts.py -q` -> `3 passed`
  - 必跑验证：在设置 `OFFLINE_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\offline_smoke_tmp` 后执行 `python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`
  - 性能 smoke：在设置 `PERF_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\perf_smoke_tmp`、`PERF_SMOKE_OUTPUT_ROOT=C:\Users\11705\.codex\memories\perf_smoke_output` 后执行 `python tools/perf_smoke.py` -> `compare=0.077s`，相对 baseline `0.108s` 在 `20%` 容差内通过
  - 结论：这批仍然保持在“同文件内 orchestration 收口、未触碰 AI 主循环语义”的安全边界内；后续如继续，应优先看成功产物落盘或 iteration history 组装这类仍明显重复的片段，而不是跨文件拆层

- 2026-04-06 Batch GN completed
  - `ai/iteration_engine.py` 已把成功候选的结果落盘与 metadata 更新收口到 `_persist_success_candidate()`，避免 `run()` 继续直接维护 success 目录创建、策略/metrics/diagnostics 写盘和 `run_meta.json` 更新的整段成功收尾逻辑
  - `tests/test_ai_client_factory.py` 已补 focused guard：helper 会继续写出最终策略文件、复用候选 diagnostics 文件内容，并稳定更新 `meta.extra.status/best_iteration/best_metrics/best_candidate` 后调用 `write_run_metadata()`；`tests/test_iteration_engine_quality_gates.py` 与 `tests/test_ai_web_jobs.py` 回归继续覆盖质量门槛和 Web job 编排契约不变
  - 本轮没有改变成功候选选择语义、没有修改 diagnostics 优先级、没有触碰最终 `IterationResult` 返回结构；只是把 `run()` 里的成功收尾 orchestration 边界提炼成单点 helper，继续沿同一高风险主线小步收口
  - 本轮 targeted regression：`python -m pytest tests/test_ai_client_factory.py tests/test_iteration_engine_quality_gates.py tests/test_ai_web_jobs.py -q` -> `19 passed`
  - 文档守卫：`python -m pytest tests/test_documentation_contracts.py -q` -> `3 passed`
  - 必跑验证：在设置 `OFFLINE_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\offline_smoke_tmp` 后执行 `python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`
  - 性能 smoke：在设置 `PERF_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\perf_smoke_tmp`、`PERF_SMOKE_OUTPUT_ROOT=C:\Users\11705\.codex\memories\perf_smoke_output` 后执行 `python tools/perf_smoke.py` -> `compare=0.118s`，相对 baseline `0.108s` 在 `20%` 容差内通过
  - 结论：这批仍然属于“同文件内收尾边界单点化”的高风险安全推进方式；后续如继续，应优先看 iteration history 组装或最终失败收尾这种剩余收尾片段，避免开始跨文件拆分 `IterationEngine`

- 2026-04-06 Batch GO completed
  - `ai/iteration_engine.py` 已把 iteration history 条目组装与候选记录序列化收口到 `_build_iteration_history_entry()` 与 `_serialize_iteration_candidates()`，避免 `run()` 继续在“成功/失败两条分支”里重复内联维护同一份 history payload 结构
  - `tests/test_ai_client_factory.py` 已补 focused guard：helper 会继续只去掉候选记录里的 `code` 字段，并稳定保留 iteration、selected candidate、failures 与 metrics 的既有 history 形状；`tests/test_iteration_engine_quality_gates.py` 与 `tests/test_ai_web_jobs.py` 回归继续覆盖质量门槛和 Web job 编排契约不变
  - 本轮没有改变 iteration 记录结构、没有修改失败分支 payload、没有触碰成功分支 history 选择语义；只是把 `run()` 里的 history 组装边界提炼成单点 helper，继续沿同一高风险主线小步收口
  - 本轮 targeted regression：`python -m pytest tests/test_ai_client_factory.py tests/test_iteration_engine_quality_gates.py tests/test_ai_web_jobs.py -q` -> `21 passed`
  - 文档守卫：`python -m pytest tests/test_documentation_contracts.py -q` -> `3 passed`
  - 必跑验证：在设置 `OFFLINE_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\offline_smoke_tmp` 后执行 `python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`
  - 性能 smoke：在设置 `PERF_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\perf_smoke_tmp`、`PERF_SMOKE_OUTPUT_ROOT=C:\Users\11705\.codex\memories\perf_smoke_output` 后执行 `python tools/perf_smoke.py` -> `compare=0.074s`，相对 baseline `0.108s` 在 `20%` 容差内通过
  - 结论：这批仍然属于“同文件内 history 收口”的安全推进方式；后续若继续，应优先看最终失败收尾或候选执行记录构造这类剩余片段，避免抽象扩散到 `IterationEngine` 之外

- 2026-04-06 Batch GP completed
  - `ai/iteration_engine.py` 已把最终失败收尾里的 metadata 更新、`run_meta.json` 写盘与 `IterationResult` 构造收口到 `_build_failed_run_result()`，避免 `run()` 继续直接维护这段失败终态收尾逻辑
  - `tests/test_ai_client_factory.py` 已补 focused guard：helper 会继续把 `meta.extra.status/best_iteration/best_metrics` 更新为失败终态，并稳定返回 `success=False`、`final_strategy_path=None` 的 `IterationResult`；`tests/test_iteration_engine_quality_gates.py` 与 `tests/test_ai_web_jobs.py` 回归继续覆盖质量门槛和 Web job 编排契约不变
  - 本轮没有改变失败打印顺序、没有修改 best-metrics 口径、没有触碰最终失败返回结构；只是把 `run()` 里的最终失败收尾边界提炼成单点 helper，继续沿同一高风险主线小步收口
  - 本轮 targeted regression：`python -m pytest tests/test_ai_client_factory.py tests/test_iteration_engine_quality_gates.py tests/test_ai_web_jobs.py -q` -> `22 passed`
  - 文档守卫：`python -m pytest tests/test_documentation_contracts.py -q` -> `3 passed`
  - 必跑验证：在设置 `OFFLINE_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\offline_smoke_tmp` 后执行 `python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`
  - 性能 smoke：在设置 `PERF_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\perf_smoke_tmp`、`PERF_SMOKE_OUTPUT_ROOT=C:\Users\11705\.codex\memories\perf_smoke_output` 后执行 `python tools/perf_smoke.py` -> `compare=0.076s`，相对 baseline `0.108s` 在 `20%` 容差内通过
  - 结论：这批仍然属于“同文件内失败收尾单点化”的安全推进方式；后续若继续，应重点评估候选执行记录构造是否还有足够收益，若只剩更细碎的 record 拼装，就要警惕开始逼近抽象噪音区

- 2026-04-06 Batch GQ completed
  - `ai/iteration_engine.py` 已把候选执行阶段各类 record 字典装配收口到 `_build_candidate_record()`，避免 `run()` 继续分别内联维护 generation/validation/backtest/quality-gate/ok 五类候选记录的 payload 形状
  - `tests/test_ai_client_factory.py` 已补 focused guard：helper 会继续在最小错误场景下只保留必要字段，并在完整成功场景下稳定保留 `temperature/metrics/diagnostics/constraints_met/failures/strategy_path/code` 等既有字段；`tests/test_iteration_engine_quality_gates.py` 与 `tests/test_ai_web_jobs.py` 回归继续覆盖质量门槛和 Web job 编排契约不变
  - 本轮没有改变各类候选状态名、没有修改 payload 字段语义、没有触碰 history 序列化结果；只是把 `run()` 里的候选 record 构造边界提炼成单点 helper，继续沿同一高风险主线小步收口
  - 本轮 targeted regression：`python -m pytest tests/test_ai_client_factory.py tests/test_iteration_engine_quality_gates.py tests/test_ai_web_jobs.py -q` -> `23 passed`
  - 文档守卫：`python -m pytest tests/test_documentation_contracts.py -q` -> `3 passed`
  - 必跑验证：在设置 `OFFLINE_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\offline_smoke_tmp` 后执行 `python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`
  - 性能 smoke：在设置 `PERF_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\perf_smoke_tmp`、`PERF_SMOKE_OUTPUT_ROOT=C:\Users\11705\.codex\memories\perf_smoke_output` 后执行 `python tools/perf_smoke.py` -> `compare=0.077s`，相对 baseline `0.108s` 在 `20%` 容差内通过
  - 结论：这批仍然处在“同文件内 payload 单点化”的可控区间；但再往下若只剩更零碎的 record/print 样板，收益会迅速下降，后续需要比前几批更谨慎判断是否值得继续

- 2026-04-06 Batch GR completed
  - 已切换到新的高风险主线：`backtest/engine_batch_worker.py` 全局 worker 状态面；worker 模块已把全局 `_BATCH_WORKER_PARAMS` 的读取守卫收口到 `_require_batch_worker_params()`，并把 `_run_batch_single_stock_worker()` 的参数转发边界收口到 `_build_batch_worker_run_kwargs()`，避免 worker runtime 判定与单票执行继续直接散落读取同一份全局 params 映射
  - `tests/test_batch_session_cache.py` 已补 focused guard：helper 会在 worker params 缺失时稳定抛出初始化错误，并继续完整转发 `strategy_module_name/spec/price_cache/stock_industry_map` 等既有 worker 调用参数；`tests/test_engine_batch_support.py` 回归继续覆盖并发 guard 契约不变
  - 本轮没有改变 shared proxy 复用、没有修改 strategy reset 规则、没有触碰单票回测执行语义；只是把 `engine_batch_worker` 里的全局状态访问与参数转发边界提炼成单点 helper，作为这条高风险主线的第一批
  - 本轮 targeted regression：`python -m pytest tests/test_batch_session_cache.py -q -k "require_batch_worker_params or build_batch_worker_run_kwargs or build_batch_worker_params or build_batch_worker_runtime_key or resolve_worker_price_cache_state or init_batch_worker or ensure_batch_worker_runtime or worker_shared_price_cache_proxy_reuses_slice or worker_df_cache_limit_scales_with_universe_size or build_parallel_worker_cfg_normalizes_strategy_specific_paths"` -> `15 passed, 35 deselected`；`python -m pytest tests/test_engine_batch_support.py -q` -> `23 passed`
  - 文档守卫：`python -m pytest tests/test_documentation_contracts.py -q` -> `3 passed`
  - 必跑验证：在设置 `OFFLINE_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\offline_smoke_tmp` 后执行 `python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`
  - 性能 smoke：在设置 `PERF_SMOKE_TMP_ROOT=C:\Users\11705\.codex\memories\perf_smoke_tmp`、`PERF_SMOKE_OUTPUT_ROOT=C:\Users\11705\.codex\memories\perf_smoke_output` 后执行 `python tools/perf_smoke.py` -> `compare=0.077s`，相对 baseline `0.108s` 在 `20%` 容差内通过
  - 结论：这是 `engine_batch_worker` 高风险线的起始批次；当前收益来自先冻结全局 worker params 的读取与参数转发契约，同时严格不碰单票执行语义，后续如继续应只沿剩余全局状态访问片段小步收口

- 2026-04-06 Batch GS completed
  - `backtest/engine_batch_worker.py` 已把 worker runtime 切换中的 strategy reset/load/writeback 收口到 `_resolve_batch_worker_strategy_state()` 与 `_apply_batch_worker_runtime_state()`，避免 `_ensure_batch_worker_runtime()` 继续同时内联维护旧 runtime 清理、策略加载与 `_BATCH_WORKER_STRATEGY_KEY` 写回
  - `tests/test_batch_session_cache.py` 已补 focused guard：helper 会在无模块场景下继续复用既有 `trade_func`，并在 runtime 切换时稳定先 reset 旧 strategy、再加载新 strategy 且写回新的 runtime key；`tests/test_engine_batch_support.py` 回归继续覆盖并发 guard 契约不变
  - 本轮没有改变 shared proxy 复用、没有修改 strategy reset 契约、没有触碰单票回测执行语义；只是把 `engine_batch_worker` 里剩余最集中的 runtime 状态切换片段继续提炼成单点 helper
  - 本轮 targeted regression：`python -m pytest tests/test_batch_session_cache.py -q -k "resolve_batch_worker_strategy_state or apply_batch_worker_runtime_state or require_batch_worker_params or build_batch_worker_run_kwargs or build_batch_worker_params or build_batch_worker_runtime_key or resolve_worker_price_cache_state or init_batch_worker or ensure_batch_worker_runtime or worker_shared_price_cache_proxy_reuses_slice or worker_df_cache_limit_scales_with_universe_size or build_parallel_worker_cfg_normalizes_strategy_specific_paths"` -> `17 passed, 35 deselected`；`python -m pytest tests/test_engine_batch_support.py -q` -> `23 passed`
  - 文档守卫：`python -m pytest tests/test_documentation_contracts.py -q` -> `3 passed`
  - 必跑验证：`python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`
  - 性能 smoke：`python tools/perf_smoke.py` -> `compare=0.083s`，相对 baseline `0.108s` 在 `20%` 容差内通过
  - 结论：这是 `engine_batch_worker` 高风险线的第二批；当前收益来自把 runtime 切换契约继续单点化，同时仍然严格不碰并发框架层与单票执行语义

- 2026-04-06 Batch GT completed
  - 已切换到新的高风险主线：`backtest/allocation/allocator.py` 热路径约束收口；allocator 模块已把候选股票的 `price_meta + hard-rule + segment_end` 预检链收口到 `_resolve_assignable_segment()`，避免 `_try_assign_slot_from_signals()` 继续直接串写缺行情、`no_next_bar`、`check_meta()` 与 `seg_end < idx` 这整段候选预检分支
  - `tests/test_allocator_progress.py` 已补 focused guard：helper 会在成功场景下稳定返回 `seg_end/warn_reason`，在 hard-rule 拒绝时透传 `limit_locked`，并继续把非法 segment end 降级为 `missing_price` skip；allocator 集成回归继续覆盖 group-cap、slot assignment、window end 与 cash contract 不变
  - 本轮没有改变 `check_meta()` / `check_group()` fast path、没有新增约束层/manager 层、没有修改 group-cap 语义、slot assignment 顺序或 segment 写回行为；只是把 allocator 主循环里仍然偏长的一段候选预检链继续提炼成单点 helper
  - 本轮 targeted regression：`python -m pytest tests/test_allocator_progress.py tests/test_allocator_group_cap.py tests/test_allocator_empty_reentry_mode.py tests/test_allocator_slot_assignment_mode.py tests/test_trading_allocator_basic.py tests/test_window_end_next_open.py tests/test_slot_cash_regressions.py -q` -> `37 passed`
  - 文档守卫：`python -m pytest tests/test_documentation_contracts.py -q` -> `3 passed`
  - 必跑验证：`python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`
  - 性能 smoke：`python tools/perf_smoke.py` -> `compare=0.097s`，相对 baseline `0.108s` 在 `20%` 容差内通过
  - 结论：这是 allocator 高风险线的第一批；当前收益来自把热路径候选预检链单点化，同时 perf 仍在安全区，但后续继续推进时必须保持“小步、只收口明显重复边界”的节奏

- 2026-04-06 Batch GU completed
  - `backtest/allocation/allocator.py` 已把候选成功写回后的 group-cap 状态更新收口到 `_apply_assigned_candidate()`，避免 `_try_assign_slot_from_signals()` 继续同时维护 segment 写回、`group_assign_count` 递增与 relax 回补计数这组成功路径副作用
  - `tests/test_allocator_progress.py` 已补 focused guard：helper 会在 group-cap 开启时稳定更新 `group_assign_count` 并返回 relax 计数增量，在 group-cap 关闭时继续只写 segment、不污染分组计数；allocator 集成回归继续覆盖 strict/relax 行为与 slot/cash/window contract 不变
  - 本轮没有改变 `check_meta()` / `check_group()` fast path、没有新增约束层/manager 层、没有修改 group-cap strict/relax 语义、slot assignment 顺序或 segment 写回结果；只是把 allocator 成功路径里剩余的一段副作用写回继续提炼成单点 helper
  - 本轮 targeted regression：`python -m pytest tests/test_allocator_progress.py tests/test_allocator_group_cap.py tests/test_allocator_empty_reentry_mode.py tests/test_allocator_slot_assignment_mode.py tests/test_trading_allocator_basic.py tests/test_window_end_next_open.py tests/test_slot_cash_regressions.py -q` -> `39 passed`
  - 文档守卫：`python -m pytest tests/test_documentation_contracts.py -q` -> `3 passed`
  - 必跑验证：`python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`
  - 性能 smoke：`python tools/perf_smoke.py` 复跑后 `compare=0.081s`，相对 baseline `0.108s` 在 `20%` 容差内通过
  - 结论：这是 allocator 高风险线的第二批；当前收益来自把成功写回与 group-cap 计数契约继续单点化，但 perf 波动已提醒后续必须避免再把更细碎的热路径片段拆成过多 helper

- 2026-04-06 Batch GV completed
  - `backtest/engine_batch_worker.py` 已把 direct worker 模式下的基础 `trade_func` 固定到 `base_trade_func`，并让 `_resolve_batch_worker_strategy_state()` 在策略模块清空时恢复这条基线函数，避免 runtime 先加载策略后再回退 direct mode 时误复用上一次策略的 `trade_function`
  - `tests/test_batch_session_cache.py` 已补 focused guard：helper 会优先恢复 `base_trade_func` 而不是当前 `trade_func`，并在 runtime key 从模块态切回 direct mode 时继续 reset 旧 strategy 且写回 `strategy=None/trade_func=base_trade_func`；`tests/test_engine_batch_support.py` 回归继续覆盖并发 guard 契约不变
  - 本轮没有改变 shared proxy 复用、没有修改 strategy reset 契约、没有触碰单票回测执行语义；只是把 `engine_batch_worker` 里 direct-mode fallback 的基线函数边界继续冻结成单点状态契约
  - 本轮 targeted regression：`python -m pytest tests/test_batch_session_cache.py -q -k "base_trade_func or resolve_batch_worker_strategy_state or apply_batch_worker_runtime_state or require_batch_worker_params or build_batch_worker_run_kwargs or build_batch_worker_params or build_batch_worker_runtime_key or resolve_worker_price_cache_state or init_batch_worker or ensure_batch_worker_runtime or worker_shared_price_cache_proxy_reuses_slice or worker_df_cache_limit_scales_with_universe_size or build_parallel_worker_cfg_normalizes_strategy_specific_paths"` -> `18 passed, 35 deselected`；`python -m pytest tests/test_engine_batch_support.py -q` -> `23 passed`
  - 文档守卫：`python -m pytest tests/test_documentation_contracts.py -q` -> `3 passed`
  - 必跑验证：`python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`
  - 性能 smoke：`python tools/perf_smoke.py` -> `compare=0.090s`，相对 baseline `0.108s` 在 `20%` 容差内通过
  - 结论：这是本轮 `engine_batch_worker` 返扫批次；收益集中在冻结“策略态 -> direct mode”回退时的正确基线函数，不再继续扩展并发状态抽象

- 2026-04-06 Batch GW completed
  - 已切换到新的高风险主线：`backtest/signal/processor.py` 时序过滤兼容边界收口；signal processor 已把指数择时的“预计算 `time_ok` 复用 / strategy fallback 解析 / `apply_timing_filter()` 调用”收口到 `_resolve_index_timing_mask()`，避免 `_prepare_buy_signal_pool()` 继续直接串写这段时序过滤兼容分支
  - `tests/test_signal_processor_topn.py` 已补 focused guard：helper 会在已有 `time_ok` 列时继续跳过 `resolve_strategy()`，并在缺少 `time_ok` 时稳定解析策略、调用 `apply_timing_filter()` 且把解析出的 strategy 对象回传给后续板块过滤链复用；既有 signal processor 集成回归继续覆盖 TopN、precheck 与额外列契约不变
  - 本轮没有改变 `time_ok` 复用语义、没有新增 facade/pipeline 层、没有修改 TopN 排序口径、信号预检或后续 `board_time_ok` 过滤行为；只是把 signal processor 里最直接的一段 index timing fallback 分支提炼成单点 helper
  - 本轮 targeted regression：`python -m pytest tests/test_signal_processor_topn.py tests/test_signal_precheck.py tests/test_signal_payload_extra_columns.py tests/test_topn_signal_segments.py tests/test_no_signals.py -q` -> `21 passed`
  - 固定切片核验：`python tools/check_topn_slice.py --date 2025-05-16 --top 10` -> `Rows for 2025-05-16: 9`
  - 必跑验证：`python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`
  - 性能 smoke：`python tools/perf_smoke.py` -> `compare=0.089s`，相对 baseline `0.108s` 在 `20%` 容差内通过
  - 结论：这是 `signal/processor` 高风险线的起始批次；当前收益来自把 index timing 兼容路径单点化，同时仍然严格不碰 TopN 主排序与板块过滤语义

- 2026-04-06 Batch GX completed
  - 已切换到新的高风险主线：`backtest/netvalue/positions.py` 净值/成本收尾边界收口；`positions.py` 已把 next-open / signal-close 两条收益链共用的“成本率写回 + trade_return 成本近似修正”收口到 `_apply_position_costs()`，避免 `add_position_and_returns()`、`add_position_and_returns_close()` 与 `add_position_and_returns_close_auto()` 继续分别维护同一段成本收尾逻辑
  - `tests/test_trade_return_consistency.py` 已补 focused guard：helper 在成本关闭时会稳定 short-circuit 且不生成 `cost_rate`，在成本开启时会继续一致地重算 `daily_return/net_value/trade_return`；既有 next-open / close-jit / window-end / merge 回归继续覆盖净值与成本汇总契约不变
  - 本轮没有改变净值曲线语义、没有新增 facade/pipeline 层、没有修改 trade_return 口径、JIT/非 JIT 路径或成本汇总规则；只是把 netvalue 主链里重复的成本收尾片段提炼成单点 helper
  - 本轮 targeted regression：`python -m pytest tests/test_trade_return_consistency.py tests/test_net_value_positions_next_open.py tests/test_net_value_positions_close_jit.py tests/test_window_end_next_open.py tests/test_segment_order.py tests/test_net_value_merge.py -q` -> `20 passed`
  - 固定切片核验：`python tools/check_topn_slice.py --date 2025-05-16 --top 10` -> `Rows for 2025-05-16: 9`
  - 必跑验证：`python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`
  - 性能 smoke：`python tools/perf_smoke.py` 首次受噪声影响超线，复跑后 `compare=0.087s`，相对 baseline `0.108s` 在 `20%` 容差内通过
  - 结论：这是 `netvalue/positions` 高风险线的起始批次；当前收益来自把成本收尾契约单点化，同时继续保持净值主链与成本汇总结果稳定

- 2026-04-06 Batch GY completed
  - `backtest/netvalue/positions.py` 已把 `cost_summary` attrs 写回边界收口到 `_attach_cost_summary()`，避免 `add_position_and_returns_cash()` 与 `add_position_and_returns_close_auto()` 继续重复维护“取末值净值 + 组装 summary dict + 写回 attrs”这段成本汇总收尾逻辑
  - `tests/test_trade_return_consistency.py` 已补 focused guard：helper 会稳定记录 `buy_cnt/sell_cnt`、pre/post net value、cost_drag 与 `cost_rate_sum`，保持既有成本汇总口径不变；既有 next-open / close-jit / window-end / merge 回归继续覆盖净值与成本汇总契约不变
  - 本轮没有改变净值曲线语义、没有新增 facade/pipeline 层、没有修改 trade_return 口径、JIT/非 JIT 路径或成本汇总规则；只是把 netvalue 主链里下一段重复的成本 summary 收尾片段提炼成单点 helper
  - 本轮 targeted regression：`python -m pytest tests/test_trade_return_consistency.py tests/test_net_value_positions_next_open.py tests/test_net_value_positions_close_jit.py tests/test_window_end_next_open.py tests/test_segment_order.py tests/test_net_value_merge.py -q` -> `21 passed`
  - 必跑验证：`python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`
  - 性能 smoke：`python tools/perf_smoke.py` 首次受噪声影响超线，复跑后 `compare=0.096s`，相对 baseline `0.108s` 在 `20%` 容差内通过
  - 结论：这是 `netvalue/positions` 高风险线的第二批；当前收益来自把成本 summary 契约继续单点化，但 perf 噪声已提醒后续只应继续做同级、非热循环内部的小边界收口

- 2026-04-06 Batch GZ completed
  - `backtest/netvalue/positions.py` 已把从 `buy_price/sell_price` 反推执行标记的共享边界收口到 `_infer_exec_flags_from_trade_prices()`，避免 `_infer_exec_flags_close()` 与 `_infer_exec_flags_next_open()` 继续分别维护同一段价格列存在性与 `notna()` 推断逻辑
  - `tests/test_trade_return_consistency.py` 已补 focused guard：helper 会稳定从价格列返回布尔执行标记，并在缺少价格列时返回 `None`；既有 next-open / close-jit / window-end / merge 回归继续覆盖后续方向/持仓回退契约不变
  - 本轮没有改变净值曲线语义、没有新增 facade/pipeline 层、没有修改 trade_return 口径、JIT/非 JIT 路径或成本汇总规则；只是把 netvalue 主链里下一段重复的执行标记边界提炼成单点 helper
  - 本轮 targeted regression：`python -m pytest tests/test_trade_return_consistency.py tests/test_net_value_positions_next_open.py tests/test_net_value_positions_close_jit.py tests/test_window_end_next_open.py tests/test_segment_order.py tests/test_net_value_merge.py -q` -> `23 passed`
  - 必跑验证：`python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`
  - 性能 smoke：`python tools/perf_smoke.py` -> `compare=0.118s`，相对 baseline `0.108s` 仍在 `20%` 容差内通过
  - 结论：这是 `netvalue/positions` 高风险线的第三批；当前收益仍然清晰，但继续往下如果只剩更细碎的推断样板，就已经逼近过度设计边界

- 2026-04-06 Batch HA completed
  - `backtest/signal/processor.py` 已把 `board_time_ok` 的“单板块预计算复用 / 多板块 strategy fallback / 缺少 `build_board_time_ok` 时回退并告警”边界收口到 `_resolve_board_timing_runtime()`，避免 `_apply_board_filters()` 继续直接维护这段板块时序兼容分支
  - `tests/test_signal_processor_topn.py` 已补 focused guard：helper 会在单板块预计算场景下继续跳过 `resolve_strategy()`，并在多板块但策略缺少 builder 时稳定解析 strategy、输出告警并回退到预计算 `board_time_ok`；既有 signal processor 集成回归继续覆盖 TopN、precheck 与额外列契约不变
  - 本轮没有改变 `board_time_ok` 复用语义、没有新增 facade/pipeline 层、没有修改 TopN 排序口径、信号预检或板块过滤结果；只是把 signal processor 里下一段 board timing fallback 分支提炼成单点 helper
  - 本轮 targeted regression：`python -m pytest tests/test_signal_processor_topn.py tests/test_signal_precheck.py tests/test_signal_payload_extra_columns.py tests/test_topn_signal_segments.py tests/test_no_signals.py -q` -> `23 passed`
  - 固定切片核验：`python tools/check_topn_slice.py --date 2025-05-16 --top 10` -> `Rows for 2025-05-16: 9`
  - 必跑验证：`python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`
  - 性能 smoke：`python tools/perf_smoke.py` -> `compare=0.128s`，相对 baseline `0.108s` 仍在 `20%` 容差内通过
  - 结论：这是 `signal/processor` 的返扫批次；当前收益集中在冻结 board timing 兼容边界，同时继续不触碰 TopN 主排序与板块过滤语义

- 2026-04-06 Batch HB completed
  - 已切换到新的高风险主线：`strategies/strategy_loader.py` 安全与静态校验边界收口；`strategy_loader.py` 已把 `ALLOW_UNSAFE_STRATEGY_PATH` 解析收口到 `_allow_unsafe_strategy_path_enabled()`，并把仓库内路径判定收口到 `_is_repo_scoped_strategy_path()` / `_is_path_within_root()`；路径安全检查不再依赖脆弱的字符串前缀匹配，避免 sibling 目录仅因共享前缀而被误判为仓库内路径
  - `validate_strategy()` 现已补显式 `STRATEGY_META` 类型守卫：静态契约校验会先要求 `STRATEGY_META` 为 `dict`，避免损坏策略模块把 `None`/其他类型带进后续字段校验时报出不稳定异常；`tests/test_strategy_loader_contract.py` 已补 focused guard 覆盖 sibling 路径拒绝与非 dict meta 报错
  - 本轮没有改变动态加载入口、没有新增 facade/plugin 层、没有修改外部路径 opt-in 语义，也没有把行为级验证塞回 loader；只是把 strategy loader 里安全判定与静态 meta 守卫边界提炼成单点 helper
  - 本轮 targeted regression：`python -m pytest tests/test_strategy_loader_contract.py tests/test_import_boundaries.py tests/test_tool_entrypoints.py -q` -> `47 passed`
  - 必跑验证：`python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`
  - 性能 smoke：`python tools/perf_smoke.py` -> `compare=0.127s`，相对 baseline `0.108s` 仍在 `20%` 容差内通过
  - 结论：这是 `strategy_loader` 高风险线的起始批次；当前收益来自把路径安全与静态 meta 契约固定下来，同时继续保持 loader 轻量、不回流行为级验证

- 2026-04-06 Batch HC completed
  - `strategies/strategy_loader.py` 已把 `use_index_timing` / `use_board_timing` 的静态导出契约前移到加载期：当 `STRATEGY_META` 显式启用 timing 开关时，loader 现在会立刻要求策略提供可调用的 `build_time_ok` / `build_board_time_ok`，避免缺失 builder 的策略拖到 signal processor 阶段才以运行时错误暴露
  - `tests/test_strategy_loader_contract.py` 已补 focused guard：缺少 `build_time_ok` 的 index timing 策略、以及缺少 `build_board_time_ok` 的 board timing 策略，都会在 `load_strategy()` 阶段稳定失败并给出直接指向缺失导出的错误信息；import-boundary 与 tool entrypoint 回归继续覆盖 loader 周边轻量边界不变
  - 本轮没有改变动态加载入口、没有新增 facade/plugin 层、没有修改路径 opt-in 语义，也没有执行 builder 或把行为级验证塞回 loader；只是把 timing 相关的静态导出契约继续冻结到加载期
  - 本轮 targeted regression：`python -m pytest tests/test_strategy_loader_contract.py tests/test_import_boundaries.py tests/test_tool_entrypoints.py -q` -> `49 passed`
  - 文档守卫：`python -m pytest tests/test_documentation_contracts.py -q` -> `3 passed`
  - 必跑验证：`python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`
  - 性能 smoke：`python tools/perf_smoke.py` 首次受冷启动噪声影响超线，复跑后 `compare=0.104s`，相对 baseline `0.108s` 在 `20%` 容差内通过
  - 结论：这是 `strategy_loader` 高风险线的一次小返扫；收益在于把“缺 builder 但启用了 timing”的明显坏模块更早失败，同时仍保持 loader 轻量

- 2026-04-07 strategy_loader line archived
  - 到 `Batch HB` / `Batch HC` 为止，这条线已经把路径安全、`STRATEGY_META` 类型守卫和 timing builder 静态契约收口到当前最合适的位置；再继续提炼，大概率会把 loader 推向更重的验证职责
  - 因此本线在这里停住：后续不再继续沿着 `strategy_loader` 扩静态规则、helper 或 façade；剩余更大的策略模板、行为验证和生成链耦合问题继续保留在计划中，等待新的主线单独处理

- 2026-04-07 Batch HD completed
  - 已切换到新的高风险主线：`ai/iteration_engine.py` 单文件编排债；`IterationEngine` 已把候选代码的静态校验收口到 `_validate_generated_strategy_code()`，并把候选回测产物写盘与诊断 feedback 提取分别收口到 `_persist_candidate_backtest_artifacts()`、`_collect_diagnostic_feedback()`，避免 `run()` 继续直接串写安全校验、结构校验、metrics/diagnostics 落盘与 `feedback_lines` 过滤
  - `tests/test_ai_client_factory.py` 已补 focused guard：helper 会继续透传 strategy security 的 `source`，在 `static_validate=False` 时跳过结构校验，稳定写出 `metrics.json/diagnostics.json`，并过滤空白诊断反馈条目；`tests/test_iteration_engine_quality_gates.py` 与 `tests/test_ai_web_jobs.py` 回归继续覆盖质量门槛与 Web job 契约不变
  - 本轮没有改变候选生成、回测执行、质量门槛、约束判断、history 结构或最终成功策略落盘语义；只是把 `IterationEngine.run()` 里剩余三段清晰但彼此独立的 orchestration 边界继续提炼成单点 helper
  - 本轮 targeted regression：`python -m pytest tests/test_ai_client_factory.py tests/test_iteration_engine_quality_gates.py tests/test_ai_web_jobs.py -q` -> `27 passed`
  - 文档守卫：`python -m pytest tests/test_documentation_contracts.py -q` -> `3 passed`
  - 必跑验证：`python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`
  - 性能 smoke：`python tools/perf_smoke.py` 首次受冷启动噪声影响超线，复跑后 `compare=0.114s`，相对 baseline `0.108s` 在 `20%` 容差内通过
