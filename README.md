# JSHS 急速回测系统

高性能 A 股日线回测系统，专注策略原型开发、批量回测和可复现研究。

Complete daily A-share backtesting workspace for strategy prototyping, batch
backtests, Web strategy-library review, and reproducible full-source delivery.
The supported source surface: the complete V1 workspace. Generate its
curated public candidate with `python tools\export_full_repo.py --clean`.

## 核心特性

**策略开发**
- Codex 驱动的策略生成工作流，支持规则策略的快速迭代
- 75 个可加载策略源码：73 个完整市场 panel、1 个单股、1 个固定配置；其中包含 27 个 Web 独立副本
- 面板原生执行：完整市场数据作为对齐数组处理，最小化开销
- 两种作者模式：规则/因子公式（分组 DataFrame）和专家数组路径

**回测引擎**
- 五种静态引擎预设：legacy、slot、slot_broker、broker、fixed_rebalance
- 三种运行模式：curve（净值曲线）、assess（交易评估）、single（单股测试）
- Schema-v2 不可变结果：带原子发布的版本化 artifact generations
- A 股语义：T+1、涨跌停、停牌、成交量限制

**Web 策略库**
- 策略目录：搜索、筛选、批量回测
- 详情页面：指标、净值曲线、收益分析、持仓、成交明细
- 策略对比：同时比较 2-4 个策略的净值、超额收益、相关性
- 维护后台：策略上传、数据刷新、版本更新（仅限可信管理员）

**数据与验证**
- 本地股票列表和交易日历 + Parquet panel；运行时指数行情由 AkShare 提供
- 不可变 panel 快照，带 SHA-256 完整性校验
- 完整质量门禁：75%+ 覆盖率、类型检查、前端单测、零漏洞审计
- 研究可复现性：冻结协议、审计轨迹、配对基准测试

## 快速开始

**安装依赖**

```powershell
python -m venv .venv
.\.venv\Scripts\activate
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

**配置**

```powershell
# 完整配置说明：config/config.example.ini
# 真实 Panel 快速覆盖：
Copy-Item config\config.quickstart.ini config\config.local.ini
```

**验证安装与本地价格 smoke**

```powershell
# token-free 本地价格冒烟测试，不需要数据库或外部行情文件
python tests\test_offline_smoke.py
```

**使用真实 Panel 运行 V1**

```powershell
# Panel 目录必须同时包含以下三个文件：
# stock_daily.parquet、stock_basic.csv、trade_calendar.csv
python main.py
```

**启动 Web**

```powershell
# Web 可启动；执行真实回测仍需要 Panel 数据包，指数择时需要 AkShare 网络或本地 fixture
python -m web
```

真实 Panel 的维护端构建、运行端 sidecar 和 AkShare 前置条件见
[`docs/full/data_onboarding.md`](docs/full/data_onboarding.md)。

## 策略开发工作流

**使用 Codex 创建策略**

1. 从默认模板开始：`strategies/templates/iterative_template.py`
2. 在 `strategy_library/generated/<name>.py` 实现你的策略
3. 运行回测并迭代：

```powershell
python tools\codex_strategy.py backtest `
  --module strategy_library.generated.<name> `
  --start 20240101 --end 20260630
```

4. 查看 `summary.json` 中的结构化结果
5. 继续修改直到所有目标指标达标

进入生产或 `validated` 前，策略参数必须按业务量纲圆整后再参与实际信号计算：比例/收益率按百分比
百分点或固定业务步长圆整（例如 `0.04` 表示 4%、`0.085` 表示 8.5%）、比率通常一位业务小数、
窗口/持有期/数量/金额使用整数。圆整不是只改报告显示，
也不是把 `0.04` 直接变成整数 `0`；圆整后的源码必须重新完成样本外、成本和稳健性验证。

**因子研究候选入口**

因子 CLI 和 Web 只读工作区仍与策略执行隔离。因子目录的 `config.ini` 是 RunContract 的权威配置，
配置 canonical hash 会绑定运行身份；源码重复声明不一致时返回 `Invalid`。

```powershell
python tools\codex_factor.py check --module factor_library.generated.<name> --config <name>.config.ini
python tools\codex_factor.py evaluate --module factor_library.generated.<name> --config <name>.config.ini --panel <panel.csv>
python web\server.py
```

M5 示例位于 `web/factor_library/m5/`，只使用静态股票池 `300/301/688`，当前结果仍是
`Diagnostic`，不能解释为真实绩效结论。

**策略合约示例**

```python
from strategies.api import BaseStrategy, FeatureBatch, SignalBatch, compute_feature_batch, compute_signal_batch

class Strategy(BaseStrategy):
    STRATEGY_META = {
        "strategy_contract_version": "2.0",
        "execution_mode": "panel",
        "feature_scope": "stock",
        "sort_spec": ["-momentum"],
        "portfolio_num_j": 3,
        "portfolio_num_i": 2,
    }

    def compute_features(self, df):
        """在完整 panel DataFrame 上计算特征"""
        df = df.sort_values(["stock_code", "trade_date"])
        df["momentum"] = df.groupby("stock_code")["close"].pct_change(20)
        return compute_feature_batch(df, ["momentum"])

    def compute_signals(self, df):
        """生成买卖信号"""
        buy_raw = df["momentum"] > 0.15
        sell_raw = df["momentum"] < -0.05
        return compute_signal_batch(df, buy_raw, sell_raw, ["momentum"])
```

**可选发现命令**

```powershell
# 查看可用字段
python tools\codex_strategy.py fields --configured

# 查询高级能力（市场特征、择时、板块等）
python tools\codex_strategy.py capabilities --runtime v1 --available-only

# 生成脚手架
python tools\codex_strategy.py scaffold --name <name> --profile rule --runtime v1
```

## Web 应用

**启动服务**

```powershell
python -m web
```

默认访问 `http://127.0.0.1:5000`

**生产部署**

```powershell
# 设置环境变量
$env:WEB_SERVE_MODE = "production"
$env:WEB_ADMIN_TOKEN = "your_high_entropy_token_here"  # 至少 32 字符
$env:WEB_PUBLIC_ORIGIN = "https://your-domain.com"     # 如果使用 TLS 反代
$env:WEB_THREADS = "8"                                  # 1-64，默认 4

python -m web
```

**安全注意事项**
- `WEB_ADMIN_TOKEN` 等同于代码执行凭据
- 上传的策略代码拥有 Web 进程的完整文件系统、网络和凭据权限
- 仅上传可信管理员的代码，静态检查不是沙箱
- 远程部署必须使用 TLS 或受控 VPN、高熵 token、限速和审计日志

**前端开发**

```powershell
cd web\frontend
npm ci
npm run dev          # 开发服务器
npm run test:unit    # 单元测试（90% statements, 80% branches）
npm run build        # 生产构建
```

## 本地验证

**变更感知规划器**

```powershell
python tools\verify_changed.py           # 输出最小验证计划
python tools\verify_changed.py --execute # 执行自动化 gates
```

**专项检查**

```powershell
# 离线冒烟测试
python tests\test_offline_smoke.py

# Codex 能力门禁（修改模板/能力/工具时必需）
python tools\llm_authoring_gate.py

# 性能快速诊断
python tools\perf_smoke.py --quick
python tools\hotpath_smoke.py --quick

# 固定 TopN 切片
python tools\check_topn_slice.py --date 2025-05-16 --top 10

# S8 离线策略阶段 digest；只比较显式快照，不接入生产回测
python tools\strategy_migration_digest.py freeze --snapshot <stage-snapshot.json> --output-dir <evidence-dir>
python tools\strategy_migration_digest.py compare --baseline <baseline-evidence>\manifest.json --candidate <candidate-evidence>\manifest.json

# S8 Web 策略库 owner inventory；inventory_only/captured 不等于迁移等价完成
python tools\strategy_migration_matrix.py inventory --repo-root . --scope web_strategy_library --expected-owner-count 27 --output <inventory.json>
python tools\strategy_migration_identity_map.py --inventory <inventory.json> --output <per-owner-run-identities.json>
python tools\strategy_migration_matrix.py bind --inventory <inventory.json> --identity-map <per-owner-run-identities.json> --output <bound-matrix.json>
python tools\strategy_migration_evidence.py record --matrix <bound-matrix.json> --owner <owner-path> --stage-manifest <stage-manifest.json> --output <captured-matrix.json>
python tools\strategy_migration_index_fixture.py --output-dir <index-fixture-dir> --codes 399006.SZ,000001.SH,000905.SH
python tools\strategy_migration_local_capture_batch.py --matrix <inventory.json> --output-dir <local-batch-dir> --panel-path data/panel_cache/stock_daily.parquet --stock-basic data/panel_cache/stock_basic.csv --trade-calendar data/panel_cache/trade_calendar.csv --auxiliary-data-dir <index-fixture-dir> --allow-index --stock-codes <explicit-codes>
python tools\strategy_migration_web_pair.py --candidate-root <local-batch-dir> --output-dir <web-pair-dir> --panel-path data/panel_cache/stock_daily.parquet --stock-basic data/panel_cache/stock_basic.csv --trade-calendar data/panel_cache/trade_calendar.csv --auxiliary-data-dir <index-fixture-dir> --stock-codes <explicit-codes>
python tools\strategy_migration_web_runtime_pair.py --baseline <pre-typed-matrix.json> --candidate <typed-matrix.json> --output <runtime-pair-report.json>
python tools\strategy_migration_equivalence.py --baseline <pre-typed-matrix.json> --candidate <typed-matrix.json> --pair-report <runtime-pair-report.json> --output <equivalent-matrix.json>
python tools\strategy_migration_matrix.py audit --matrix <equivalent-matrix.json> --require-complete
```

**完整质量门禁**

```powershell
$fullGateSha = git rev-parse HEAD
python tools\full_quality_gate.py `
  --profile ci `
  --gate-set required `
  --include-web-build `
  --json-out "output/tools/full_quality_gate/local-ci-$fullGateSha.json"
```

push/PR 的产品 CI 只运行 `required` 集合。性能/hotpath、论文与 D4/外部验证合同属于
`additional` 集合，由定时或手工工作流运行；发布候选使用 `--gate-set all` 将两套报告合同合并到同一
commit-bound 证据中。

当前门槛：
- Python 测试：2429 passed, 85.48% statement / 70.52% branch
- 前端白名单：98.65% / 92.80%
- 前端全源：77.52% / 65.62% / 74.25% / 80.64%
- 零 npm 漏洞

## Panel 数据管理

**构建可分发数据包（维护者）**

本地开发环境可使用 `build_panel_parquet.py` 从 MySQL 单股表快速构建 Panel；它会使用 TuShare
获取股票目录和交易日历，并在 panel 旁边写出 `stock_basic.csv` 与 `trade_calendar.csv`：

```powershell
$env:TUSHARE_TOKEN = "..."
$env:MYSQL_PASSWORD = "..."
python tools\build_panel_parquet.py --db stock_data --verify
```

Web 管理后台不调用该脚本，而是调用 `tools/update_panel_online.py --mode auto`：已有 Panel 时按
manifest 的 `max_trade_date` 之后的交易日使用 TuShare `daily(trade_date=...)` 增量更新；无 Panel
时使用 `pro_bar` 全量生成。在线请求频率和重试可通过 `PANEL_TUSHARE_MIN_INTERVAL_SEC`、
`PANEL_TUSHARE_RETRY_ATTEMPTS`、`PANEL_TUSHARE_RETRY_DELAY_SEC` 等环境变量调整。

运行时路径覆盖顺序和指数 AkShare 网络前置条件见 [`docs/full/data_onboarding.md`](docs/full/data_onboarding.md)。

**冻结快照**

```powershell
# 将可变 cache 冻结为不可变版本
python tools\manage_panel_snapshots.py freeze `
  --panel data/panel_cache/stock_daily.parquet `
  --snapshot-root data/panel_snapshots

# 检查快照
python tools\manage_panel_snapshots.py inspect --snapshot-root data/panel_snapshots

# 激活特定快照
python tools\manage_panel_snapshots.py activate `
  --snapshot-root data/panel_snapshots `
  --dataset-id <dataset-id>
```

Panel 身份由 `dataset_id`、`content_sha256`、`semantic_fingerprint`、`source_config_hash` 和规范 manifest hash 组成。只有 schema-v3 manifest 才支持稳定身份。

## Artifact 管理

**检查和回切 generations**

```powershell
# CLI 回测产物
python tools\manage_artifact_generations.py --output-root output list
python tools\manage_artifact_generations.py --output-root output inspect current
python tools\manage_artifact_generations.py --output-root output activate <generation-id>
python tools\manage_artifact_generations.py --output-root output prune --keep-last 3

# Web 策略缓存
python web\tools\manage_cache_generations.py prune --keep-last 3
```

所有产物发布流程：staging → 验证（manifest/READY/size/SHA-256）→ 原子 `current.json` 切换

## 固定配置回测

无需策略模块，直接回测固定权重组合：

```powershell
python tools\run_static_allocation_backtest.py `
  --symbol-type etf `
  --start 20240101 --end 20260702 `
  --weights '{"159919.SZ":0.30,"511010.SH":0.15,"511260.SH":0.40,"518880.SH":0.075,"510170.SH":0.075}'
```

或在 `config/config.local.ini` 中配置：

```ini
[portfolio]
engine = fixed_rebalance

[fixed_rebalance]
target_weights = {"159919.SZ":0.30,"511010.SH":0.15,"511260.SH":0.40,"518880.SH":0.075,"510170.SH":0.075}
symbol_type = etf
rebalance_frequency = month_start
```

然后运行 `python main.py`

## 发布检查

完整 V1 工作区是唯一维护的实现和发布表面。

**导出公共候选**

```powershell
python tools\export_full_repo.py --clean
python tools\audit_full_public_surface.py --root .tmp/jshs/public-repos/full_public_repo

# 在导出的目录中验证
cd .tmp/jshs/public-repos/full_public_repo
python tools\smoke_full_public_repo.py
```

**性能基准**

V1 panel-native 破坏性重构有独立的可复现基准：

```powershell
# 验证冻结输入
python tools\benchmark_v1_panel_native.py verify-inputs

# 正式配对 A/B（需要两个独立的 clean worktrees）
python tools\benchmark_v1_panel_native.py paired `
  --baseline-worktree <baseline-clean-worktree> `
  --candidate-worktree <candidate-clean-worktree>

# S9 DecisionBatch correctness-only（固定 P1 vectorized + P4 broker；不采集性能/RSS）
python tools\benchmark_v1_panel_native.py correctness `
  --baseline-worktree <baseline-clean-worktree> `
  --candidate-worktree <candidate-clean-worktree> `
  --cases P1,P4

# S9 最小 no-regression（最多 1 次 warmup + 3 次交替 pair）
python tools\benchmark_v1_panel_native.py mini-performance `
  --baseline-worktree <baseline-clean-worktree> `
  --candidate-worktree <candidate-clean-worktree> `
  --cases P1,P4 --warmups 1 --pairs 3
```

S9 两个受限命令的 JSON 报告分别记录 `correctness_equal`、`performance_no_regression`、`valid` 和
`passed`；本轮 P1/P4 correctness digest exact 一致，受限 mini no-regression 结果仅作辅助诊断。
现有 Web 策略库的
27 个 owner 已通过结果/缓存健康、迁移回归和精简性能不回退验收，统一重构计划按该口径完成。
固定 P1-P5、15-pair、bootstrap 的正式性能 A/B 仍是独立发布协议，不由本轮收口结果替代。

## 研究可复现性

项目包含 SoftwareX 论文的完整评估证据：

- **纵向案例**：22 轮迭代搜索，21 次源码转换，完整审计轨迹
- **前瞻多任务**：6 个规则家族 → 28 个有效候选 → 6 个首次达标策略
- **封存验证**：6 个终端策略在 2024-2025 封存数据上的联合目标测试（0/6 通过）
- **合约基准**：162 样本检测 JSHS 108/108 vs 通用对比器 0/108 建模故障
- **性能测量**：7 个案例、20 对内部等价性声明的精确输出一致性

重放命令：

```powershell
# 工作流轨迹审计
python -m tools.paper_experiments.workflow_trace_audit `
  --output output/paper_experiments/reproduction/workflow_trace_audit.json

# 前瞻多任务工作流
python -m tools.paper_experiments.prospective_multitask_workflow `
  --evidence-root output/paper_experiments/prospective_multitask_workflow_20260814 `
  audit

# 最终策略重放
python tools/paper_experiments/final_strategy_replay.py `
  --protocol tools/paper_experiments/protocol_codex_system_validation_v2_20260812.json `
  --output-dir output/paper_experiments/reproduction/final_strategy_replay_v2

# 合约基准
python tools/run_paper_experiments.py contracts `
  --protocol tools/paper_experiments/protocol_contract_benchmark_20260812.json `
  --output-dir output/paper_experiments/reproduction/contracts

# 性能实验
python tools/run_paper_experiments.py performance `
  --protocol tools/paper_experiments/protocol_codex_system_validation_v2_20260812.json `
  --output-dir output/paper_experiments/reproduction/performance
```

冻结协议、终端源码和封存证据的 SHA-256 哈希值见 `docs/paper_submission/supplementary_material.md`

## 架构概览

```
main.py → app/ → backtest/orchestration/ → engines/ → result/
          ↓                                    ↓
    strategies/api ← strategy_library/    decisions/
          ↓                                    ↓
    panel_native/ (sealed arrays)      panel_native/
```

**关键模块**
- `app/`：会话编排、配置校验、策略加载、引导
- `backtest/orchestration/`：模式路由、信号 pipeline、引擎组合根
- `backtest/panel_native/`：密封 panel、位置索引、只读列存储
- `backtest/engines/`：五个静态引擎预设（不可变内置注册表）
- `backtest/result/`：Schema-v2 `RunResult` 与显式执行 artifacts
- `strategies/`：策略 API、加载器、校验、模板
- `strategy_library/`：具体策略（builtin/generated/custom/validated）
- `data/`：行情读取器、交易日历、panel 快照
- `web/`：Flask 后端 + Vue 3 前端
- `tools/`：101 个 Python 工具（验证、基准、authoring）

**设计原则**
- 性能优先：panel 一次密封，数组传递，惰性导入，125 模块预算（WP-46/47 owner split 后精确棘轮）
- 确定性：排序文件列表、稳定 DataFrame 顺序、SHA-256 验证
- 不可变性：密封 panel、冻结快照、原子 generation 发布
- 显式合约：类型化 decision/payload、静态引擎注册表、无反射 accessor

## 文档

- **操作手册**：`docs/handbook.md`（V1 运行合同、配置、验证）
- **架构**：`docs/architecture/CURRENT_ARCHITECTURE.md`
- **策略 API**：`strategies/API.md`（公共合同、生命周期、能力）
- **变更路由**：`docs/CHANGE_RECIPES.md`（变更 → 验证映射）
- **产品边界**：`docs/PRODUCT_BOUNDARY.md`
- **工具索引**：`tools/INDEX.md`（101 个工具分类）
- **论文材料**：`docs/paper_submission/README.md`

## 配置

核心配置文件：`config/config.ini`（或 `config.local.ini` 本地覆盖）

**关键设置**

```ini
[backtest]
start_time = 20240102
end_time = 20260623
universe_prefixes = 300,301,688  # 创业板、科创板
exclude_st = 1
signal_available_at = after_close
exec_buy_timing = next_open
exec_sell_timing = signal_close
exec_allow_after_hours_fixed_price_sell = 1  # 仅限 300/301/688 股票池的盘后固定价格卖出假设

[portfolio]
engine = legacy  # legacy | slot | slot_broker | broker | fixed_rebalance
initial_capital = 1000000
lot_size = 100

[transaction_cost]
enable = 1
commission_rate = 0.0003
stamp_duty_rate = 0.0005
slippage_bps = 5
```

环境变量优先级更高：运行时常用 `LOCAL_DATA_DIR`、`TRADE_CALENDAR_PATH`、`MYSQL_DAILY_FIELDS`、
`WEB_ADMIN_TOKEN`、`WEB_SERVE_MODE`；`TUSHARE_TOKEN` 仅供数据维护工具使用。

## 本地存储

- `output/`：命名运行结果、不可变 generations、审计报告、证据
- `.cache/jshs/`：可重建依赖（模型、Numba 缓存）
- `.tmp/jshs/`：临时工作树、公共仓库副本、对比 scratch
- `output/logs/`：运维日志（运行日志随其产物保存）

覆盖根目录：`JSHS_CACHE_ROOT`、`JSHS_TMP_ROOT`、`JSHS_LOG_ROOT`

**清理过期内容**

```powershell
python tools\output_gc.py migrate --older-than-hours 24
python tools\output_gc.py prune --older-than-hours 168
python tools\output_gc.py logs --retention-days 30
```

默认 dry-run；添加 `--apply` 实际执行

## 限制与范围

**当前边界**
- 主项目仅运行 V1 引擎；V2/V3 是独立项目
- 日线级回测，不支持分钟/tick 数据
- A 股市场语义（T+1、涨跌停、停牌）
- 本地/同机部署；跨主机协调需要外部服务

**不可信代码隔离**
- Web 上传的策略不在沙箱中运行
- 策略拥有 Web 进程的文件系统、网络、凭据权限
- 跨主机协调、资源隔离、不可信策略执行需要部署层容器/进程边界

**研究声明**
- SoftwareX 论文评估用户监督的 Codex 规则策略工作流
- 不声称零干预自主、未来盈利能力或人类生产力对比
- 封存测试中 0/6 策略通过联合目标（非选择性报告）
- 合约基准隔离领域故障可见性（不是 agent 反馈或替代回测器结果）

## 依赖

**核心**
- Python 3.11+
- Pandas、NumPy、SQLAlchemy
- Flask、Waitress
- AkShare（运行时指数行情，无需 token）
- 本地 `stock_basic.csv` 和 `trade_calendar.csv`（默认与 panel 同目录）

**开发**
- Pytest、Mypy
- Node.js ^20.19.0 || ^22.12.0 || >=24.0.0
- npm（Vue 3、TypeScript、Vite）

**可选**
- TuShare token（维护者运行 `tools/build_panel_parquet.py` 构建可分发数据包；运行时和 Web 更新不依赖 MySQL）
- Git（版本控制、工作树隔离）

完整依赖见 `requirements.txt` 和 `constraints-ci.txt`

## Codex 伴侣插件

仓库包含 `plugins/jshs-strategy-research/` 的纯技能伴侣插件。它需要完整检出，不捆绑引擎、市场数据、凭据或 `output/`。

详见：
- `docs/agent/CODEX_PLUGIN.md`
- `OPEN_SOURCE_RELEASE.md`

## 许可

MIT。详见 `LICENSE`

## 贡献

当前完整 V1 工作区是唯一维护的实现。在提交 PR 前：

1. 运行变更感知验证：`python tools\verify_changed.py --execute`
2. 确保测试通过：`python -m pytest tests web/tests -q`
3. 对于策略模板/能力变更：`python tools\llm_authoring_gate.py`
4. 保持覆盖率：statement >= 84.70%, branch >= 70.30%
5. 遵循现有代码风格：4 空格缩进、snake_case、确定性排序

## 引用

如果在研究中使用本系统，请引用 SoftwareX 论文：

```bibtex
@article{jshs2026,
  title={A Rule-Strategy Backtesting System with LLM-Assisted Authoring},
  author={[待补充]},
  journal={SoftwareX},
  year={2026},
  note={[待补充 DOI]}
}
```

研究快照和封存数据已归档于 Zenodo: DOI `10.5281/zenodo.21979118`

---

**快速链接**
- [完整操作手册](docs/handbook.md)
- [策略 API 文档](strategies/API.md)
- [工具索引](tools/INDEX.md)
- [架构文档](docs/architecture/CURRENT_ARCHITECTURE.md)
- [开源发布边界](OPEN_SOURCE_RELEASE.md)
