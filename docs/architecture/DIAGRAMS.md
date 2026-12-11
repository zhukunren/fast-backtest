# 项目架构图与函数调用关系图

**更新日期**: 2026-09-04

本文用 Mermaid 维护主项目当前运行结构的可视化视图。图中的模块和函数以
[`CURRENT_ARCHITECTURE.md`](./CURRENT_ARCHITECTURE.md) 及当前源码为准。

图示范围是稳定入口到主要运行时 owner 的核心链路，不展开每个内部 helper、指标函数和测试调用，
因此它不是全量 AST call graph。虚线表示开发、CI 或维护工具对产品模块的验证/操作关系，不表示产品
运行时反向依赖 `tools/`。

## 项目架构图

```mermaid
flowchart LR
    operator["操作者 / CI"]
    browser["浏览器 / Web 客户端"]

    subgraph ENTRY["入口层"]
        main["main.py\nV1 CLI 入口"]
        frontend["web/frontend/\nVue 3 + Vite"]
        tools["tools/\nCLI / 验证 / 维护"]
    end

    subgraph APP["应用与服务层"]
        app["src/app/\nSession 编排与运行协议"]
        web_api["web/\nFlask composition + API"]
        web_runtime["Web catalog / runtime\ncache / export"]
        factor["factor_runtime/\nquant_runtime/\n只读研究面"]
    end

    subgraph DOMAIN["V1 回测域"]
        strategies["strategies/\nAPI / loader / descriptor"]
        strategy_impl["strategy_library/\n具体 V1 策略 owner"]
        orchestration["src/backtest/orchestration/\n模式路由与 SignalDecisionPipeline"]
        panel["src/backtest/panel_native/\nsealed panel / arrays / selection"]
        decisions["src/backtest/decisions/\nDecisionBatch / TargetWeightDecision"]
        engines["src/backtest/engines/\n冻结 EngineCatalog + 六个内置 preset"]
        allocation["src/backtest/allocation/\ntrade segments"]
        broker["src/backtest/broker/\norders / fills / ledger"]
        static_alloc["src/backtest/allocation/static.py\n目标权重执行"]
        netvalue["src/backtest/netvalue/\n现金 / 持仓 / NAV"]
        evaluation["src/backtest/evaluation/ + reporting/\n评估与结果投影"]
        result["src/backtest/result/\nschema-v2 RunResult"]
        artifacts["src/backtest/artifacts/\n生成、校验与发布"]
    end

    subgraph FOUNDATION["基础与数据层"]
        config["config/\nAppConfig / session scope"]
        core["src/core/\ncontracts / invariants / logging"]
        data["data/\n行情 panel / PIT / calendar"]
        trading["src/trading/\n市场规则与 guardrails"]
        storage["Parquet / SQLite / output\n本地数据与运行产物"]
    end

    operator --> main
    operator --> tools
    browser --> frontend
    frontend -->|HTTP API| web_api

    main --> app
    web_api --> web_runtime
    web_runtime -->|统一 V1 session facade| app
    web_api --> factor
    web_runtime --> artifacts

    app --> config
    app --> strategies
    app --> orchestration
    strategy_impl -->|实现公共策略合同| strategies
    strategies --> core

    orchestration --> data
    orchestration --> panel
    orchestration --> decisions
    orchestration --> engines
    panel --> core
    data --> panel
    data --> core
    engines --> allocation
    engines --> broker
    engines --> static_alloc
    engines --> netvalue
    engines --> evaluation
    allocation --> netvalue
    broker --> netvalue
    static_alloc --> netvalue
    evaluation --> result
    orchestration --> result
    result --> artifacts

    app --> core
    orchestration --> core
    engines --> core
    web_api --> config
    web_api --> core
    trading --> core
    data --> storage
    artifacts --> storage

    tools -. "静态检查 / 回归 / 数据维护" .-> app
    tools -.-> data
    tools -.-> artifacts

    classDef entry fill:#e8f1fb,stroke:#3973a5,color:#102a43;
    classDef service fill:#eef7ed,stroke:#4d8b57,color:#19351d;
    classDef domain fill:#fff4df,stroke:#b27b20,color:#4a3210;
    classDef foundation fill:#f3eefb,stroke:#7652a8,color:#2e1d4b;
    class main,frontend,tools entry;
    class app,web_api,web_runtime,factor service;
    class strategies,strategy_impl,orchestration,panel,decisions,engines,allocation,broker,static_alloc,netvalue,evaluation,result,artifacts domain;
    class config,core,data,trading,storage foundation;
```

### 分层要点

- `main.py` 和 Web API 是两类入口；Web 的策略回测最终进入 `app.backtest_session_service`，不维护第二套 V1 执行引擎。
- `src/app/` 负责配置、策略 descriptor、session 生命周期和结果收口；`src/backtest/orchestration/` 负责模式路由及决策编排。
- `data/` 读取并校验行情，`src/backtest/panel_native/` 将其密封为按行对齐的数组合同；策略只通过 `strategies/` 公共合同提供特征和信号。
- `src/backtest/engines/` 从冻结 EngineCatalog 组合 engine preset（默认含六个内置预设）；执行、净值、评估、结果和 artifact 是相互分工的 owner。
- `factor_runtime/`、`src/quant_runtime/` 当前是只读研究面，不进入标准 V1 回测生产链；`../engine_v2/` 和 `../engine_v3/` 是独立项目。

## 自动生成的模块依赖图

生成图与模块环审计使用同一份 Python 静态导入图。实线表示至少存在一条 `TYPE_CHECKING` 守卫外的
静态导入，包括延迟导入。虚线表示对应的导入均位于识别到的 `TYPE_CHECKING` 分支中。包级折叠后，
运行引用与类型引用共用一条边时显示实线。模块环审计仍覆盖全部静态导入。
[生成的包级依赖图](./generated_dependency_graph.mmd)

依赖审计同时检查模块图和折叠后的顶层包图。即使各个模块未构成循环，两个包互相依赖也会使审计失败。

重新生成并检查：

```powershell
python tools/generate_dependency_diagram.py
python tools/generate_dependency_diagram.py --check
```

需要展开到单个模块时使用 `--granularity module`；需要 Graphviz 输入时使用 `--dot-out <path>`。

## 函数调用关系图

```mermaid
flowchart TD
    subgraph CLI["CLI 主链"]
        f_main["main.py::main()"] --> f_app["app::run_application()"]
        f_app --> f_config["config::get_config()"]
        f_config --> f_request["SessionRequest::from_config()"]
        f_request --> f_session["app.backtest_session_service::run_backtest_session()"]
    end

    subgraph SESSION["Session bootstrap 与统一执行入口"]
        f_session --> f_build["RuntimeBootstrapService::build_runtime()"]
        f_build --> f_policy["RuntimeBootstrapService::log_execution_policy()"]
        f_policy --> f_validate["RuntimeBootstrapService::validate_and_log_config()"]
        f_validate --> f_registration["engines::engine_registration()"]
        f_registration --> f_requires{"requires_strategy?"}
        f_requires -->|是| f_load_strategy["RuntimeBootstrapService::load_strategy_or_fail()"]
        f_load_strategy --> f_descriptor["strategies.strategy_loader::load_strategy_descriptor()"]
        f_descriptor --> f_contract["validate_strategy()\n+ LoadedStrategyDescriptor.build()"]
        f_contract --> f_log_contract["RuntimeBootstrapService::log_strategy_contract()"]
        f_requires -->|否：fixed_rebalance| f_disabled["_disabled_risk_policy()"]
        f_log_contract --> f_universe["_bind_runtime_universe()"]
        f_disabled --> f_universe
        f_universe --> f_execute["_run_backtest_execution()"]
        f_execute --> f_run["backtest.orchestration::run_backtest()"]
        f_run --> f_context["create_backtest_context()"]
        f_context --> f_orchestrator["BacktestOrchestrator(...)\n+ _validate_route()"]
        f_orchestrator --> f_run_locked["BacktestOrchestrator::run()\n+ _run_locked()"]
        f_run_locked --> f_mode{"mode / decision kind"}
    end

    subgraph MODES["模式分支"]
        f_mode -->|single| f_single["mode_runners::run_single()"]
        f_single --> f_single_runner["backtest.runners.single::run_single_stock()"]
        f_single_runner --> f_single_result["SinglePayload"]

        f_mode -->|配置目标权重| f_fixed["mode_runners::run_fixed_rebalance()"]
        f_fixed --> f_target["fixed_rebalance_runner::build_target_weight_decision()"]
        f_target --> f_engine["BacktestOrchestrator::_run_engine()\n+ compose_engine().run()"]

        f_mode -->|策略目标权重| f_dynamic_mode["mode_runners::run_dynamic_target_weight()"]
        f_dynamic_mode --> f_program_weights["build_target_weight_program()"]
        f_program_weights --> f_engine

        f_mode -->|signal: curve / assess| f_signal["BacktestOrchestrator::_run_signal_pipeline()"]
        f_signal --> f_pipeline["SignalDecisionPipeline::run()"]
        f_pipeline --> f_batch["engine_batch::run_backtest_all_stocks()"]
        f_batch --> f_read_panel["data.market_panel::read_price_panel()"]
        f_read_panel --> f_seal["PricePanel.from_frame()"]
        f_seal --> f_program["DecisionProgramExecutor::execute()"]
        f_program --> f_features["compute_features()\n+ FeaturePlan / strategy.compute_features"]
        f_features --> f_signal_stage["execute_signal_stage()"]
        f_signal_stage --> f_market["apply_market_features()\n+ apply_cross_section_transforms()（可选）"]
        f_market --> f_signals["DecisionProgram / strategy.compute_signals"]
        f_signals --> f_selection["panel_native::build_selection()"]
        f_selection --> f_decision["BacktestOrchestrator::_signal_decision()\n+ DecisionBatch"]
        f_decision --> f_engine
        f_curve_projection["result_projection\n+ equity / metrics / artifacts"]
        f_assess_projection["assessment_projection\n+ project_assessment_summary()"]
    end

    subgraph ENGINES["Engine preset 与结果投影"]
        f_engine --> f_preset{"engine preset"}
        f_preset -->|legacy / slot / slot_broker| f_vectorized["VectorizedPreset::run()"]
        f_vectorized --> f_segments["allocation::build_trade_segments()"]
        f_segments --> f_merge["netvalue::merge_net_value_result_from_trading_dfs()"]
        f_merge --> f_vectorized_artifacts["VectorizedExecutionArtifacts\n或 LedgerExecutionArtifacts"]

        f_preset -->|broker| f_broker["BrokerPreset::run()"]
        f_broker --> f_broker_run["broker::run_broker_portfolio()"]
        f_broker_run --> f_ledger["orders / fills / risk ledger\nLedgerExecutionArtifacts"]

        f_preset -->|fixed_rebalance| f_rebalance["FixedRebalancePreset::run()"]
        f_rebalance --> f_static["static_allocation::run_static_allocation_backtest()"]
        f_static --> f_rebalance_artifacts["RebalanceExecutionArtifacts"]

        f_preset -->|target_weight| f_dynamic["TargetWeightPreset::run()"]
        f_dynamic --> f_dynamic_artifacts["策略目标权重 / orders / fills / NAV / intents"]
        f_dynamic_artifacts --> f_engine_result

        f_vectorized_artifacts --> f_engine_result["EngineResult"]
        f_ledger --> f_engine_result
        f_rebalance_artifacts --> f_engine_result
        f_engine_result -->|curve| f_curve_projection
        f_engine_result -->|assess| f_assess_projection
        f_curve_projection --> f_run_result["RunResult / CurvePayload"]
        f_assess_projection --> f_run_result_assess["RunResult / AssessPayload"]
        f_single_result --> f_run_result_single["RunResult / SinglePayload"]
        f_run_result -->|可选输出| f_publish["write_run_result_artifacts()（启用输出时）"]
        f_run_result_assess -->|可选输出| f_publish
        f_run_result_single -->|可选输出| f_publish
    end

    subgraph SESSION_END["Session 收口"]
        f_run_result --> f_diagnostics["BacktestDiagnosticsService::collect_and_write()"]
        f_run_result_assess --> f_diagnostics
        f_run_result_single --> f_diagnostics
        f_diagnostics --> f_summary["RunSummaryService::print_final_summary()"]
        f_summary --> f_complete["_complete_successful_session()\n+ write_completed_metadata()"]
        f_diagnostics -->|Web/关闭摘要打印| f_complete
    end

    subgraph WEB["Web 策略回测汇入同一 session facade"]
        f_submit["web.strategies.routes::_submit_run()"] --> f_start["web.library.queue_runtime::submit_library_backtest()"]
        f_start --> f_batch_web["run_queued_library_task() → LibraryWorkerProcess"]
        f_batch_web --> f_run_single["web.library.runtime::run_library_strategy()"]
        f_run_single --> f_web_execute["web.execution::execute_web_backtest()"]
        f_web_execute --> f_override["run_backtest_session_with_overrides()"]
        f_override --> f_session
    end

    classDef entry fill:#e8f1fb,stroke:#3973a5,color:#102a43;
    classDef session fill:#eef7ed,stroke:#4d8b57,color:#19351d;
    classDef mode fill:#fff4df,stroke:#b27b20,color:#4a3210;
    classDef output fill:#f3eefb,stroke:#7652a8,color:#2e1d4b;
    classDef web fill:#f5eeee,stroke:#9b5555,color:#4b2020;
    class f_main,f_load,f_app,f_deps,f_config entry;
    class f_session,f_build,f_policy,f_validate,f_registration,f_load_strategy,f_descriptor,f_contract,f_log_contract,f_disabled,f_universe,f_execute,f_run,f_context,f_orchestrator,f_run_locked,f_engine session;
    class f_mode,f_single,f_fixed,f_signal,f_pipeline,f_batch,f_program,f_selection,f_decision,f_preset mode;
    class f_single_result,f_vectorized_artifacts,f_ledger,f_rebalance_artifacts,f_engine_result,f_run_result,f_run_result_assess,f_run_result_single,f_publish,f_diagnostics,f_summary,f_complete output;
    class f_submit,f_start,f_batch_web,f_run_single,f_web_execute,f_override web;
```

### 关键合同

1. `curve/assess` 共享完整 panel 信号流水线；`single` 使用 `build_single_signals` 的单票路径；`fixed_rebalance` 直接构造目标权重，不调用策略信号钩子。
2. `DecisionProgramExecutor` 先生成与 sealed panel 行对齐的特征，再在完整 panel 上执行市场/横截面阶段和信号阶段；所有 `compute_signals` 仍在主进程完整 panel 上运行。
3. engine 只接收 `DecisionBatch` 或 `TargetWeightDecision`，通过 `EngineRequest` 返回 `EngineResult`；策略加载、决策构建和执行引擎彼此不通过隐式全局状态传递结果。
4. Web 批量任务可以异步调度，但单策略执行仍经 `execute_web_backtest()` 和 `run_backtest_session_with_overrides()` 汇入同一个 V1 session 生命周期。

## 维护与验证

- 代码入口、模块职责或模式路由变化时，先更新 [`CURRENT_ARCHITECTURE.md`](./CURRENT_ARCHITECTURE.md)，再同步本图中受影响的节点和边。
- 本图不替代依赖环审计；活动 Python import graph 使用 `python tools/audit_dependency_graph.py` 检查。
- 文档索引入口：[`docs/README.md`](../README.md)、[`docs/architecture/README.md`](./README.md)。
