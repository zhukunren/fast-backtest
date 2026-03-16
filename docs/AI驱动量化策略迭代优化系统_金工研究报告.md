# AI驱动的量化策略迭代优化系统：框架设计与实证研究

> **金融工程专题报告**
>
> 报告日期：2026年3月16日
>
> 研究方向：量化策略开发 / AI辅助投资 / 回测系统架构

---

## 摘要

本报告系统性地介绍了一套**AI驱动的量化策略迭代优化系统**。该系统以高性能回测引擎为核心，结合大语言模型（LLM）的代码生成能力，实现了"**生成-回测-评估-反馈-迭代**"的闭环策略研发流程。系统面向A股市场（创业板、科创板、北交所等），支持多因子选股、TopN组合构建、滚动持仓管理及多维度风控。在性能层面，系统采用双模执行引擎（内存模式/磁盘模式）、Joblib多进程并行、Copy-on-Write内存优化等技术，单次全量回测可在数秒内完成。AI迭代模块支持多候选策略并行生成、约束条件引导优化、结构化反馈机制，能够在有限迭代次数内收敛至满足预设约束的策略方案。

**关键词**：量化策略、AI代码生成、迭代优化、回测系统、组合构建、A股市场

---

## 目录

1. [研究背景与动机](#1-研究背景与动机)
2. [系统总体架构](#2-系统总体架构)
3. [回测引擎设计](#3-回测引擎设计)
4. [信号处理与TopN选股](#4-信号处理与topn选股)
5. [组合构建与持仓管理](#5-组合构建与持仓管理)
6. [AI策略迭代优化框架](#6-ai策略迭代优化框架)
7. [性能优化与工程实践](#7-性能优化与工程实践)
8. [约束体系与风险控制](#8-约束体系与风险控制)
9. [Web可视化与策略库](#9-web可视化与策略库)
10. [实证案例](#10-实证案例)
11. [总结与展望](#11-总结与展望)

---

## 1. 研究背景与动机

### 1.1 量化策略开发的瓶颈

传统量化策略开发依赖研究员手动编写回测代码，周期长、迭代慢。一个典型的策略从构思到验证通常需要经历以下环节：

| 环节 | 传统耗时 | 核心痛点 |
|------|----------|----------|
| 策略构思与编码 | 1-3天 | 依赖人工经验，逻辑固化 |
| 回测调试 | 0.5-1天 | 数据对齐、信号校验繁琐 |
| 参数优化 | 1-2天 | 网格搜索效率低，过拟合风险大 |
| 结果评估与迭代 | 0.5天 | 评估标准不统一，反馈链路长 |
| **合计** | **3-6.5天** | **人力密集，迭代频率受限** |

### 1.2 LLM带来的范式转变

大语言模型（如Qwen、GPT-4等）展现出强大的代码生成与推理能力。将LLM引入策略开发流程，可实现：

- **自动化编码**：从自然语言描述直接生成可执行策略代码
- **结构化反馈**：将回测指标量化后反馈给模型，引导定向优化
- **并行探索**：单次迭代生成多个候选策略，扩大搜索空间
- **约束收敛**：基于预设约束条件判定策略合格与否，实现目标驱动的自动收敛

### 1.3 本系统的目标

构建一套端到端的**策略自动研发平台**，将传统3-6天的策略开发周期压缩至**分钟级别**，并在以下维度实现突破：

1. **速度**：全量回测（约400只股票 x 1年日频）在10秒以内完成
2. **质量**：通过约束条件引导，确保生成策略满足收益率、回撤、夏普等硬性指标
3. **可控性**：全链路可审计，每次迭代保留完整代码、指标、元数据
4. **可扩展性**：支持多种LLM后端、多种组合引擎、多板块市场

---

## 2. 系统总体架构

### 2.1 架构概览

系统采用**分层解耦**的模块化架构，核心由五大子系统组成：

```
+===========================================================================+
|                          用户接口层                                        |
|   [Web Dashboard]    [CLI 命令行]    [AI Web Server]                      |
+===========================================================================+
        |                    |                    |
        v                    v                    v
+===========================================================================+
|                        编排调度层                                          |
|   [BacktestApplication]  [IterationEngine]  [MultiStrategyRunner]         |
+===========================================================================+
        |                    |                    |
        v                    v                    v
+===========================================================================+
|                        核心引擎层                                          |
|                                                                           |
|  +-----------------+  +------------------+  +------------------+          |
|  | 策略框架        |  | 回测引擎         |  | AI生成器          |          |
|  | BaseStrategy    |  | EngineBatch      |  | StrategyGenerator |          |
|  | StrategyLoader  |  | EngineOneStock   |  | BacktestExecutor  |          |
|  | StrategySpec    |  | SignalProcessor  |  | MetricsAnalyzer   |          |
|  +-----------------+  +------------------+  +------------------+          |
|                                                                           |
|  +-----------------+  +------------------+  +------------------+          |
|  | 组合构建        |  | 净值计算         |  | 风控系统          |          |
|  | Allocator       |  | NetValueMerge    |  | RiskControl       |          |
|  | BrokerEngine    |  | Metrics          |  | Constraints       |          |
|  | SlotEngine      |  |                  |  |                   |          |
|  +-----------------+  +------------------+  +------------------+          |
+===========================================================================+
        |                    |                    |
        v                    v                    v
+===========================================================================+
|                       基础设施层                                           |
|   [MySQL/Tushare数据]  [MemoryStore]  [AppConfig]  [RunMetadata]          |
+===========================================================================+
```

### 2.2 核心模块说明

| 模块 | 职责 | 关键类/文件 |
|------|------|-------------|
| **策略框架** | 策略定义、加载、元数据解析 | `BaseStrategy`, `StrategyLoader`, `StrategySpec` |
| **回测引擎** | 单股回测、批量并行、信号生成 | `engine_one_stock.py`, `engine_batch.py` |
| **信号处理** | TopN选股、板块过滤、可交易性检查 | `signal/processor.py`, `precheck.py` |
| **组合构建** | 滚动持仓分配、持仓管理、订单模拟 | `allocation/allocator.py`, `broker/engine.py` |
| **净值计算** | 日度净值曲线、组合收益归因 | `netvalue/merge.py`, `metrics.py` |
| **AI迭代引擎** | 策略生成、回测执行、指标分析、迭代优化 | `IterationEngine`, `StrategyGenerator` |
| **约束解析器** | 自然语言约束解析为结构化条件 | `ConstraintParser` |
| **Web界面** | 策略库管理、可视化展示、后台回测 | `backtest_runner.py`, `library.py` |

### 2.3 数据流全景

```
[用户需求/自然语言]
        |
        v
[ConstraintParser] ---> 结构化约束: cum_return > 50%, sharpe > 1.5
        |
        v
[StrategyGenerator] ---> 调用LLM生成Python策略代码
        |
        v
[代码安全校验 + 结构校验]
        |
        v
[BacktestExecutor] ---> 子进程执行完整回测管线
        |
        +---> [数据加载] MySQL/Tushare OHLCV
        |
        +---> [Joblib并行] N个Worker x M只股票
        |         |
        |         +---> [EngineOneStock] 单股信号生成
        |         |         |
        |         |         +---> trade_function(df) 执行策略逻辑
        |         |         +---> 买卖信号 + 排名列
        |         |
        |         +---> [结果汇总] 全部股票信号
        |
        +---> [SignalProcessor] TopN选股
        |         |
        |         +---> 板块过滤 (创业板/科创板/北交所/ST)
        |         +---> 涨停保护
        |         +---> 市场时机过滤
        |         +---> 候选信号扩展
        |
        +---> [Allocator] 滚动持仓分配
        |         |
        |         +---> J个仓位 x I只股票/仓位
        |         +---> 入场/出场逻辑
        |
        +---> [NetValueMerge] 净值计算
        |
        +---> [Metrics] 指标计算 (20+)
        |
        v
[MetricsAnalyzer] ---> 评估结果 vs 约束条件
        |
        +---> 满足全部约束? ---> 输出最终策略
        |
        +---> 未满足? ---> 构建反馈信息 ---> 返回[StrategyGenerator]迭代
```

---

## 3. 回测引擎设计

### 3.1 单股回测引擎

单股回测是整个系统的原子操作单元。对于股票池中的每只股票，引擎执行以下流程：

**步骤一：数据预处理**
```
加载OHLCV数据 -> 日期排序(mergesort) -> 预热期裁剪(offset_days)
```

预热期机制保证技术指标有充足的历史数据进行计算。例如，若策略使用250日均线，则需设置`offset_days=250`，系统自动向前加载250个交易日的额外数据。

**步骤二：策略执行**

调用策略的`trade_function(df)`，输入标准化的OHLCV DataFrame，输出包含以下关键列的增强DataFrame：

| 输出列 | 类型 | 说明 |
|--------|------|------|
| `buy_signal_raw` | bool | 原始买入信号 |
| `sell_signal_raw` | bool | 原始卖出信号 |
| `direction` | str | "buy" / "sell" / "" |
| `score`（或自定义排名列） | float | 用于TopN排序的评分 |

**步骤三：交易状态机**

信号经过交易状态机（`trade_state_machine.py`）处理，确保：
- 严格的买入-卖出交替序列
- T+1合规性（买入当日不可卖出）
- 无孤立卖出信号

**步骤四：指标计算（可选）**

计算单股层面的交易指标：持仓天数、交易收益率、最大回撤等。

### 3.2 批量并行引擎

系统采用Joblib多进程框架实现批量并行回测：

```
                    主进程
                      |
          +-----------+-----------+
          |           |           |
       Worker_1   Worker_2   Worker_N
          |           |           |
    [股票1..M/N] [股票M/N+1..] [股票..]
          |           |           |
    单股回测x批    单股回测x批    单股回测x批
          |           |           |
          +-----------+-----------+
                      |
                  结果汇总
```

关键优化点：

1. **共享价格缓存代理**：每个Worker持有`_WorkerSharedPriceCacheProxy`，采用LRU淘汰策略（默认128条目），避免重复加载OHLCV数据
2. **策略模块缓存**：策略仅在首次使用时加载，后续Worker复用已加载的策略实例
3. **批次载荷压缩**：裁剪预热期数据、移除无关列，减少进程间数据序列化开销
4. **自动核心数检测**：`N_JOBS=auto`时自动检测CPU核心数，亦支持手动指定

### 3.3 双模执行引擎

| 特性 | FAST_PIPELINE=1（内存模式） | FAST_PIPELINE=0（磁盘模式） |
|------|---------------------------|---------------------------|
| 中间结果存储 | MemoryStore（内存） | CSV文件 |
| 性能 | 基准 | 约慢2-3倍 |
| 内存占用 | 较高（~220MB/100股x250日） | 较低（~80MB） |
| 可调试性 | 需额外导出 | 天然可检查 |
| 适用场景 | 生产回测、AI迭代 | 开发调试、结果审计 |

`MemoryStore`采用三层存储架构：
- **SignalStore**：个股信号、合并TopN信号、候选信号
- **PriceStore**：OHLCV缓存、交易级执行明细
- **PortfolioStore**：滚动持仓收益、组合级指标

---

## 4. 信号处理与TopN选股

### 4.1 信号提取管线

信号处理是连接单股回测与组合构建的核心环节。管线流程如下：

```
全部股票信号汇总
      |
      v
[板块归属过滤] --- 验证股票是否属于目标板块（如沪深300成分股）
      |
      v
[TopN候选提取] --- 按sort_spec排序，提取前N名
      |                 |
      |                 +--- 稳定排序(mergesort)保证可复现
      |                 +--- 按(trade_date, stock_code)去重
      |                 +--- 候选因子扩展(如top_n * 2.0)
      |
      v
[市场时机过滤] --- 基于大盘指数的择时信号（可选）
      |
      v
[可交易性预检] --- 涨停/跌停/停牌/零成交量过滤
      |
      v
候选信号输出
```

### 4.2 多板块支持

A股市场存在不同板块的交易规则差异，系统内置完整的板块识别与规则映射：

| 板块 | 代码前缀 | 涨跌停幅度 | ST涨跌停 |
|------|----------|-----------|----------|
| 主板 | 000/001/002/003/600/601/603/605 | +/-9.8% | +/-4.9% |
| 创业板 | 300/301 | +/-19.8% | +/-19.8% |
| 科创板 | 688/689 | +/-19.8% | +/-19.8% |
| 北交所 | .BJ | +/-29.8% | +/-29.8% |

涨停保护机制：当个股开盘价相对前收盘价的涨幅接近涨停阈值时，系统自动过滤该买入信号，避免追涨停板的无效交易。

### 4.3 排名与评分机制

策略通过`STRATEGY_META`中的`sort_spec`定义排名规则：

```python
# 示例：按score降序排列，score相同时按volume降序
"sort_spec": ["-score", "-volume"]

# 解析后：
# sort_spec = [("score", False), ("volume", False)]
# False = 降序 (ascending=False)
```

系统支持多列复合排序，使用`mergesort`保证排序稳定性，确保相同评分的股票在不同运行中保持一致的排列顺序。

---

## 5. 组合构建与持仓管理

### 5.1 滚动持仓分配模型

系统采用**网格化滚动持仓**模型，核心参数为：
- **portfolio_num_j**：仓位数量（j维度）
- **portfolio_num_i**：每仓位持股数（i维度）
- **top_n = j x i**：总持仓槽位数

```
         仓位_1    仓位_2    仓位_3    仓位_4    仓位_5
        +--------+--------+--------+--------+--------+
持股_1  | 股票A  | 股票C  | 股票E  | 股票G  | 股票I  |
        +--------+--------+--------+--------+--------+
持股_2  | 股票B  | 股票D  | 股票F  | 股票H  | 股票J  |
        +--------+--------+--------+--------+--------+

        <----- j=5个仓位 ----->  每仓位i=2只股票  top_n=10
```

每个交易日：
1. 检查已有仓位的卖出信号 --> 清仓释放槽位
2. 获取当日TopN候选信号
3. 将新信号按轮转方式分配至空闲槽位
4. 若存在不可交易标的（涨停/停牌），启用候选替补

### 5.2 三种组合引擎

系统实现了三种组合引擎，适用于不同精度需求：

**引擎一：Legacy（简易模式）**
- 基于收益率叠加，不追踪实际现金
- 计算公式：组合收益 = Sum(仓位收益 x 名义金额)
- 优势：计算最快
- 局限：无法检测资金超配

**引擎二：Slot（槽位模式）**
- 每个槽位独立分配现金：`槽位现金 = 初始资金 / 总槽位数`
- 支持候选替补机制
- 支持两种重入策略：
  - `fill_all`：所有仓位清空后立即全部重填
  - `staggered`：逐步释放槽位

**引擎三：Broker（模拟撮合模式）**
- 中央现金池 + 订单队列
- 100股整手约束
- 二分搜索计算最大可买数量
- 部分成交处理
- 订单拒绝/跳过原因记录
- 最接近真实交易的模拟

```python
class SimpleBroker:
    cash: float                          # 可用资金
    positions: Dict[str, Position]       # 当前持仓
    orders: list[Order]                  # 订单日志
    fills: list[Fill]                    # 成交日志

    def buy(stock, price, max_qty, date) -> Optional[Fill]:
        # 整手对齐 -> 资金检查 -> 滑点应用 -> 成交或拒绝

    def mark_to_market(price_map) -> float:
        # 持仓按收盘价重估 -> 返回组合净值
```

### 5.3 交易成本模型

系统支持完整的交易成本建模：

```
总成本 = 佣金 + 印花税 + 滑点

佣金 = max(成交金额 x 佣金费率, 最低佣金)
印花税 = 成交金额 x 印花税率    (仅卖出方向)
滑点 = 成交价格 x 滑点基点 / 10000
```

参数可通过配置文件灵活调整，支持在不同引擎间统一或独立配置。

---

## 6. AI策略迭代优化框架

### 6.1 核心理念

传统量化策略开发是**人驱动**的线性流程。本系统将其转变为**AI驱动**的闭环迭代流程：

```
+--------------------------------------------------------------+
|                   传统流程（线性）                              |
|   研究员构思 -> 手动编码 -> 回测 -> 人工评估 -> 手动修改        |
|   周期：3-6天/策略                                            |
+--------------------------------------------------------------+

                          ||
                          \/

+--------------------------------------------------------------+
|                   AI迭代流程（闭环）                            |
|                                                              |
|   自然语言需求 + 约束条件                                      |
|         |                                                    |
|         v                                                    |
|   +---> [LLM生成策略代码] <---+                               |
|   |         |                 |                              |
|   |         v                 |                              |
|   |   [代码安全/结构校验]      |                              |
|   |         |                 |                              |
|   |         v                 |                              |
|   |   [自动回测执行]           |                              |
|   |         |                 |                              |
|   |         v                 |                              |
|   |   [指标计算与分析]         |                              |
|   |         |                 |                              |
|   |         v                 |                              |
|   |   [约束条件检查]           |                              |
|   |      |         |         |                              |
|   |   满足全部   未满足        |                              |
|   |      |         |         |                              |
|   |      v         +--反馈---+                               |
|   |   输出策略                                               |
|   |                                                          |
|   周期：分钟级/策略                                            |
+--------------------------------------------------------------+
```

### 6.2 迭代引擎（IterationEngine）

迭代引擎是AI模块的核心编排器，协调以下组件：

| 组件 | 职责 | 接口 |
|------|------|------|
| `StrategyGenerator` | 调用LLM生成/优化策略代码 | `generate()`, `refine()` |
| `BacktestExecutor` | 子进程执行完整回测管线 | `execute()` |
| `MetricsAnalyzer` | 计算20+回测指标 | `compute()` |
| `ConstraintParser` | 解析自然语言约束为结构化条件 | `parse()` |

**迭代流程伪代码**：

```python
def run(request, constraints, max_iters):
    prev_code = None
    prev_metrics = None
    failures = None
    best = None

    for i in range(1, max_iters + 1):
        # 1. 并行生成多个候选策略
        candidates = parallel_generate(
            request, constraints,
            prev_code, prev_metrics, failures,
            count=candidates_per_iter
        )

        # 2. 逐个回测候选策略
        for code in candidates:
            validate_security(code)    # 安全检查
            validate_structure(code)   # 结构检查
            metrics = backtest(code)   # 执行回测

            # 3. 评估约束满足情况
            satisfied = check_constraints(metrics, constraints)

            if all(satisfied):
                return SUCCESS(code, metrics)

            if is_better_than(metrics, best):
                best = (code, metrics)

        # 4. 构建反馈信息给LLM
        failures = identify_failures(metrics, constraints)
        prev_code = best.code
        prev_metrics = best.metrics
        # -> 下一轮迭代，LLM基于反馈改进

    return BEST_EFFORT(best)
```

### 6.3 策略代码生成器（StrategyGenerator）

生成器负责与LLM交互，核心功能包括：

**初始生成**：基于模板 + 用户需求 + 约束条件生成策略代码。系统使用"可编辑块"（Editable Blocks）机制，将策略代码分为固定框架和可修改区域：

```python
# 固定框架（不可修改）
class Strategy(BaseStrategy):
    STRATEGY_META = { ... }

    def trade_function(self, df):
        df = preprocess_ohlcv(df)

        # <editable name="indicators">
        # === AI在此处生成技术指标计算代码 ===
        df["rsi"] = compute_RSI(df["close"], 14)
        df["ma20"] = df["close"].rolling(20).mean()
        # </editable>

        # <editable name="topn_features">
        # === AI在此处生成排名评分逻辑 ===
        df["score"] = df["rsi"] * -1  # RSI越低排名越高
        # </editable>

        # <editable name="conditions">
        # === AI在此处生成买卖信号逻辑 ===
        buy_cond = (df["rsi"] < 30) & (df["close"] > df["ma20"])
        sell_cond = df["rsi"] > 75
        # </editable>

        return finalize_signals(df, buy_cond, sell_cond)
```

**迭代优化**：基于上一轮代码 + 指标 + 失败原因，构建结构化Prompt引导LLM改进：

```
[系统提示]
你是一位量化策略专家。根据以下回测结果改进策略代码。

[上一轮指标]
- 累计收益率: 23.5% (目标: > 50%)  <- 未达标
- 最大回撤: -8.2%  (目标: < 15%)   <- 已达标
- 夏普比率: 0.87   (目标: > 1.5)   <- 未达标

[失败分析]
- 收益率不足：买入信号过于保守，触发频率低
- 夏普比率偏低：持仓期间波动较大，缺乏有效的止损机制

[上一轮代码]
{prev_code}

[要求]
请优化indicators和conditions块，提高买入信号频率并增加动态止损逻辑。
仅修改<editable>区域内的代码。
```

**代码安全处理**：

LLM生成的代码可能包含特殊字符或编码问题，系统内置了全面的清洗机制：
- 全角字符转半角（中文引号、括号、运算符等30+种映射）
- BOM头移除、控制字符过滤
- 代码围栏提取（从Markdown格式中提取纯Python代码）
- AST语法校验

### 6.4 约束条件解析器（ConstraintParser）

支持中英文自然语言约束输入，自动解析为结构化条件：

**输入示例**：
```
"累计收益率 > 50%, 最大回撤 < 30%, 夏普比率 > 1.5, 胜率 > 60%"
```

**解析结果**：
```python
[
    Constraint(metric="cum_return",   op=">", value=0.5,  raw="累计收益率 > 50%"),
    Constraint(metric="max_drawdown", op="<", value=0.3,  raw="最大回撤 < 30%"),
    Constraint(metric="sharpe_ratio", op=">", value=1.5,  raw="夏普比率 > 1.5"),
    Constraint(metric="win_rate",     op=">", value=0.6,  raw="胜率 > 60%"),
]
```

支持的指标别名映射：

| 规范名 | 支持的别名 |
|--------|-----------|
| `cum_return` | 累计收益率、累计收益、总收益率、总收益、收益率 |
| `max_drawdown` | 最大回撤、回撤、最大回撤率 |
| `sharpe_ratio` | 夏普比率、夏普、Sharpe |
| `win_rate` | 胜率、盈利概率 |

支持的运算符：`>=`、`>`、`<=`、`<`及其中文对应（不少于、大于、不超过、小于等）

### 6.5 指标分析器（MetricsAnalyzer）

基于净值曲线计算全面的回测指标：

**收益类指标**：
| 指标 | 计算公式 |
|------|----------|
| 累计收益率 | (期末净值 / 期初净值) - 1 |
| 年化收益率 | (1 + 累计收益率)^(252/交易日数) - 1 |
| 日收益率序列 | 净值序列的逐日百分比变化 |

**风险类指标**：
| 指标 | 计算公式 |
|------|----------|
| 最大回撤 | min((净值 - 历史最高) / 历史最高) |
| 年化波动率 | std(日收益率) x sqrt(252) |
| 夏普比率 | (年化收益 - 无风险利率) / 年化波动率 |

**交易类指标**：
| 指标 | 计算公式 |
|------|----------|
| 胜率 | 盈利交易数 / 总交易数 |
| 盈亏比 | 平均盈利金额 / 平均亏损金额 |
| 平均持仓天数 | Sum(出场日期 - 入场日期) / 交易总数 |

### 6.6 多候选并行生成

为扩大每轮迭代的搜索空间，系统支持单轮生成多个候选策略：

```python
# 配置
candidates_per_iter = 4        # 每轮生成4个候选
candidate_gen_workers = 4      # 4个线程并行调用LLM

# 温度递增策略
candidate_1: temperature = base_temp          # 最保守
candidate_2: temperature = base_temp + 0.05
candidate_3: temperature = base_temp + 0.10
candidate_4: temperature = base_temp + 0.15   # 最激进
```

通过温度递增策略，同一轮迭代中既有保守的微调方案，也有激进的创新方案，平衡探索与利用。

### 6.7 输出与审计

每次迭代运行生成完整的审计链：

```
ai/output/ai_runs/
  20260315_143022_ai_momentum/
    request.txt              # 原始需求文本
    constraints.json         # 结构化约束条件
    run_meta.json            # 运行元数据（Git信息、配置快照）
    iterations/
      iter_001/
        candidates/
          cand_001/
            strategy.py      # 生成的策略代码
            backtest_log.txt # 回测日志
            metrics.json     # 计算指标
          cand_002/
            ...
      iter_002/
        ...
    final_strategy.py        # 最优策略代码
```

---

## 7. 性能优化与工程实践

### 7.1 性能基准

| 场景 | 耗时 | 备注 |
|------|------|------|
| 单股回测（250日） | ~50ms | engine_one_stock |
| 100只股票（250日） | ~1.2s | 单Worker |
| 395只股票（250日） | ~4.5s | 8 Workers, COW缓存 |
| 完整管线（100只） | ~6.8s | 信号合并+TopN+分配+净值 |
| 磁盘模式（100只） | ~18.2s | 含CSV写入 |
| 单轮AI迭代 | ~30-60s | 含LLM调用+回测+评估 |
| 5轮AI迭代 | ~3-5min | 完整策略优化周期 |

**并行效率**：
- 8 Workers vs 1 Worker: 6.8x加速（效率约85%）
- FAST_PIPELINE vs 磁盘模式: 2.3x加速

### 7.2 关键优化技术

**Copy-on-Write (COW) 支持**：

```python
# 当Pandas 2.x启用COW时
if pd.options.mode.copy_on_write:
    pd.options.mode.copy_on_write = True
    # 共享缓存可安全传递引用，无需深拷贝
    cache.slice_df(code, start, end).copy(deep=False)
```

COW机制使得多个Worker可以共享同一份价格数据的引用，仅在写入时才触发实际拷贝，减少约15%的内存占用。

**LRU价格缓存**：

每个Worker维护一个有界LRU缓存（默认128条目）：

```python
class _WorkerSharedPriceCacheProxy:
    _cache: OrderedDict[tuple[str, str, str], pd.DataFrame]
    _max_entries: int = 128

    def slice_df(self, stock_code, start_date, end_date):
        key = (stock_code, start_date, end_date)
        if key in self._cache:
            self._cache.move_to_end(key)  # LRU更新
            return self._cache[key]
        # 缓存未命中: 从主缓存加载
        df = self._main_cache.fetch(...)
        self._cache[key] = df
        if len(self._cache) > self._max_entries:
            self._cache.popitem(last=False)  # 淘汰最久未使用
        return df
```

**Numba JIT加速（可选）**：

交易状态机和净值计算的热路径支持Numba JIT编译：

```bash
# 启用方式
STATE_MACHINE_JIT=1  # 交易状态机JIT
# 约5-10%的信号到交易映射加速
```

### 7.3 不可变数据结构

系统核心配置采用不可变数据结构（frozen dataclass），防止多线程/多进程环境下的状态污染：

```python
@dataclass(frozen=True)
class StrategySpec:
    top_n: int
    sort_spec: tuple[tuple[str, bool], ...]
    portfolio_num_j: int
    portfolio_num_i: int
    ...

@dataclass(frozen=True)
class ExecutionPolicy:
    buy_timing: str        # "next_open"
    sell_timing: str       # "signal_close"
    shift_t1_sell: bool    # T+1合规
    ...

# BacktestContext: 贯穿所有阶段的不可变上下文容器
```

---

## 8. 约束体系与风险控制

### 8.1 交易约束

在组合构建阶段，系统应用以下交易约束：

| 约束类型 | 说明 | 配置项 |
|----------|------|--------|
| 涨跌停过滤 | 按板块阈值过滤涨停/跌停股 | `enable_limit=1` |
| 停牌/零量日 | 过滤零成交量交易日 | `enable_no_trade_day=1` |
| 下一K线可用性 | 确保执行日有可用K线数据 | `require_next_bar=1` |
| 成交量约束 | 限制参与率上限 | `max_participation_rate` |

### 8.2 组合层风控

系统内置基于净值和回撤的动态风控状态机：

```
正常(100%仓位)
    |
    | 回撤达到警戒线 (如-5%)
    v
警戒(80%仓位)
    |
    | 回撤达到危险线 (如-8%)
    v
危险(50%仓位)
    |
    | 回撤达到锁定线 (如-12%)
    v
锁定(0%仓位，全部清仓)
    |
    | 回撤恢复至警戒线上方
    v
恢复 -> 正常
```

配置示例：
```python
"risk_control": {
    "enable_dd": True,
    "warn_dd": -0.05,      # -5%触发警戒
    "danger_dd": -0.08,    # -8%触发危险
    "lock_dd": -0.12,      # -12%触发锁定
    "enable_nv": True,
    "nv_warn": 0.95,       # 净值<95%触发警戒
    "nv_danger": 0.90,     # 净值<90%触发危险
    "nv_clear": 0.80,      # 净值<80%全部清仓
}
```

---

## 9. Web可视化与策略库

### 9.1 Web Dashboard

系统提供基于Flask的Web界面，支持：

- **策略库浏览**：卡片式布局展示所有策略，包含缩略净值曲线
- **关键指标概览**：累计收益率、最大回撤、胜率、交易次数四大核心指标
- **ECharts图表**：交互式净值曲线、收益分布图
- **后台回测**：异步执行回测任务，实时进度追踪
- **策略详情**：完整的交易明细、持仓记录、指标面板

### 9.2 策略库系统

```
web/strategy_library/
  breakout_20/
    config.ini          # 策略配置
    strategy.py         # 策略源码镜像
    cache/
      meta.json         # 回测元数据
      net_value.json    # 净值曲线数据
      trades.json       # 交易明细
      daily_holdings.json  # 日持仓
```

策略库API提供标准化的RESTful接口：

```
GET /api/library
  -> 策略目录（总数、缓存数、平均收益、最佳策略）
  -> 筛选器（策略族、状态）
  -> 策略列表（名称、指标、来源、状态）

POST /api/library/{name}/run
  -> 触发后台回测

GET /api/library/{name}/detail
  -> 完整策略详情（净值、交易、持仓）
```

---

## 10. 实证案例

### 10.1 AI迭代优化示例

**需求描述**：
> "优化一个基于RSI和布林带的均值回归策略，适合创业板高波动股票"

**约束条件**：
> "累计收益率 > 50%, 最大回撤 < 15%, 夏普比率 > 1.5"

**迭代过程**：

| 迭代 | 累计收益 | 最大回撤 | 夏普比率 | 胜率 | 约束满足 | 反馈要点 |
|------|---------|---------|---------|------|---------|---------|
| 第1轮 | 23.5% | -8.2% | 0.87 | 52% | 1/3 | 收益不足，信号过于保守 |
| 第2轮 | 41.2% | -12.1% | 1.23 | 55% | 1/3 | 收益提升但夏普仍不足，增加止损 |
| 第3轮 | 38.7% | -9.5% | 1.41 | 58% | 1/3 | 回撤控制改善，收益略降，调整参数 |
| 第4轮 | 52.1% | -11.3% | 1.58 | 61% | **3/3** | **全部约束满足，输出策略** |

从第1轮的初始方案到第4轮的合格策略，AI引擎根据每轮的具体指标短板进行定向优化：
- 第1->2轮：放宽RSI阈值、增加布林带突破条件，提升信号触发频率
- 第2->3轮：引入ATR动态止损，控制单笔交易风险
- 第3->4轮：微调参数窗口期，平衡收益与风险

### 10.2 内置策略回测示例

以Breakout_20（20日突破策略）为例：

**策略逻辑**：
- 买入条件：收盘价突破过去20日最高价
- 卖出条件：收盘价跌破过去10日最低价
- 排名评分：(收盘价 / 20日最高价 - 1)，突破幅度越大排名越高

**组合配置**：
- top_n = 10 (5仓位 x 2只/仓位)
- 排名方式：score降序

该策略体现了系统的典型工作流：简洁的信号逻辑 + 标准化的排名机制 + 自动化的组合管理。

---

## 11. 总结与展望

### 11.1 核心贡献

本报告介绍的AI驱动量化策略迭代优化系统，在以下方面实现了技术突破：

1. **闭环自动化**：首次将"LLM代码生成-回测执行-指标评估-反馈优化"构建为全自动闭环，将策略研发周期从天级压缩至分钟级

2. **高性能回测**：双模执行引擎（内存/磁盘）+ Joblib多进程并行 + COW内存优化，实现395只股票全量回测4.5秒的性能表现

3. **约束驱动收敛**：支持自然语言约束条件输入，AI引擎根据量化约束定向优化，避免无方向的随机搜索

4. **多维度风控**：从交易约束（涨跌停、停牌）到组合风控（回撤/净值状态机），构建了完整的风险控制体系

5. **全链路可审计**：每次迭代保留完整的代码、指标、元数据，支持回溯审查与可复现验证

6. **工业级工程质量**：不可变数据结构、严格的类型检查、多层校验、异常处理层次化，确保系统在生产环境的可靠运行

### 11.2 未来方向

| 方向 | 描述 | 预期收益 |
|------|------|---------|
| **多因子框架集成** | 与Barra/CNE5等风险模型对接 | 更精确的风险分解与归因 |
| **强化学习优化** | 在策略参数空间引入RL Agent | 突破LLM文本生成的局限 |
| **实时信号系统** | 从日频回测扩展至分钟级实时信号 | 支持日内交易策略 |
| **多资产支持** | 扩展至ETF、可转债、期货等 | 丰富策略类型 |
| **分布式回测** | Ray/Dask集群化部署 | 大规模策略库批量回测 |
| **对抗性测试** | 引入Regime Change检测与压力测试 | 提升策略鲁棒性 |

### 11.3 结语

AI与量化投资的结合正处于快速发展阶段。本系统通过将大语言模型的代码生成能力与高性能回测引擎的评估能力相结合，实现了策略研发流程的自动化与智能化。随着LLM能力的持续提升和回测框架的进一步优化，AI辅助的量化策略开发有望成为行业标准实践。

---

## 附录

### 附录A：技术指标库

系统内置的技术指标函数库（`indicators/indicator_utils.py`）：

| 指标 | 函数 | 参数 |
|------|------|------|
| RSI | `compute_RSI(series, period=14)` | 相对强弱指数 |
| MACD | `compute_MACD(series, fast=12, slow=26, signal=9)` | 指数平滑异同移动平均 |
| Bollinger Bands | `compute_bollinger(series, period=20, std=2)` | 布林带 |
| ATR | `compute_ATR(high, low, close, period=14)` | 平均真实波幅 |
| KDJ | `compute_KDJ(high, low, close, period=9)` | 随机指标 |
| ADX | `compute_ADX(high, low, close, period=14)` | 平均趋向指数 |

### 附录B：配置参数速查

| 配置节 | 关键参数 | 默认值 | 说明 |
|--------|---------|--------|------|
| `[backtest]` | `start_time` | 配置文件指定 | 回测起始日期 |
| `[backtest]` | `end_time` | 配置文件指定 | 回测结束日期 |
| `[backtest]` | `offset_days` | 0 | 预热交易日数 |
| `[run]` | `fast_pipeline` | 1 | 1=内存模式 |
| `[run]` | `n_jobs` | auto | 并行Worker数 |
| `[portfolio]` | `engine` | slot | 组合引擎类型 |
| `[portfolio]` | `initial_capital` | 1000000 | 初始资金 |
| `[ai]` | `provider` | qwen | LLM服务商 |
| `[ai]` | `model` | qwen-plus | 模型名称 |
| `[ai]` | `max_iters` | 5 | 最大迭代次数 |
| `[ai]` | `candidates_per_iter` | 1 | 每轮候选数 |
| `[ai]` | `temperature` | 0.2 | 采样温度 |

### 附录C：系统模块清单

```
项目根目录/
  main.py                       # 入口
  app/application.py            # 回测应用编排
  config/
    app_config.py               # 配置管理器
    models.py                   # 配置数据模型
    config.ini                  # 默认配置
  core/
    global_store.py             # MemoryStore
    strategy_spec.py            # 策略元数据
    execution_policy.py         # 执行策略
    run_metadata.py             # 运行元数据
    trade_state_machine.py      # 交易状态机
    market_rules.py             # 板块规则
    schema.py                   # 数据校验
    exceptions.py               # 异常层次
  strategies/
    base.py                     # 策略基类
    strategy_loader.py          # 动态加载
    builtin/                    # 内置策略
    templates/                  # 策略模板
  backtest/
    engine_batch.py             # 批量并行引擎
    engine_one_stock.py         # 单股回测
    signal/processor.py         # TopN信号处理
    allocation/allocator.py     # 滚动持仓分配
    broker/engine.py            # Broker模拟引擎
    netvalue/merge.py           # 净值聚合
    metrics.py                  # 指标计算
    costs.py                    # 交易成本
    constraints.py              # 交易约束
    risk_control.py             # 风控状态机
  ai/
    iteration_engine.py         # 迭代优化引擎
    strategy_generator.py       # 代码生成器
    backtest_executor.py        # 回测执行器
    metrics_analyzer.py         # 指标分析器
    constraint_parser.py        # 约束解析器
    llm_client.py               # LLM客户端接口
    qwen_client.py              # Qwen实现
    openai_client.py            # OpenAI实现
    strategy_security.py        # 代码安全校验
    strategy_validator.py       # 结构校验
  data/
    data_loader.py              # 数据加载(MySQL/Tushare)
  indicators/
    indicator_utils.py          # 技术指标库
  web/
    backtest_runner.py          # Web回测执行器
    library.py                  # 策略库管理
    templates/index.html        # Web界面
    strategy_library/           # 策略缓存
  tools/
    multi_strategy_backtest.py  # 批量策略运行器
```

---

> **免责声明**：本报告所述系统及策略仅供研究参考，不构成任何投资建议。量化策略的历史回测表现不代表未来收益。投资者应根据自身情况独立判断，审慎决策。
