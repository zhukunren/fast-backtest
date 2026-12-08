# 因子研究

在仓库根目录运行 `python -m projects.factor_research`。脚本入口 `python tools/codex_factor.py` 调用同一 CLI，
两条命令接受同样的参数并返回相同的退出码。

- [通用模板与配置](src/factor_library/templates/README.md)位于 `src/factor_library/templates/`。
  模板模块通过 `factor_library.templates.<名称>` 加载，脚手架将候选源码和配置写入 `factor_library/generated/`。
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
版本化结果的读取见[因子运行时的 Web 集成](../../factor_runtime/README.md#web-集成)。
