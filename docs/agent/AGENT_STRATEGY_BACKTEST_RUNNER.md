# Agent Strategy Backtest Runner

Status: internal worker reference

作者使用方法和产物解释已经整合到 [作者入口](../../strategies/templates/README.md) 与
[反馈参考](../../strategies/templates/reference/feedback.md)。本页只记录底层 worker 的维护边界。

## 执行链

CLI 与 Web 的可信回测请求由 `app.authoring_worker` 校验选项、输出路径和超时，
并由独立 Python 进程执行 `app.agent_backtest_service`。服务完成源码安全检查、编译、
draft 静态诊断和配置加载，调用 `app.backtest_session_service.run_backtest_session()` 后写出结构化产物。
Web 的隔离候选与固定配置回测通过同一应用服务投影结果。
`tools/agent_strategy_backtest.py` 提供兼容的单候选命令与导入入口。
公共会话请求和准备/计算/发布所有权见 [当前架构](../architecture/CURRENT_ARCHITECTURE.md#session-execution-contract)。

底层 runner 不实现另一套引擎或主动研究 agent。默认策略源位于 generated，诊断用的
`--allow-outside-generated` 是显式例外。敏感 override 拒绝、源码安全、输出根隔离及超时始终有效。
可信本地 worker 不是不可信代码沙箱；Web 候选按其独立隔离边界执行。

参数以 `python tools/codex_strategy.py backtest --help` 为准。worker 的退出码表示运行完成状态，
作者必须继续读取 `run_valid` 和 `targets_met`；失效和缺失产物不能被旧成功结果遮蔽。
产物字段、分层失败类别、建议字段和指标口径只在反馈参考维护。

研究合同与 promotion 只在显式正式验证时进入，见 [正式工作流](CODEX_ONLY_WORKFLOW.md)。
调用方不能通过自行拼接环境变量、临时配置或另一个协议绕过 canonical 入口。
