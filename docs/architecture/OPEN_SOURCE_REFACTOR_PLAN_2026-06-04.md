# 高质量开源重构方案（10 分执行版，2026-06-04）

## 结论

当前仓库不应直接开源。核心问题不是引擎不可用，而是公开项目的第一体验、安装路径、示例、API 门面、许可证、CI、发布治理和公开仓库边界还不满足 10 分开源项目标准。

本版目标不是把计划写得更大，而是把它调整为可执行的 10 分路线：先交付干净、可安装、可离线验证的公开包，再补齐交互体验、文档站、社区机制、性能证据和 Beta 验证。10 分判定以发布前可控质量为主；持续维护活跃度和外部认可列入发布后指标，不作为 `0.1.0` 的阻塞。

本轮开源重构不以“继续减少内部文件数”为首要目标。正确目标是：

1. 建立稳定、简洁、可安装的公开 Python 包。
2. 用 `jshs` 这样的主包名暴露少量用户级 API。
3. 先通过薄门面隐藏现有复杂实现，再分阶段迁入 `_internal`。
4. 提供可离线运行的 examples 和 sample data。
5. 建立测试、类型、格式、性能、文档、安全、发布的完整质量门禁。
6. 公开前从公开仓库第一屏移除或隔离 Web、V2/V3、生成策略、私有配置、历史实验链路和内部管理材料。
7. 将运行依赖、可选依赖和开发依赖分层，避免 fresh install 被数据库、Web 或测试依赖污染。
8. 对 README 中的性能、安全和功能承诺提供可复现证据。

高质量开源的验收标准不是“能在 GitHub 上看到代码”，而是一个陌生用户能在 5 分钟内完成安装、运行示例、理解策略契约，并相信项目是可维护的。

推荐使用 `opensource-release` 分支或独立公开仓库承载发布内容。内部主仓可以继续保留 Web、V2/V3、历史文档和实验工具，但公开仓库必须只呈现用户需要理解和使用的内容。

## 当前阻塞项

当前仓库已经具备稳定 V1 日线回测能力、性能 smoke 和 curated regression，但距离高质量开源仍有以下阻塞：

- 已有 MIT `LICENSE`、`SECURITY.md`、`CONTRIBUTING.md`、`CHANGELOG.md`、`CODE_OF_CONDUCT.md`、`ROADMAP.md`；正式公开前仍需许可证和安全披露流程复核。
- 已启动 `pyproject.toml` + `src/jshs/` alpha 包骨架，并已有本地 build / installed-wheel smoke；正式发布仍缺外部 clean environment、TestPyPI/PyPI 和托管 CI 验收。
- 已有 `quickstart`、custom strategy、cross-sectional rank 三个 examples 与 synthetic sample data，但还缺 notebooks、sample data release 校验和公开文档站。
- README 偏内部工程说明，不是面向 GitHub 用户的首页。
- 缺少干净的 `opensource-release` 分支或独立公开仓库边界；仅靠 package exclude 不能解决 GitHub 第一屏复杂度。
- 顶层目录仍然暴露过多内部边界，例如 `app/`、`integrations/`、`runtime_lifecycle/`、`projects/`、`web/`。
- 已有 alpha 公开 API：`from jshs import Strategy, Backtest, Broker`；仍需扩展、冻结语义并补齐发布前兼容性测试。
- 现有 `backtest/` 虽然已分层，但 63 个 Python 文件直接暴露在根目录会增加新用户认知负担。
- 当前测试、工具和应用仍大量直接引用 `backtest/`、`core/`、`data/`、`strategies/` 等旧根路径，不能一次性大搬家。
- `strategy_library/generated/` 更像内部策略资产，不适合作为开源第一屏内容。
- 公开 quickstart 不能依赖主项目 `config/config.ini`；需要独立 sample data 和公开默认配置，避免 MySQL/Tushare 路径成为首次体验前置条件。
- `requirements.txt` 混合了运行、Web、数据库、行情、绘图和测试依赖，不适合作为公开包依赖声明。
- 已有 `docs/public/` alpha 用户文档、FAQ 和 troubleshooting；正式公开仓库仍需把内部运行记录、归档、管理材料和历史计划从第一屏移开。
- 已有 public CI、Dependabot、issue/PR 模板和 release-surface audit 骨架；正式公开前仍需真实托管 CI 绿灯、覆盖率/类型门禁、TestPyPI 验收和外部 Beta 反馈。

## 设计原则

### 1. 公开 API 优先

用户只应首先接触 4 个概念：

```python
from jshs import Strategy, Backtest, Broker

class MyStrategy(Strategy):
    def trade_function(self, df):
        return df

result = Backtest(
    strategy=MyStrategy(),
    data="examples/sample_data/prices.csv",
    broker=Broker(cash=100000),
).run()

result.plot()
```

`portfolio_runner`、`RuntimeCache`、`StrategySpec`、panel fast path、state machine 等均属于内部实现，不能成为 quickstart 的前置知识。

### 2. 先门面后搬家，不维护旧公开路径

开源版发布前不保留旧根目录导入作为公开契约，但迁移过程不能一次性大搬家。

当前仓库大量测试、工具和应用仍直接引用旧路径。正确顺序是：

1. 先建立 `src/jshs` 公开门面。
2. 让 README、examples、docs、API reference 和 wheel 只使用 `jshs`。
3. 允许 `jshs` 在短期内包装旧根目录内部模块。
4. 等公开 API 和 examples 稳定后，再分批迁移内部实现到 `src/jshs/_internal/`。

以下导入不能出现在公开文档、examples、用户 API reference 或 wheel 的稳定承诺中：

- `from backtest...`
- `from core...`
- `from strategies...`
- `from data...`

这些路径可以在迁移分支内作为内部实现路径短期存在，但不能成为用户需要理解或依赖的接口。`1.0.0` 前应完成 `_internal` 收口；`0.1.x` 阶段可以通过 package metadata 和文档边界先隐藏旧路径。

### 3. 内部复杂度可存在，但必须被隔离

不要求第一期把 `backtest` 从 63 文件压到 10 个文件。内部文件多不是主要问题，公开入口复杂才是主要问题。

但是“公开包不打包”不足以达到 10 分。如果 GitHub 仓库本身公开，第一屏也必须干净。因此推荐：

- 内部主仓继续保留 `web/`、`projects/`、`integrations/`、历史归档和实验工具。
- `opensource-release` 分支或独立公开仓库只保留公开包、examples、docs、tests、benchmarks、CI 和必要工具。
- 如果必须公开同一个仓库，`web/`、`projects/engine_v2/`、`projects/engine_v3/`、内部管理文档和 generated 策略必须移动到 `docs/archive/`、`internal/` 或独立仓库，并从 README 第一层入口移除。

第一期应把复杂实现移动或封装到：

```text
src/jshs/_internal/
```

公开 API 只暴露：

```text
jshs.Strategy
jshs.Backtest
jshs.Broker
jshs.BacktestResult
jshs.load_prices
jshs.__version__
```

### 4. 示例必须离线可复现

开源用户不应依赖本地 MySQL、私有 Tushare 配置、私有行情表或历史输出目录。

第一版必须包含小型 sample data：

```text
examples/sample_data/
  prices.csv
  universe.csv
```

所有 examples 必须能在 fresh clone 后运行。

### 5. 性能声明必须可复现

README 中不能写未经 benchmark 复现的性能承诺。

如果要写性能数字，必须提供：

```text
benchmarks/
  daily_backtest.py
  README.md
```

并保存 benchmark 环境、数据规模、机器信息、命令和输出样例。

### 6. 依赖必须分层

公开包不能继续使用一个混合的 `requirements.txt` 作为安装依据。`pyproject.toml` 应按用途拆分依赖：

```toml
[project]
dependencies = [
  "pandas>=2.1",
  "numpy>=1.24",
  "pydantic>=2.6",
]

[project.optional-dependencies]
plot = ["plotly>=5.20", "matplotlib>=3.8"]
db = ["sqlalchemy>=2.0", "PyMySQL>=1.1", "tushare>=1.2.89"]
web = ["flask>=2.3", "flask-cors>=4.0"]
dev = ["pytest>=8.0", "ruff", "mypy", "build", "twine"]
```

Quickstart 只能依赖基础依赖和 sample data；数据库、Tushare、Web UI、Notebook、交互图表都必须是 optional extra。

## 目标目录结构

目标不是让仓库看起来小，而是让公开用户看到清晰层次：

```text
repo/
├── README.md
├── LICENSE
├── pyproject.toml
├── CHANGELOG.md
├── CONTRIBUTING.md
├── SECURITY.md
├── CODE_OF_CONDUCT.md
├── examples/
│   ├── quickstart.py
│   ├── custom_strategy.py
│   ├── cross_sectional_rank.py
│   └── sample_data/
│       ├── prices.csv
│       └── universe.csv
├── docs/
│   ├── index.md
│   ├── quickstart.md
│   ├── strategy_guide.md
│   ├── cross_sectional_strategy.md
│   ├── data_guide.md
│   ├── api_reference.md
│   └── architecture.md
├── benchmarks/
│   ├── daily_backtest.py
│   └── README.md
├── src/
│   └── jshs/
│       ├── __init__.py
│       ├── strategy.py
│       ├── backtest.py
│       ├── broker.py
│       ├── result.py
│       ├── data.py
│       ├── errors.py
│       ├── py.typed
│       └── _internal/
│           ├── backtest/
│           ├── core/
│           ├── data/
│           ├── strategy_runtime/
│           ├── trading/
│           └── runtime/
├── tests/
├── tools/
└── .github/
    ├── workflows/
    │   ├── ci.yml
    │   ├── docs.yml
    │   └── release.yml
    └── ISSUE_TEMPLATE/
```

## 模块去留策略

### 进入公开包

| 当前模块 | 目标位置 | 说明 |
| --- | --- | --- |
| `backtest/` | `src/jshs/_internal/backtest/` | 内部引擎，不直接公开 |
| `core/` | `src/jshs/_internal/core/` | 内部协议、异常、元数据 |
| `data/` | `src/jshs/_internal/data/` | 内部数据读取和 panel 路径 |
| `trading/` | `src/jshs/_internal/trading/` | 内部交易规则 |
| `runtime_lifecycle/` | `src/jshs/_internal/runtime/` | 内部运行时 reset，不删除 |
| `strategies/` | `src/jshs/_internal/strategy_runtime/` | 策略加载、模板、校验内部化 |

### 作为公开门面重建

| 新模块 | 职责 |
| --- | --- |
| `jshs.strategy` | `Strategy` 基类和策略 hook 文档 |
| `jshs.backtest` | `Backtest` 用户入口 |
| `jshs.broker` | `Broker` 配置门面 |
| `jshs.result` | 净值、交易、指标、导出、绘图 |
| `jshs.data` | CSV/DataFrame/sample data 加载 |
| `jshs.errors` | 公开异常 |

### 第一版不进入核心包

| 当前模块 | 处理 |
| --- | --- |
| `web/` | 暂不打包；后续可做 `jshs-web` 或 extra |
| `projects/engine_v2/` | 保持独立项目；不混入第一版开源主包 |
| `integrations/` | 不进入第一版；有价值示例可迁入 `examples/advanced/` |
| `strategy_library/generated/` | 不进入第一版；避免把内部生成资产变成用户入口 |
| `output/` | 不进入仓库发布内容 |
| 私有配置和本地缓存 | 必须从开源包排除 |

## 公开 API 设计

### Strategy

公开策略契约：

```python
class Strategy:
    def trade_function(self, df):
        ...

    def build_market_features(self, df):
        ...

    def build_panel_features(self, panel):
        ...

    def build_panel_signals(self, panel):
        ...
```

`trade_function(df)` 是必选；其他 hook 是可选能力：

- `build_market_features(df)`：按单股计算特征，再由引擎按 `trade_date` 做全市场横截面排名。
- `build_panel_features(panel)`：在 split 前对全市场 panel 统一计算指标。
- `build_panel_signals(panel)`：在全市场 panel 内直接生成 raw signals，适合横截面策略和性能敏感策略。

### Backtest

用户入口：

```python
bt = Backtest(
    strategy=MyStrategy(),
    data="examples/sample_data/prices.csv",
    start="2024-01-01",
    end="2024-12-31",
    broker=Broker(cash=100000),
    top_n=10,
)

result = bt.run()
```

`Backtest` 负责把用户参数转换为内部配置，不要求用户了解 `config.ini`、环境变量或内部 runner。

### Broker

第一版只暴露常用参数：

```python
broker = Broker(
    cash=100000,
    commission=0.0003,
    stamp_tax=0.001,
    slippage=0.0,
)
```

复杂成交模型保留在内部，等第二阶段再公开。

### BacktestResult

结果对象至少提供：

```python
result.equity_curve
result.trades
result.positions
result.metrics
result.plot()
result.to_csv("output")
```

公开结果结构必须稳定，避免用户依赖内部 artifact 字典。

## 文档体系

README 只服务第一印象，不能写成内部手册。

第一版 README 必须包含：

1. 一句话定位：A-share daily backtesting engine。
2. 安装命令。
3. 20 行 quickstart。
4. 三个核心特性。
5. 三个 examples 链接。
6. 当前限制。
7. 文档入口。

必须新增或重写：

```text
docs/quickstart.md
docs/strategy_guide.md
docs/cross_sectional_strategy.md
docs/data_guide.md
docs/api_reference.md
docs/architecture.md
```

当前 `docs/architecture/*_PLAN_*.md`、历史审计、内部管理材料应保留在开发分支或归档目录，但不应成为开源用户第一层入口。

## 示例体系

### examples/quickstart.py

目标：30 秒理解，5 分钟跑通。

要求：

- 20 到 40 行。
- 只依赖 sample data。
- 不依赖数据库。
- 不要求环境变量。
- 输出结果摘要和一张净值图。

### examples/custom_strategy.py

目标：教用户写 `trade_function`。

要求：

- 展示最小策略类。
- 展示 `direction` 和排序列。
- 展示如何设置 TopN。

### examples/cross_sectional_rank.py

目标：展示本项目差异化能力。

要求：

- 展示 `build_market_features` 或 `build_panel_features`。
- 明确说明按 `trade_date` 做横截面排名。
- 避免未来函数。

## 质量门禁

开源前必须通过以下命令：

```powershell
python -m pytest
python tests/test_offline_smoke.py
python tools/perf_smoke.py
python tools/hotpath_smoke.py
python examples/quickstart.py
python examples/custom_strategy.py
python examples/cross_sectional_rank.py
python -m py_compile src/jshs
python -m build
```

新增门禁：

```powershell
ruff check src/jshs tests examples
ruff format --check src/jshs tests examples
mypy src/jshs
pytest --cov=src/jshs --cov-report=term-missing
```

质量目标：

- 公开 API 类型注解覆盖率：100%。
- 核心公开 API 测试覆盖率：不低于 80%。
- examples 在 Windows 和 Linux CI 均可运行。
- README 中所有命令在 fresh clone 环境可复现。
- wheel 安装后可以 `from jshs import Strategy, Backtest, Broker`。
- 无私有路径、秘钥、数据库连接字符串和本地输出路径泄漏。

## CI 和发布

### GitHub Actions

至少配置：

```text
.github/workflows/ci.yml
.github/workflows/docs.yml
.github/workflows/release.yml
```

CI 矩阵建议：

- OS：Windows、Ubuntu。
- Python：3.11、3.12。
- 必跑：lint、type check、unit tests、offline smoke、examples。
- 可选：performance smoke 在 nightly 或手动 workflow 中运行，避免普通 PR 噪声。

### 发布治理

开源前新增：

```text
CHANGELOG.md
CONTRIBUTING.md
SECURITY.md
CODE_OF_CONDUCT.md
.github/ISSUE_TEMPLATE/bug_report.yml
.github/ISSUE_TEMPLATE/feature_request.yml
.github/pull_request_template.md
```

版本策略：

- 使用 SemVer。
- 第一版建议 `0.1.0`。
- `0.x` 阶段允许 API 调整，但必须在 changelog 中记录。
- `1.0.0` 前冻结 `Strategy`、`Backtest`、`Broker`、`BacktestResult` 的公开字段和方法。

## 重构阶段

### Phase 0：冻结和审计

目标：确保迁移开始前状态可回归。

工期：0.5 周

任务：

- 建立开源重构分支。
- 明确发布载体：`opensource-release` 分支或独立公开仓库，不能只依赖 package exclude。
- 记录当前通过的 smoke 和 regression。
- 生成当前文件树、依赖树和入口列表。
- 确认不带入私有数据、输出目录和本地缓存。
- 审计依赖列表，拆分 base / plot / db / web / dev extras。
- 审计默认配置，把 quickstart 默认入口从 generated 策略和 MySQL/Tushare 路径切到 sample data。
- 执行秘钥、token、私有路径和大文件扫描，形成发布前审计记录。

验收：

```powershell
python tools/run_curated_regression.py --group unit
python tools/run_curated_regression.py --group integration
python tools/run_curated_regression.py --group e2e
python tools/perf_smoke.py
python tools/hotpath_smoke.py
```

### Phase 1：公开包骨架

目标：创建标准 Python 包。

工期：1 周

任务：

- 新建 `pyproject.toml`。
- 新建 `src/jshs/`。
- 新建 `jshs.__init__`，只导出公开 API。
- 新建 `jshs.strategy`、`jshs.backtest`、`jshs.broker`、`jshs.result`、`jshs.data`、`jshs.errors`。
- 新建 `jshs.py.typed`。
- 配置 package data。
- 配置 `project.optional-dependencies`，避免 Web、数据库、Tushare 和测试依赖进入基础安装。
- 新建 `.github/workflows/ci.yml` 基础骨架。

验收：

```powershell
pip install -e .
python -c "from jshs import Strategy, Backtest, Broker"
python -m build
```

### Phase 2.5：适配验证

目标：该阶段原用于验证适配层可行性，降低失败风险。

工期：2-3 天

任务：

- 写 50-100 行原型 `Backtest` 类。
- 硬编码从简单参数到 `cfg/spec/execution_policy/risk_cfg` 的转换。
- 使用 DataFrame/sample CSV 跑通，不接 MySQL/Tushare。
- 验证以下最小调用链可行：
  ```python
  bt = Backtest(strategy=DemoStrategy(), data=sample_df, cash=100000)
  result = bt.run()
  ```
- 测量适配层性能开销（目标 < 100ms）。
- 识别转换过程中的技术债务和必要简化。

验收：

```python
# 原型验证脚本
from jshs.prototype import Backtest
import pandas as pd

df = pd.read_csv('examples/sample_data/prices.csv')
bt = Backtest(strategy=DemoStrategy(), data=df, cash=100000)
result = bt.run()
assert result.metrics['total_return'] is not None
print("✓ Adapter prototype works")
```

决策点：
- 如果原型失败 → 重新评估 Phase 2 范围，可能需要拆分为更细的子阶段
- 如果原型成功 → 继续 Phase 2 完整实现

### Phase 2：薄门面适配现有引擎

目标：用户通过新 API 调用现有稳定引擎。

工期：2 周

风险：高 — 从简单参数到复杂配置对象的转换可能遇到意外复杂度。

任务：

- `Strategy` 包装或继承现有 `BaseStrategy`。
- `Backtest.run()` 适配现有 `run_portfolio_backtest_result`：
  - 构建默认 `cfg` 对象（从简单参数映射）
  - 构建默认 `spec` / `execution_policy` / `risk_cfg`
  - 处理数据加载（DataFrame / CSV 路径）
  - 初始化缓存层（用户透明）
- `Broker` 映射现有成本、滑点、资金参数。
- `BacktestResult` 包装净值、交易、持仓、指标和导出。
- 继续允许内部调用旧根目录模块，但 README、examples、docs 和公开 API 只能出现 `jshs`。
- 不暴露内部 config、runner、cache、state machine。

验收：

```powershell
python -m pytest tests
python examples/quickstart.py
```

### Phase 3：示例和 sample data

目标：fresh clone 可离线跑通。

工期：1 周

任务：

- 新建 `examples/sample_data/`：
  - `prices.csv`：20 只股票 × 252 天清洗数据
  - `universe.csv`：股票池元数据
  - `README.md`：数据说明（来源、限制、使用场景）
- 设计 sample data 质量要求：
  - 包含正常交易日、停牌、涨停各占比
  - 避免极端场景（连续涨停板、长期停牌）
  - 数据规模适中（CSV < 5MB，加载 < 1s）
- 新建 `examples/quickstart.py`（20-40 行）。
- 新建 `examples/custom_strategy.py`。
- 新建 `examples/cross_sectional_rank.py`。
- 给 examples 加测试，防止文档腐化。

验收：

```powershell
python examples/quickstart.py
python examples/custom_strategy.py
python examples/cross_sectional_rank.py
python -m pytest tests/test_examples.py
# 验证 sample data 质量
python tools/validate_sample_data.py
```

### Phase 3.5：交互体验层（新增）

目标：让用户"看到"回测效果，提升用户体验到 10/10。

工期：1 周

优先级：高 — 这是用户体验的关键差异化

任务：

1. **Jupyter Notebook 教程**（必做）
   ```
   examples/notebooks/
     01_quickstart.ipynb
     02_custom_strategy.ipynb
     03_cross_sectional_rank.ipynb
     README.md
   ```
   - 包含内联图表（`result.plot()` 输出）
   - 每个 Notebook 对应一个 .py 示例
   - 可在 GitHub/Colab 直接预览
   - 添加 "Open in Colab" 徽章

2. **result.plot() 增强**
   ```python
   result.plot(
       mode='interactive',  # Plotly 交互图（默认 matplotlib）
       metrics=['equity', 'drawdown', 'positions'],
       save='output.html'   # 可分享的 HTML 报告
   )
   ```
   - 默认 matplotlib（零依赖）
   - 可选 Plotly（交互式）

3. **环境检查工具**
   ```powershell
   python -m jshs.doctor
   # 输出：
   # [OK] python: 3.11.x at ...
   # [OK] dependency:pandas: version ...
   # [OK] sample_data: ...
   # [OK] backtest: ...
   ```
4. **可选：Streamlit Demo**（如果时间允许）
   ```
   examples/streamlit_demo/
     app.py              # 20-30 行 Streamlit 应用
     requirements.txt
     README.md
   ```
   - 部署到 Streamlit Cloud（免费）
   - README 放链接："Try it online"

验收：

```powershell
# Notebook 可执行
jupyter nbconvert --execute examples/notebooks/01_quickstart.ipynb
# 交互图生成
python -c "from examples.quickstart import result; result.plot(mode='interactive', save='test.html')"
# 环境检查
python -m jshs.doctor
# 可选：Streamlit
streamlit run examples/streamlit_demo/app.py
```

### Phase 4：内部收口

目标：减少公开仓库第一层复杂度。

任务：

- 分批将核心实现迁入 `src/jshs/_internal/`，优先迁移 `backtest/`、`core/`、`data/` 中被公开门面实际依赖的子集。
- 更新内部 imports；每迁移一组模块都跑对应单元测试和 smoke。
- 删除公开包中的临时兼容层；源码迁移分支可以短期保留旧路径，但 wheel 不能把旧路径作为公开顶层模块暴露。
- 从公开仓库第一屏和公开包同时排除 `web/`、`projects/engine_v2/`、`projects/engine_v3/`、`strategy_library/generated/`、`output/`。
- 整理 `.gitignore` 和 package include/exclude。

验收：

```powershell
python -c "import backtest"
```

上述命令在开源发布包环境中不应作为公开入口存在。源码迁移分支可短期保留旧路径，但 README、examples、docs、API reference 和 wheel metadata 只能使用 `jshs`。

### Phase 5：文档和 API Reference

目标：让用户无需读源码即可使用。

工期：1 周

任务：

- 重写 README：
  - 一句话定位
  - 30 秒安装命令
  - 20 行 quickstart 代码
  - 三个核心特性
  - 性能数字（需 Phase 6.5 基准测试支持）
  - 徽章：CI 状态、测试覆盖率、PyPI 版本
- 新建文档站点（MkDocs 或 Docusaurus）：
  ```
  docs/
    index.md                           # 首页
    quickstart.md                      # 5 分钟入门
    user_guide/
      installation.md
      strategy_guide.md
      cross_sectional_strategy.md
      data_guide.md
      broker_config.md
    api_reference/
      strategy.md
      backtest.md
      broker.md
      result.md
    advanced/
      architecture.md
      performance_tuning.md
      custom_data_source.md
    faq.md                             # 新增
    troubleshooting.md                 # 新增
    migration_from_zipline.md          # 新增
  ```
- 生成 API reference（使用 mkdocstrings 或 Sphinx autodoc）。
- 检查 README 命令可复制执行。
- 配置文档自动部署（GitHub Pages）。

验收：

```powershell
# 文档构建
mkdocs build
# 文档中的命令可运行
python -m pytest tests/test_docs_examples.py
# 链接检查
mkdocs serve
# 访问 http://localhost:8000 检查导航和样式
```

### Phase 5.5：社区基础设施（新增）

目标：用户知道去哪里寻求帮助，提升项目健康度到 9/10。

工期：0.5 周

优先级：高 — 0.1.0 发布后立即需要

任务：

1. **GitHub Discussions**
   - 启用 Discussions 功能
   - 创建分区：
     - 💬 General：一般讨论
     - 🙋 Q&A：提问求助
     - 💡 Ideas：功能建议
     - 🎉 Show and Tell：用户案例
   - 写欢迎帖和社区指南
   - 在 README 添加 "Community" 章节

2. **FAQ 文档**（补充 Phase 5 文档）
   ```markdown
   docs/faq.md
   - 为什么选择这个框架而不是 Zipline/Backtrader？
   - 支持哪些数据源？
   - 如何处理停牌/涨跌停数据？
   - 如何接入实时行情？
   - 性能优化建议？
   - 可以用于分钟级回测吗？
   - 支持多账户组合吗？
   ```

3. **Troubleshooting 指南**（补充 Phase 5 文档）
   ```markdown
   docs/troubleshooting.md
   ## 安装问题
   - 依赖冲突
   - 编译错误
   
   ## 运行时错误
   - KeyError: 'stock_code'
   - ValueError: future function detected
   - 内存不足
   
   ## 性能问题
   - 回测速度慢
   - 内存占用高
   
   ## 数据问题
   - 停牌数据处理
   - 复权数据对齐
   ```

4. **ROADMAP.md**
   ```markdown
   # Roadmap
   
   ## 2026 Q3
   - [ ] 分钟级回测支持
   - [ ] 实盘接口适配器（模拟盘）
   - [ ] 风险指标扩展（Sharpe/Sortino/Calmar）
   
   ## 2026 Q4
   - [ ] 多因子组合优化
   - [ ] 风险归因分析
   - [ ] Web UI（可选）
   
   ## Future
   - [ ] 期货/期权支持
   - [ ] 多账户组合
   - [ ] 云端回测服务
   ```

5. **贡献者指南增强**（补充 CONTRIBUTING.md）
   - 添加 "Good First Issue" 标签策略
   - 写清楚如何设置开发环境
   - 添加代码风格检查清单
   - 说明 PR 审查流程和响应时间

验收：

```powershell
# GitHub Discussions 已启用
# FAQ 至少包含 10 个问题
# Troubleshooting 覆盖常见错误
# ROADMAP 包含至少 2 个季度计划
```

### Phase 6：CI、发布和 Beta 验证

目标：达到外部用户可尝试的质量。

工期：1 周

任务：

- 完善 GitHub Actions：
  ```
  .github/workflows/
    ci.yml           # lint + type check + tests + examples
    docs.yml         # 文档构建和部署
    release.yml      # 自动发布到 PyPI
    benchmark.yml    # Nightly 性能回归（可选）
  ```
- 配置 CI 矩阵：
  - OS：Windows、Ubuntu
  - Python：3.11、3.12
  - 必跑：ruff、mypy、pytest、examples
- 配置代码覆盖率报告（codecov.io）：
  - 添加覆盖率徽章到 README
  - 设置覆盖率阈值（80%）
- 增加 issue/PR 模板：
  ```
  .github/ISSUE_TEMPLATE/
    bug_report.yml
    feature_request.yml
  .github/pull_request_template.md
  ```
- 增加 CHANGELOG.md（遵循 Keep a Changelog 格式）。
- 配置 Dependabot（依赖安全扫描）。
- 预发布 `0.1.0rc1` 到 TestPyPI。

验收：

- CI 全绿（Windows + Linux）。
- 测试覆盖率 > 80%。
- 可以从 TestPyPI 安装：`pip install -i https://test.pypi.org/simple/ jshs`
- 文档自动部署到 GitHub Pages。
- 没有私有配置泄漏。

### Phase 6.5：差异化展示（新增）

目标：证明项目的独特价值，提升差异化评分到 9.5/10。

工期：1 周

优先级：高 — 这是用户选择框架的关键依据

任务：

1. **性能基准对比**（必做）
   ```
   benchmarks/
     comparison/
       benchmark_jshs.py
       benchmark_zipline.py
       benchmark_backtrader.py
       results.csv
       comparison.md
       plot_comparison.py
     README.md
   ```
   - 对比维度：
     - 速度：1000 股 × 1000 天回测时间
     - 内存：峰值内存占用
     - API 简洁度：实现相同策略的代码行数
   - 生成对比图表
   - 写进 README："3x faster than Zipline"（基于真实测试）
   - 说明测试环境（CPU/内存/Python 版本）

2. **案例研究**
   ```
   examples/case_studies/
     momentum_strategy/
       README.md        # 完整策略开发流程
       strategy.py
       backtest.py
       results/
         equity_curve.png
         drawdown.png
         metrics.json
     mean_reversion_strategy/
       README.md
       strategy.py
       ...
   ```
   - 至少 2 个真实策略案例
   - 展示从构思 → 实现 → 回测 → 分析的完整流程
   - 突出横截面排名的独特能力
   - 包含失败案例（展示框架的诊断能力）

3. **技术亮点文档**
   ```markdown
   docs/technical_highlights.md
   
   ## 为什么快
   - Parquet L2 缓存减少磁盘 I/O
   - Panel 预计算避免重复计算
   - SharedPriceFrameCache 跨进程共享
   
   ## 横截面策略设计
   - 避免未来函数的架构保证
   - trade_date 分组自动排名
   - panel hooks 的性能优势
   
   ## 内存优化
   - 共享价格框架（zero-copy）
   - 增量式净值计算
   - 可配置的缓存层级
   ```

4. **性能调优指南**（补充到 docs/advanced/）
   ```markdown
   docs/advanced/performance_tuning.md
   
   ## 数据层优化
   - 启用 Parquet L2 缓存
   - 预热 panel 缓存
   
   ## 策略优化
   - 使用 panel hooks 替代 stock-by-stock
   - 向量化计算技巧
   
   ## 系统配置
   - 并行度设置
   - 内存限制配置
   ```

验收：

```powershell
# 性能基准可运行
python benchmarks/comparison/benchmark_jshs.py
python benchmarks/comparison/plot_comparison.py
# 案例研究可复现
python examples/case_studies/momentum_strategy/backtest.py
# 性能数字已写入 README
grep "faster than" README.md
```

### Phase 7：Beta 用户计划（新增）

目标：外部验证前收集反馈，确保 0.1.0 发布质量。

工期：1 周

优先级：中 — 可以与 Phase 6.5 并行

任务：

1. **招募 Beta 用户**
   - 目标：5-10 个真实用户
   - 渠道：
     - 量化社区（宽客江湖、量化交易论坛）
     - 知乎（量化/Python 话题）
     - Reddit（r/algotrading）
     - GitHub（搜索 A 股回测相关项目的活跃贡献者）
   - 招募文案：
     ```markdown
     # 寻找 Beta 测试用户
     
     我们正在开发一个 A 股日线回测框架，专注于：
     - 性能优先（5000 股 × 3000 天 < 10s）
     - 横截面策略支持
     - 简洁 API
     
     寻找 5-10 位用户提前试用并提供反馈。
     作为回报，您将：
     - 在项目致谢中列出（可选）
     - 优先获得技术支持
     - 影响产品方向
     
     要求：
     - 有 Python 基础
     - 有量化策略开发经验
     - 能投入 2-3 小时试用
     ```

2. **Beta 测试任务清单**
   ```markdown
   beta_testing_checklist.md
   
   ## 安装体验（15 分钟）
   - [ ] 从 GitHub clone 项目
   - [ ] 安装依赖（记录时间和错误）
   - [ ] 运行 quickstart（记录是否成功）
   
   ## API 学习（30 分钟）
   - [ ] 阅读 README
   - [ ] 运行 3 个 examples
   - [ ] 修改 custom_strategy.py 实现自己的逻辑
   - [ ] 反馈：哪些概念难理解？
   
   ## 真实场景（60 分钟）
   - [ ] 使用自己的策略逻辑
   - [ ] 遇到问题时查找文档
   - [ ] 反馈：卡在哪里？文档缺什么？
   
   ## 反馈收集
   - 最喜欢的 3 个特性？
   - 最不满意的 3 个问题？
   - 如果添加一个功能，最需要什么？
   ```

3. **反馈收集和整理**
   - 创建私有 GitHub Discussion 或 Notion 页面
   - 记录每个用户的：
     - 安装时间和错误
     - API 理解困难点
     - 文档缺失
     - 功能优先级
   - 整理成 `beta_feedback_summary.md`

4. **迭代优化**
   - 修复 Top 3 阻塞性问题（安装失败、运行错误、文档缺失）
   - 补充 Top 3 最需要的文档
   - 优化 Top 3 API 困惑点
   - 记录无法立即解决的问题到 ROADMAP

验收标准：

- 5 个用户中至少 4 个能在 30 分钟内跑通 quickstart
- 5 个用户中至少 3 个能在 60 分钟内实现自定义策略
- 收集至少 10 条可执行的改进建议
- 修复至少 3 个用户反馈的 critical 问题

决策点：
- 如果 < 3 个用户能跑通 → 推迟发布，重做 Phase 3/5
- 如果 API 理解困难 → 重做 Phase 5 文档
- 如果反馈积极 → 继续发布 0.1.0

## 不做事项

第一版高质量开源不做以下事项：

- 不把 Web UI 作为主功能发布（可作为 jshs-web 单独包，或 0.2.0 特性）。
- 不把 V2 混入主包（V2 保持独立项目）。
- 不把 generated 策略作为默认策略库发布（避免内部资产变成公开入口）。
- 不为了文件数强行合并 `backtest` 内部模块（保持功能稳定，用 `_internal` 隐藏复杂度）。
- 不在 README 中承诺不可复现的性能数字（Phase 6.5 基准测试支持）。
- 不把内部历史计划、管理报告、归档截图放在用户第一层文档中（移到 docs/archive/ 或删除）。
- 不维护旧根目录导入路径作为公开 API（`from backtest...` 只在内部使用）。
- 不在第一版实现所有想要的功能（聚焦核心价值，其他功能放入 ROADMAP）。

## 时间规划总览

| Phase | 目标 | 工期 | 累计 | 风险 |
|-------|------|------|------|------|
| Phase 0 | 冻结和审计 | 0.5 周 | 0.5 周 | 低 |
| Phase 1 | 公开包骨架 | 1 周 | 1.5 周 | 低 |
| Phase 2.5 | 适配验证（新增） | 0.5 周 | 2 周 | 中 |
| Phase 2 | 薄门面适配 | 2 周 | 4 周 | 高 |
| Phase 3 | 示例和数据 | 1 周 | 5 周 | 中 |
| Phase 3.5 | 交互体验（新增） | 1 周 | 6 周 | 低 |
| Phase 4 | 内部收口 | 1 周 | 7 周 | 中 |
| Phase 5 | 文档和 API | 1 周 | 8 周 | 低 |
| Phase 5.5 | 社区基础（新增） | 0.5 周 | 8.5 周 | 低 |
| Phase 6 | CI 和发布 | 1 周 | 9.5 周 | 低 |
| Phase 6.5 | 差异化展示（新增） | 1 周 | 10.5 周 | 低 |
| Phase 7 | Beta 测试（新增） | 1 周 | 11.5 周 | 中 |

**总工期**：11.5 周（约 3 个月）

**安全预算**：14 周（预留 20% 缓冲应对意外复杂度）

**关键路径**：Phase 0 → 1 → 2.5 → 2 → 3 → 4 → 5 → 6 → 7（必须串行）

**可并行**：Phase 6.5（差异化展示）可以与 Phase 7（Beta 测试）部分并行

## 优先级排序（如果时间有限）

### Must Have（必须做，否则 < 8 分）

1. **Phase 0-1**：基础架构（冻结 + 骨架）
2. **Phase 2.5**：适配验证（避免 Phase 2 失败）
3. **Phase 2**：薄门面适配
4. **Phase 3**：示例和 sample data
5. **Phase 4**：内部收口，确保公开包不暴露旧顶层模块
6. **Phase 5**：文档（README + 基础文档）
7. **Phase 6**：CI 和发布

### Should Have（应该做，达到 9 分以上）

8. **Phase 3.5**：Jupyter Notebook 教程和 `jshs.doctor`
9. **Phase 5.5**：FAQ + Troubleshooting + GitHub Discussions
10. **Phase 6.5**：性能对比（差异化证明）

### 10 分门槛（推荐发布前完成）

11. **Phase 7**：Beta 用户计划（外部验证）
12. Streamlit Demo 或在线 demo（二选一即可）
13. 至少 1 个完整案例研究和可复现性能报告

**最小可行发布**（MVP）：完成 Phase 0-6，跳过 Phase 3.5/5.5/6.5/7 → 预期评分 8/10；只能作为 `developer preview` 或 `0.1.0a`。

**高质量 0.1.0 发布**：完成 Phase 0-7，且通过 Beta 验证和性能证据审计 → 发布前预期评分 10/10；发布后仍需用维护活跃度和外部反馈持续证明。

## 关键成功指标（KPI）

开源 3 个月后应达到：

| 指标 | 目标 | 衡量方法 |
|------|------|---------|
| GitHub Stars | 200+ | 注意力信号（非主要指标） |
| 真实用户 | 50+ | 有 Issues/Discussions/PR 的用户 |
| PyPI 下载量 | 1000+/月 | pypistats.org |
| Issues 响应时间 | < 24h | GitHub Insights |
| 文档访问量 | 500+/月 | Google Analytics（如果配置） |
| PR 贡献者 | 3+ | GitHub Contributors |
| 测试覆盖率 | > 80% | codecov.io |
| 社区讨论活跃度 | 10+ discussions | GitHub Discussions |

## 风险管理

### 风险 1：Phase 2 适配层失败

**概率**：30% → 降低到 15%（通过 Phase 2.5 验证）

**影响**：项目延期 2-4 周

**缓解**：
- Phase 2.5 提前验证原型
- 准备降级方案：简化第一版 API，要求用户传 DataFrame 而不是 CSV 路径

### 风险 2：Beta 用户反馈负面

**概率**：20%

**影响**：需要重做 API/文档，延期 1-2 周

**缓解**：
- Phase 7 在正式发布前执行
- 根据反馈快速迭代
- 如果反馈非常负面，推迟到 0.1.1 修复

### 风险 3：性能对比输给竞品

**概率**：15%

**影响**：差异化价值丧失，降低项目吸引力

**缓解**：
- Phase 6.5 前确认性能优势真实存在
- 如果输了，换个对比维度（API 简洁度、横截面能力）
- 不要夸大性能，诚实展示

### 风险 4：维护者精力不足

**概率**：40%（最大风险）

**影响**：项目健康度评分低，社区流失

**缓解**：
- 设定可持续的发布节奏（每季度一版，不过度承诺）
- 使用 GitHub Actions 自动化重复工作
- 建立 "Good First Issue" 吸引贡献者
- 在 CONTRIBUTING.md 说明维护者的响应时间预期
- 考虑邀请 co-maintainer（开源 6 个月后）

### 风险 5：依赖安全漏洞

**概率**：20%

**影响**：安全评分降低，企业用户不敢用

**缓解**：
- Phase 6 配置 Dependabot
- 定期审计依赖（每月一次）
- 在 SECURITY.md 说明漏洞报告流程

## 质量门禁检查清单

开源发布前必须通过以下检查：

### 功能完整性
- [ ] `pip install -e .` 可用
- [ ] `from jshs import Strategy, Backtest, Broker` 可用
- [ ] 三个 examples 离线可运行
- [ ] Jupyter Notebooks 可执行
- [ ] `python -m jshs.doctor` 环境检查通过

### 文档完整性
- [ ] README 第一屏能让陌生用户理解项目
- [ ] 文档站点可访问（GitHub Pages）
- [ ] API Reference 完整
- [ ] FAQ 至少 10 个问题
- [ ] Troubleshooting 覆盖常见错误

### 代码质量
- [ ] ruff check 通过（零警告）
- [ ] mypy 通过（公开 API 100% 类型注解）
- [ ] pytest 通过（核心测试覆盖率 > 80%）
- [ ] 所有 examples 在 CI 中测试

### 社区治理
- [ ] `LICENSE` 文件存在（推荐 MIT 或 Apache 2.0）
- [ ] `CONTRIBUTING.md` 存在
- [ ] `SECURITY.md` 存在
- [ ] `CODE_OF_CONDUCT.md` 存在
- [ ] `CHANGELOG.md` 存在（遵循 Keep a Changelog 格式）
- [ ] `ROADMAP.md` 存在
- [ ] GitHub Discussions 已启用
- [ ] Issue/PR 模板存在

### CI/CD
- [ ] CI 覆盖 Windows 和 Linux
- [ ] CI 测试 Python 3.11 和 3.12
- [ ] 代码覆盖率报告配置（codecov.io）
- [ ] 文档自动部署配置
- [ ] Dependabot 配置

### 安全合规
- [ ] 没有私有配置、秘钥、数据库连接字符串泄漏
- [ ] 没有本地输出路径和缓存进入发布包
- [ ] `.gitignore` 正确配置
- [ ] `pyproject.toml` 的 `include`/`exclude` 正确配置

### 性能验证
- [ ] 性能基准测试可运行
- [ ] README 中的性能数字有测试支持
- [ ] 性能回归检测配置（可选）

### Beta 验证
- [ ] 至少 3 个外部用户跑通 quickstart
- [ ] 至少 2 个外部用户实现自定义策略
- [ ] 收集至少 10 条反馈
- [ ] 修复 Top 3 critical 问题

## 发布流程

### 0.1.0-rc1（Release Candidate）

**时间**：Phase 6 完成后

**目标**：内部验证 + Beta 用户测试

**步骤**：
1. 打 tag：`git tag v0.1.0-rc1`
2. 发布到 TestPyPI：`python -m build && twine upload --repository testpypi dist/*`
3. 邀请 Beta 用户安装：`pip install -i https://test.pypi.org/simple/ jshs`
4. 收集反馈（Phase 7）
5. 修复问题

### 0.1.0（正式版）

**时间**：Phase 7 完成后

**前置条件**：
- 所有质量门禁通过
- Beta 反馈的 critical 问题已修复
- 文档已更新

**步骤**：
1. 更新 CHANGELOG.md
2. 更新版本号：`pyproject.toml` 和 `jshs/__init__.py`
3. 打 tag：`git tag v0.1.0`
4. 推送 tag：`git push origin v0.1.0`
5. GitHub Release workflow 自动触发
6. 自动发布到 PyPI
7. 自动部署文档
8. 发布公告：
   - GitHub Discussions
   - 知乎/Reddit（如果适用）
   - 量化社区

### 0.1.1（维护版本）

**时间**：0.1.0 发布后 2-4 周

**目标**：修复用户反馈的 bug，不添加新功能

**步骤**：同 0.1.0

### 0.2.0（功能版本）

**时间**：0.1.0 发布后 3 个月

**功能规划**：根据 ROADMAP 和用户反馈确定

**可能特性**：
- 分钟级回测支持
- 实盘接口适配器
- Web UI（可选）
- 风险指标扩展

## 开源发布判定

满足以下条件才建议以高质量开源项目公开。未满足 10 分条件时，可以发布 `0.1.0a` / `developer preview`，但不应作为正式 0.1.0 推广。

### Developer Preview 条件

- [ ] `pip install -e .` 可用。
- [ ] `from jshs import Strategy, Backtest, Broker` 可用。
- [ ] 至少 1 个 quickstart example 可离线运行。
- [ ] README 明确标注 developer preview、当前限制和不稳定 API。
- [ ] `LICENSE` 存在。
- [ ] 没有真实秘钥、私有数据、缓存和输出产物进入发布包。

### 10 分 0.1.0 条件（必须全部满足）

- [ ] `opensource-release` 分支或独立公开仓库第一屏干净，不暴露 `web/`、`projects/engine_v2/`、`projects/engine_v3/`、内部管理材料和 generated 策略。
- [ ] `pip install jshs` 可用（PyPI 或 release wheel），fresh venv 中可直接 `from jshs import Strategy, Backtest, Broker`。
- [ ] README、examples、docs、API reference 只使用 `jshs` 公开 API。
- [ ] wheel 不把 `backtest`、`core`、`data`、`strategies` 作为用户可见的公开顶层入口；旧路径若仍存在，只能是内部迁移分支细节。
- [ ] 三个 examples 离线可运行（Windows + Linux CI 验证）。
- [ ] Jupyter Notebooks 可执行，且至少 1 个 notebook 可在 GitHub 预览核心图表。
- [ ] `python -m jshs.doctor` 可检查 Python 版本、依赖、sample data 和 examples。
- [ ] README 第一屏能让陌生用户在 30 秒内理解项目定位、安装方式、quickstart 和限制。
- [ ] `docs/quickstart.md`、`strategy_guide.md`、`data_guide.md`、`api_reference.md`、`faq.md`、`troubleshooting.md` 完整。
- [ ] `LICENSE`、`CONTRIBUTING.md`、`SECURITY.md`、`CHANGELOG.md`、`ROADMAP.md`、`CODE_OF_CONDUCT.md` 存在。
- [ ] GitHub Discussions、Issue 模板、PR 模板和贡献路径可用。
- [ ] CI 覆盖 Windows 和 Linux，Python 3.11 和 3.12。
- [ ] `ruff`、`mypy`、`pytest`、offline smoke、examples、docs build 全部在 CI 通过。
- [ ] 公开 API 类型注解 100%，核心公开 API 测试覆盖率不低于 80%。
- [ ] `pyproject.toml` 拆分 base / plot / db / web / dev extras，quickstart 不依赖数据库、Tushare 或 Web。
- [ ] 默认配置和 sample data 不指向 generated 策略、MySQL、Tushare 或私有路径。
- [ ] 秘钥扫描、私有路径扫描、大文件扫描和 package include/exclude 审计通过。
- [ ] Dependabot 或等价依赖安全扫描配置完成，SBOM 可选但推荐。
- [ ] README 中所有性能数字都有 benchmark 命令、数据规模、机器信息和输出样例支持。
- [ ] 至少 1 个完整案例研究可复现。
- [ ] Beta 验证通过：至少 3 个外部用户 30 分钟内跑通 quickstart，至少 2 个外部用户 60 分钟内实现自定义策略。
- [ ] Beta 反馈中的 critical 问题已修复，无法立即解决的问题进入 ROADMAP。

### 判定标准

- **只满足 Developer Preview 条件** → 可发布 `0.1.0a`，评分 6-7/10。
- **满足 Phase 0-6 但缺 Beta/性能证据/交互体验** → 可发布 `0.1.0rc`，评分 8/10。
- **满足全部 10 分 0.1.0 条件** → 推荐公开推广，发布前评分 10/10。

## 10 分评分模型

基于 2025 年开源项目评价标准（[OpenSSF](https://best.openssf.org/Concise-Guide-for-Evaluating-Open-Source-Software)、[MCP 生态系统](https://gist.github.com/NathanNorman/0b4214e89c87be58c036e26932cdba57)），完整实施本计划后的发布前预期评分：

| 维度 | 改进前 | 10 分版 | 关键提升 |
|------|--------|---------|---------|
| **用户体验** (25%) | 8/10 | **10/10** | `jshs` 公开 API、离线 examples、Notebook、`jshs.doctor`、可视化结果 |
| **文档质量** (20%) | 7/10 | **10/10** | README、文档站、API reference、FAQ、Troubleshooting、迁移/数据指南 |
| **技术基础设施** (20%) | 9/10 | **10/10** | CI 矩阵、ruff、mypy、coverage、examples/docs build、benchmark workflow |
| **项目健康度** (15%) | 6/10 | **10/10** | Discussions、ROADMAP、issue/PR 模板、Beta 反馈、发布节奏和维护承诺 |
| **安全与合规** (10%) | 8/10 | **10/10** | LICENSE、SECURITY、secret scan、依赖扫描、package 审计、SBOM 推荐 |
| **差异化价值** (10%) | 7/10 | **10/10** | 可复现性能基准、A 股日线专精、横截面策略案例、技术亮点文档 |

**加权总分**：
- 用户体验：10 × 0.25 = 2.5
- 文档质量：10 × 0.20 = 2.0
- 技术基础设施：10 × 0.20 = 2.0
- 项目健康度：10 × 0.15 = 1.5
- 安全与合规：10 × 0.10 = 1.0
- 差异化价值：10 × 0.10 = 1.0

**发布前总分：10/10**

### 与原计划对比

| 维度 | 原计划 | 10 分版 | 提升 |
|------|--------|---------|------|
| 用户体验 | 8/10 | 10/10 | +2.0 |
| 文档质量 | 7/10 | 10/10 | +3.0 |
| 技术基础设施 | 9/10 | 10/10 | +1.0 |
| 项目健康度 | 6/10 | 10/10 | +4.0 |
| 安全与合规 | 8/10 | 10/10 | +2.0 |
| 差异化价值 | 7/10 | 10/10 | +3.0 |
| **总分** | **7.2/10** | **10/10** | **+2.8** |

### 10/10 的持续证明

发布前 10/10 代表项目具备高质量公开发布条件。发布后 6-12 个月还需要持续证明：

1. **维护活跃度**
   - 稳定的发布节奏（每季度至少一版）
   - Issue 响应时间目标 < 48h，critical bug < 24h
   - 定期 triage 和 changelog 更新

2. **外部认可**
   - 用户案例、技术博客、社区分享或第三方集成
   - 性能和 API 体验反馈持续回流 ROADMAP

3. **生态系统**
   - 第三方数据源适配器
   - 社区贡献的策略示例
   - 衍生工具（回测可视化、策略优化、报告导出）

这些不是 `0.1.0` 的发布阻塞，但会决定项目能否长期保持 10 分。

## 参考资料

- [OpenSSF: Concise Guide for Evaluating Open Source Software](https://best.openssf.org/Concise-Guide-for-Evaluating-Open-Source-Software)
- [What Makes a High-Quality Public GitHub Repository (MCP Ecosystem)](https://gist.github.com/NathanNorman/0b4214e89c87be58c036e26932cdba57)
- [Why GitHub Stars Fail as a Procurement Metric](https://radar.firstaimovers.com/github-stars-bad-procurement-metric-ai-tools-2026)
- [How to Gauge Engineering Quality from Open Repos](https://www.resumly.ai/blog/how-to-gauge-engineering-quality-from-open-repos)

---

**文档版本**：v3.0（2026-06-04）— 调整为 10 分执行版

**变更记录**：
- 修正 Phase 顺序：Phase 2.5 必须在 Phase 2 前执行
- 新增 `opensource-release` 分支/独立公开仓库边界，避免只靠 package exclude
- 明确先门面后搬家，旧根路径不能一次性大迁移
- 新增依赖分层要求：base / plot / db / web / dev extras
- 新增默认配置要求：quickstart 不指向 generated 策略、MySQL、Tushare 或私有路径
- 新增 10 分 0.1.0 发布条件和 Developer Preview 分级
- 将上一版发布前预期评分调整为 10/10
- 新增 Phase 2.5（适配验证）降低 Phase 2 失败风险
- 新增 Phase 3.5（交互体验层）提升用户体验到 10/10
- 新增 Phase 5.5（社区基础设施）提升项目健康度到 10/10
- 新增 Phase 6.5（差异化展示）提升差异化价值到 10/10
- 新增 Phase 7（Beta 用户计划）确保发布质量
- 补充详细的风险管理、KPI 指标、质量门禁清单
- 补充发布流程和版本规划
- 总工期从模糊的"3-4 周"明确为 11.5 周（安全预算 14 周）
- 预期评分从 7.2/10 提升到 10/10
