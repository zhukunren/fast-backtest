# 可维护性改造保留/延期执行计划（2026-04-03）

本文件替代 2026-04 那组“大而全”改造规划，作为当前唯一生效的精简执行版本。

核心目标只有一条：

- 在不降低性能的前提下，持续提升可读性、可维护性、可扩展性，为后续重构留出清晰边界。

当前结论：

- 保留低风险、可验证、能直接改善代码理解成本的改造。
- 延期高抽象、高框架化、会明显增加复杂度的改造。
- 热路径与主执行链优先保持稳定，不为“看起来更分层”而新增层级。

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
  - `tools/evaluate_factor.py` 已改为通过私有 loader 在运行时解析 `config` 与 `factorlab` 依赖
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
