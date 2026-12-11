# 架构验证边界

- 架构：`test_import_boundaries.py`、`test_layer_ownership_boundaries.py`、
  `test_panel_native_contracts.py`、`test_panel_native_index.py`、`test_panel_native_selection.py`、
  `test_panel_native_quote_store.py`、`test_retired_panel_paths.py`、`test_artifact_generation.py`、
  `test_engine_registry.py` 和 `test_run_protocol_artifacts.py`。
- 运行时依赖：`test_runtime_import_footprint.py` 对真实 `legacy + curve` 路径执行可选模块禁入和模块数量预算门禁。
- LLM 策略生产能力：`tools/llm_authoring_gate.py` 是永久门禁，以确定性自动化代理验证 rule、factor、
  panel scaffold/template 仍能生成并执行当前 `strategies.api` 合同，capability 与作者文档不教授已退役
  surface，`src/backtest/validate/capabilities/fields/scaffold/check` 六个 canonical 命令和结构化 worker
  artifacts 保持可用，并至少完成一轮真实 offline V1 回测。它不依赖外部模型的随机输出；验证的是 LLM
  所依赖的模板、契约、反馈和工具闭环。`run_curated_regression.py --group gate` 与
  `full_quality_gate.py` 必须持续包含该步骤；full gate 只在该步骤使用 `--skip-offline-smoke`，因为随后
  固定单独运行同一真实 offline smoke。未来版本可以增加 profile、命令或能力，但不得删除既有集合、
  缩小测试面、用 mock 替代真实引擎阶段或恢复旧兼容合同来使门禁通过。

- 正确性门禁按 `tests -m "not external_evidence"` 收集产品回归，并执行离线基线与分组覆盖检查。外部证据使用 `external_evidence` 标记。覆盖范围和阈值归 `config/coverage-groups-v1.json`。

- 策略目录中的定义逐项验证运行模式、能力、完整流水线、输入顺序和前缀因果性。动态目标权重使用单独的账户账本回归。

- 类型：V1 合同和渐进 Mypy 分别由 `config/mypy-v1-contracts.ini` 与 `config/mypy-v1-progressive.ini` 界定范围。
  渐进检查覆盖净值、现金账本、共享风控执行、Web 队列和任务存储等模块。
- 维护性：纳入审计范围的代码执行 1200 行/复杂度 30 硬红线。超过 500 行的文件和超过 15 的复杂度计入汇总告警。
  Codex 策略生产面（具体策略、`strategies/authoring/**`、`strategies/templates/**`、
  `strategies/static_check.py`、策略 schema/protocol、canonical authoring/runner 工具和专项测试）
  优先保证策略表达、能力组合与检查完整性，不受 size/complexity 棘轮；精确路径
  由 `tools/_support/validation/maintainability_scope.py` 定义。源码安全、未来数据/因果性、schema、标准信号归属、
  行情不变量、coverage、性能和研究治理仍是硬门禁。
- 性能：`perf_smoke.py` 同时门禁回测内核耗时和完整子进程树峰值 RSS，基线缺失时 fail closed；`hotpath_smoke.py` 固定 schema-v2、rows、3 轮 x 5 个至少 100ms 的墙钟批量样本、预热/GC 协议和四项完整 case 集，使用每轮及跨轮最小单位调用耗时过滤单向调度噪声，并保留进程 CPU 诊断。`profile_backtest.py` 和 `benchmark_quant_runtime.py` 提供结构化 profile 与候选因子 workload 诊断。缺失、损坏、非法测量和 baseline 不一致均 fail closed；历史 panel-native 配对结果只作为归档证据，不再有对应的当前 runner。
- 交付：`required` gate 包含依赖闭包、后端分组 coverage、渐进类型检查、前端逐文件 coverage 单测、
  build/bundle、canonical Web source 合同、release audit 和工作树身份检查；`additional` gate 包含
  canonical perf/hotpath 和外部证据合同。报告显式绑定 `gate_set`，validator 拒绝集合混用；启用 Web 门禁时
  固定先运行单测，再构建和审计 bundle。固定 TopN 作为报告证据时，执行端
  `--include-topn-slice` 与校验端 `--require-topn-slice` 必须成对启用；目标日期 `rows >= top` 才是
  `topn_slice_ok`，零行和不足 `top` 分别是 `topn_slice_missing`、`topn_slice_incomplete`，均非零退出。
- 证据报告：full gate 输出 portable schema v2；Python 使用可执行文件 SHA256/大小 token，临时
  产物使用 `gate-tmp://`，已复算的 TopN 来源使用 `repo://`。validator 递归拒绝宿主绝对路径，
  但本地 JSON 仍不是签名或第三方 attestation。

本地验证命令

```powershell
python tools/llm_authoring_gate.py
python tools/full_quality_gate.py --profile ci --gate-set required --include-web-build
```
