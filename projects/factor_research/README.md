# 因子研究

在仓库根目录运行 `python -m projects.factor_research`。脚本入口 `python tools/codex_factor.py` 调用同一 CLI，
两条命令接受同样的参数并返回相同的退出码。

- [通用模板与配置](src/factor_library/templates/README.md)位于 `src/factor_library/templates/`。
  模板模块通过 `factor_library.templates.<名称>` 加载，脚手架将候选源码和配置写入 `projects/factor_research/src/factor_library/generated/`。
- 因子计算、因果性检查、评估、报告与 CLI 在 `src/factor_runtime/`，通过 `factor_runtime` 提供 Python 接口。
  特征图、标签图和 RowSpace 使用主仓库的 `quant_runtime`。

## 开发流程

1. 在 `workloads/<研究名>/` 记录研究假设、样本区间、股票池、行情和交易日历。新因子把 `factor.py` 和
   `config.ini` 放在一起。复用现有因子时，可以通过 `--module` 和 `--config` 引用仓库中的源码和配置。
2. 用 `check` 核对源码、配置和特征图，用 `evaluate` 运行因果性检查与评价。用 `--panel` 和 `--calendar`
   指定固定输入文件，将结果写入 `output/factor_runs/<研究名>/`。
3. 用 `report` 汇总运行目录。报告按可比较的 RunContract 分组，包含 RankIC、覆盖率和分层相关统计。
   需要复跑时使用同一份源码、配置、行情和日历。

[M5 五日动量示例](workloads/m5/README.md)给出了完整命令和新旧入口的对照测试。
模板、字段、中性化和比较方法见[因子研究快速入门](../../docs/FACTOR_RESEARCH_QUICKSTART.md)。
版本化结果的读取见[因子运行时的 Web 集成](src/factor_runtime/README.md#web-集成)。

## 收益标签口径

`decision_time` 决定标签的建仓日和开仓价格，`label_price` 决定终点价格。
例如，收盘观察、次日开盘建仓和 1 日收盘收益取次日收盘价除以次日开盘价，再减 1。
开盘到开盘和收盘到收盘的 1 日持有期跨一个交易日。配置校验要求决策时点不早于观察时点，
`label_tail` 须覆盖从决策时点计算的最远终点。建仓或终点缺失时，该条标签为空。

面板可同时提供 `adj_open` 和所需的复权终点列，也可提供原始报价及逐行 `adj_factor`。
评估对两个标签端点使用同一价格口径，并在 RunContract 中记录价格口径与标签图哈希。
仅含原始报价的兼容面板按输入价格计算，RunContract 将其记为 `unadjusted`。
启用基准且起终点价格阶段不同时，提供对应的基准分时列，例如 `benchmark_open` 和 `benchmark_close`。

## 独立安装原型

在仓库的开发环境运行 `python tools/build_factor_research.py`。构建器从当前源码快照生成
源码包和 wheel，默认写入 `output/factor_research_distribution/` 下的新目录。包版本使用该快照的
主仓版本，`factor_runtime/build_source.json` 记录因子源码、模板和共享运行时的来源路径及 SHA-256。

在独立虚拟环境安装生成的 `jshs_factor_research-*.whl` 后，可以运行 `jshs-factor --help` 或
`python -m projects.factor_research --help`，Python 调用使用 `factor_runtime` 和
`factor_library.templates`。wheel 自带同一快照的 `quant_runtime` 和因子需要的 `core` 模块；
主包拥有相同的导入名，两种发行包分别安装到各自的虚拟环境。Parquet 输入和绘图分别使用
`parquet` 和 `plot` 可选依赖，复跑时通过 `--panel`、`--calendar` 和 `--output` 指定输入输出。
