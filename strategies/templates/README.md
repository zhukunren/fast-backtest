# Strategy Templates

`iterative_template.py` 是唯一默认作者入口。普通策略只维护一个活动策略文件，固定条件运行回测，
先读 `summary.json`，无效则修复、有效但未达标则继续，全部目标达标后立即停止。capability、scaffold
和独立 draft check 都是按需工具，不是开始策略研究的前置步骤。

## 文件角色

- `iterative_template.py`：中性、可运行的默认起点。作者编辑单票 hook，`TemplateRuntime` 负责适配
  `curve` / `assess` 所需的 panel 入口。
- `runtime.py` / `guardrails.py`：固定装配和信号边界；普通策略不复制或改写这些实现。
- `template.py`、`factor_template.py`、`examples/`：标有 `REFERENCE_ONLY` 的公式型参考和回归夹具，
  不是默认起点。文件中的公式、日期和章节边界都不是策略约束。
- `AI_STRATEGY_CONTRACT.md`：需要完整合同细节时再读取。

## 两种 panel 作者路径

`curve` / `assess` 的执行合同始终是 panel，但这不表示普通作者 hook 会直接收到完整市场：

- 标准 `rule` / `factor` 路径：特征、条件和优先级在单只股票、按 `trade_date` 排序的 frame 上编写；
  `TemplateRuntime` 将这些 hook 适配为 `build_panel_features()` 和 `build_panel_signals()`。需要市场
  rank/breadth 时，在单票 `build_panel_feature_sources()` 中产生源列；scaffold 的 rule/factor
  结构会再提供 `market_feature_sources()` 辅助函数。框架随后按交易日聚合或排名。
- 专家 full-panel 路径：只在确实需要整市场向量化或跨股票计算时使用 `scaffold --profile panel`，
  直接实现 `build_panel_features(panel)` 和 `build_panel_signals(panel)`。声明的 market source 列也
  必须在 `build_panel_features(panel)` 中产生，不存在额外的单票 source hook。

两条路径都可以自由增加因果指标、函数、类、模型和 `strategies.api` 公共工具。profile 决定输入
形状和装配方式，不是算法、代码体积或复杂度白名单。

## 执行合同

策略必须在 `STRATEGY_META["execution_mode"]` 中明确选择模式：

- `panel`：对外提供 `build_panel_features(panel)` 和 `build_panel_signals(panel)`；这是
  `curve` / `assess` 的唯一信号入口，标准路径可由 `TemplateRuntime` 生成这两个入口。
- `single`：提供 `build_single_signals(frame)`，只用于单票运行。
- `fixed_rebalance`：使用声明式目标权重配置；当前 V1 不调用策略 `build_target_weights()` hook。

panel 阶段顺序固定为：

```text
读取完整 panel -> build_panel_features -> 声明的市场 rank/breadth ->
横截面变换 -> build_panel_signals -> 引擎成交和组合处理
```

标准单票 hook 必须保持其输入 frame 的键、行序和原始 OHLCV。直接 full-panel feature hook 必须
保持完整 panel 的所有键、行数、行序和 OHLCV；signal hook 可返回完整 panel 或键保持投影，但不能
删行、重排键或改写返回的 OHLCV。直接 panel signal hook 使用
`strategies.api.finalize_signals()`；标准路径由 runtime 生成标准信号列。缺少所需输入或 hook 时直接
失败，不回退到另一条路径。

## 按需发现

```powershell
python tools/codex_strategy.py fields --configured
python tools/codex_strategy.py capabilities --runtime v1 --available-only
python tools/codex_strategy.py capabilities --runtime v1 --id <capability> --json
python tools/codex_strategy.py scaffold --name <name> --profile <rule|factor|panel> --runtime v1
```

只有确实需要横截面、择时、额外字段、PIT 数据或组合扩展时才查询对应能力。标准 V1 不可用的
能力默认不能 scaffold；`--allow-unavailable-runtime` 只用于 schema 或自备程序化 runtime 工作，
生成源码不表示它能在标准 V1 session 回测。
