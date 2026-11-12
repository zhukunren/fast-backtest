# 作者验收与显式正式验证

Status: canonical reference

普通 generated 策略迭代使用固定的真实目标回测；不把 scaffold、独立 draft check、性能 smoke、
campaign 或 promotion 加成每轮前置步骤。需要定位问题时可查询合同、执行 `check`、
`compile --module ... --json` 或 `--panel-debug-stock`。

修改模板、scaffold、作者能力、公共 API、静态检查或作者文档时，按仓库验证规划器执行定向测试、
完整 `tools/llm_authoring_gate.py` 与 quick 性能诊断。该门禁持续覆盖所有 canonical 命令、
rule/factor/panel、结构化产物及真实离线引擎链。完整覆盖率、类型、前端和 release 由 required CI/正式流程负责。
quick 只证明测量链能运行，不证明正式性能非回退。规划入口见 [验证路由](../../../docs/CHANGE_RECIPES.md)。

`tools/authoring_capability_eval.py` 是显式真实模型工程验收：任务选择能力、按需读取详情、生成源码、
审核后 canonical 回测、根据真实反馈修复。模型请求和执行分开，失败轮次保留。合成数据上的通过
不代表收益优势、所有组合覆盖或完整自主工具调用验收；默认门禁不触发模型调用。

同一工具的 `autonomous` phase 使用文件/shell 工具完成真实 CLI 闭环，场景为 complex_signal、
repair_invalid、repair_unmet 和 missing_inputs。它保存源码/输入指纹、真实工具事件和失败记录，
检查固定条件、回测预算与首次达标停止，并由控制器重放最终源码。完整命令与证据边界见
[复杂迭代案例](complex_iteration.md)。结构化生成与自主调用的验收结果分别记录。
独立能力模板由注册能力和共享脚手架组件生成；门禁递归覆盖源码、加载合同和生成一致性。
自主子进程显式固定 workspace-write 和 approval_policy=never；Windows 同时选用已配置的 elevated 沙箱。
这样在忽略用户配置、使用新工作区时也不依赖项目的默认信任状态，沙箱边界继续生效。
若机器尚未完成 Windows 沙箱配置，先完成受支持的系统设置；权限错误仍计为环境阻断。
自主工程验收明确要求每个场景至少调用一次 contract 核验输入，包含已有候选的修复场景；
该检查项不改变普通作者工作流的按需查询规则。未满足检查项的历史尝试保留为失败。

## 正式验证

用户明确要求 promotion、sealed validation 或正式研究时，再读
[正式研究工作流](../../../docs/agent/CODEX_ONLY_WORKFLOW.md)、
[验证协议](../../../docs/validation/strategy_validation.md) 和
[写入/晋级边界](../../../docs/agent/STRATEGY_PROMOTION_BOUNDARIES_2026-04-22.md)。
普通首次有效达标不自动进入上述流程。参数量纲和圆整见 [参数](parameters.md)。

当策略需要进入 Web 库或作为新策略集合交付时，必须启用 `--enforce-independence`。门禁拒绝
完成策略命名空间（`builtin`、`generated`、`validated`、`web.strategy_library`）导入，要求
`STRATEGY_META.independence.signal_family` 唯一且 `research_basis=raw_market_data`，并把目标源码
与仓库中既有 canonical/Web 参考的归一化信号 AST 相似度限制在 0.92 以下；参数改名或阈值微调
不能绕过该规则。使用本任务实际提供的原始输入自行构造信号逻辑，不复用成品策略公式；
这不把合法的额外源字段限制为 OHLCV/amount 白名单。

归一化信号逻辑 token 由 `strategies.independence` 统一提供，静态独立性检查和 Web owner drift 审计共享
同一个实现。Web logic drift 必须在 `config/web_strategy_drift_dispositions.json` 中明确保留、合并或退役，
不会自动用 canonical 源覆盖目录内 owner。

`validate_strategy_module()`、`probe_strategy_behavior()` 和 runtime preflight 均从
`strategies.api` 暴露。不存在第二套 spec validator 或可选 loader fallback。
