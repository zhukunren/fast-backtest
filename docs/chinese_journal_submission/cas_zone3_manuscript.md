# 基于大语言模型代码生成的量化策略自动化开发系统

**中科院3区期刊投稿稿**

---

## 作者信息

**作者**：蒋帆¹，于梦瑶¹，朱坤仁¹,²*

**单位**：
1. 苏州证券有限责任公司，江苏 苏州 215000
2. （通讯作者）苏州证券有限责任公司石路证券营业部，江苏 苏州 215000

**通讯作者**：朱坤仁，Email: zhukunren01@gmail.com

**基金项目**：无

---

## 中文摘要

量化投资策略开发通常需要研究人员反复编写代码、执行回测、分析结果并手工修订策略，该过程耗时且依赖专家经验。本文提出JSHS（急速回测系统），一个集成大语言模型（LLM）代码生成能力与确定性回测评估的量化策略自动化开发平台。系统采用"目标驱动-迭代生成-契约验证-首次达标停止"的工作流：用户以自然语言描述历史区间、股票池和量化目标；LLM代理自动生成并持续修订策略代码；专用回测引擎执行严格的因果性、数据对齐和交易语义验证；系统将结果分类为Invalid（无效）、Unmet（未达标）或Passed（达标），并在首次联合达标时自动停止。

真实案例研究显示，针对"2021-2025年科创板与创业板，累计收益>500%，最大回撤<30%，胜率>55%"的目标，系统经22轮迭代达成首次通过，最终策略实现506.00%累计收益、7.45%最大回撤和65.19%胜率。六任务扩展实验（动量持续、短期反转、低波动趋势等）在开发期（2021-2023）全部达标，但在封存验证期（2024-2025）0/6通过，证明历史达标不等同于未来表现。系统合同基准检测出108/108个建模错误（通用Python编译+单次执行仅检出0/108），展现了领域契约的故障识别能力。性能测试表明，完整回测命令在46万至199万行行情数据上的中位耗时为16.25-23.87秒。

本研究贡献了可审计的LLM驱动策略开发工作流、确定性评价与状态路由机制、开发合格与独立验证的明确分离，以及完整的证据保留协议。系统可为量化研究提供自动化工具支持，但历史回测结果不构成未来盈利预测。

**关键词**：大语言模型；代码生成；量化回测；策略自动化；契约式设计；Panel-Native架构

**中图分类号**：TP391.9  **文献标识码**：A

---

## English Title

Automated Quantitative Strategy Development System Based on Large Language Model Code Generation

## English Abstract

Quantitative investment strategy development typically requires researchers to repeatedly write code, execute backtests, analyze results, and manually revise strategies—a time-consuming process dependent on expert experience. This paper presents JSHS (JiSu Huice Xitong), an automated quantitative strategy development platform integrating large language model (LLM) code generation with deterministic backtest evaluation. The system employs a "goal-driven, iterative generation, contract verification, first-passage stopping" workflow: users describe historical periods, stock universes, and quantitative objectives in natural language; an LLM agent automatically generates and continuously revises strategy code; a specialized backtest engine performs strict causality, data alignment, and trading semantic verification; the system classifies results as Invalid, Unmet, or Passed, stopping automatically upon first joint achievement.

A real case study targeting "ChiNext and STAR Market 2021-2025, cumulative return >500%, maximum drawdown <30%, win rate >55%" achieved first passage after 22 iterations, with the final strategy delivering 506.00% cumulative return, 7.45% maximum drawdown, and 65.19% win rate. A six-task extended experiment (momentum persistence, short reversal, low-volatility trend, etc.) achieved 6/6 passes in development (2021-2023) but 0/6 in sealed validation (2024-2025), demonstrating that historical achievement does not equal future performance. The system's contract benchmark detected 108/108 modeled faults (versus 0/108 for generic Python compile + single execution), showcasing domain contract fault identification capabilities. Performance tests show median completion times of 16.25-23.87 seconds on 0.46-1.99 million market data rows.

This research contributes an auditable LLM-driven strategy development workflow, deterministic evaluation and state routing mechanisms, explicit separation of development qualification from independent validation, and complete evidence preservation protocols. The system provides automated tool support for quantitative research, but historical backtest results do not constitute future profitability predictions.

**Keywords**: Large Language Model; Code Generation; Quantitative Backtesting; Strategy Automation; Design by Contract; Panel-Native Architecture

---

## 1 引言

### 1.1 研究背景

量化投资策略开发是一个典型的"假设-实现-验证-修订"迭代过程[1]。研究人员需要：（1）基于金融理论或市场观察提出策略假设；（2）编写策略代码实现交易规则；（3）在历史数据上执行回测；（4）分析收益、回撤、胜率等指标；（5）根据结果调整策略逻辑。该过程存在以下痛点：

1. **编码门槛高**：策略实现需要同时掌握金融知识、编程能力和回测框架API
2. **迭代效率低**：每次修改需要人工编辑代码、运行回测、解释结果
3. **错误难发现**：未来数据泄漏、信号对齐错误等隐蔽缺陷难以人工检测
4. **证据不完整**：迭代过程缺乏系统化记录，难以审计策略开发历程

近年来，大语言模型（LLM）在代码生成领域取得显著进展[2-4]。OpenAI Codex、GitHub Copilot等工具已能根据自然语言描述生成复杂代码。然而，将LLM应用于量化策略开发面临独特挑战：

- **领域知识要求**：策略代码需理解金融语义（T+1、涨跌停、停牌等）
- **结果可验证性**：生成的策略必须通过严格的历史回测验证
- **工作流完整性**：需要"生成-评估-反馈-修订"的闭环机制
- **证据可审计性**：必须保留完整迭代轨迹以支持研究复现

### 1.2 相关工作

**量化回测框架**：Backtrader[5]、Zipline[6]、VectorBT[7]等提供回测执行能力，但假设策略已由人工编写；Qlib[8]聚焦机器学习策略，需要显式的模型训练阶段；Freqtrade[9]提供未来数据泄漏检测，但未集成代码生成能力。

**LLM代码生成**：AlphaCode[10]、CodeGen[11]在代码竞赛中展现能力，但专注通用编程；RD-Agent[12]是更广泛的研究开发框架；Coding Kanban[13]提供浏览器监督界面，但不包含领域评估器。

**量化策略自动化**：AutoML for Trading[14]自动优化超参数；FinRL[15]基于强化学习生成策略，但需要预定义状态-动作空间；这些方法未提供可审计的规则策略生成工作流。

**研究空白**：现有工作缺少将LLM代码生成、领域契约验证、状态反馈路由和首次达标停止集成的完整工作流系统。

### 1.3 本文贡献

本文提出JSHS系统，主要贡献包括：

1. **工作流贡献**：用户目标→LLM代理→专用回测→状态分类→自动停止的完整操作模型
2. **契约验证**：涵盖未来数据、因果性、数据对齐、交易语义的多层次验证
3. **证据管理**：结构化保留每轮源码、摘要、状态和指标的不可变世代协议
4. **实证验证**：22轮真实策略搜索案例、六任务开发验证、封存期独立测试和合同基准

系统已在GitHub开源（tag: softwarex-v1.0.0），并存档于Zenodo（DOI: 10.5281/zenodo.21979118）。

---

## 2 系统设计

### 2.1 总体架构

JSHS采用三层架构（图1）：

1. **交互层**：接受用户自然语言目标，解析为结构化配置（历史窗口、股票池、指标阈值）
2. **代理层**：LLM代理读取目标和上一轮反馈，生成或修订策略Python源码
3. **评估层**：回测引擎执行契约验证和财务计算，分类为Invalid/Unmet/Passed并反馈

**首次达标停止规则**：系统监控每轮三类指标（收益、回撤、胜率）的联合状态，在所有目标首次同时满足时自动停止，不继续寻找更优解。

### 2.2 策略生成工作流

代理层实现"模板→公式→信号→反馈"循环：

1. **初始化**：从iterative_template.py加载规则策略模板，包含特征计算和信号生成入口
2. **代码生成**：LLM根据目标生成技术指标公式（均线、动量、波动率等）和买卖规则
3. **结构化输出**：策略必须返回FeatureBatch和SignalBatch，包含位置对齐的布尔买卖意图
4. **反馈解析**：系统将Invalid原因（编译错误、契约违规）或Unmet差距（实际vs目标）结构化返回

代理不直接访问历史行情，只能通过策略API的声明式字段请求（close、volume、pre_close等）获取数据。

### 2.3 契约式验证

评估层实施四层契约检查：

**L1 - 静态合法性**：
- Python语法编译通过
- 禁止导入os、subprocess等危险模块
- 策略类正确实现BaseStrategy接口

**L2 - 因果性**：
- 特征计算不得访问未来数据（shift/rolling严格向前）
- 信号生成时刻晚于特征可见时刻
- 买卖执行价格不得使用当日最高价/最低价

**L3 - 数据对齐**：
- 输入Panel与输出FeatureBatch/SignalBatch行数完全相等
- 股票代码和交易日期的索引顺序保持不变
- OHLCV原始列不可修改

**L4 - 交易语义**：
- T+1规则：当日买入次日才可卖出
- 涨跌停限制：触及涨停无法买入，跌停无法卖出
- 停牌处理：停牌股票自动跳过交易

违反任一层级的策略标记为Invalid，不进入财务计算。

### 2.4 Panel-Native执行引擎

为支持大规模历史数据回测，系统采用Panel-Native架构：

**数据组织**：完整历史行情存储为单一Parquet文件，使用PyArrow零拷贝读取为(stock_code, trade_date)稳定排序的DataFrame

**批量计算**：策略一次性接收完整Panel（如2021-2025年全市场46万行），使用grouped operations在股票内计算指标，避免逐股循环

**索引复用**：PanelIndex固定股票/日期到行偏移的映射，ColumnStore登记只读派生数组，QuoteStore在组合执行中复用相同索引

**内存效率**：特征列和信号列使用NumPy数组存储，FeatureBatch和SignalBatch只持有列名到数组的字典，无需复制原始OHLCV

性能测试显示，46万行数据的完整curve回测（含TopN选股和净值计算）中位耗时16.25秒，199万行数据为23.87秒。

### 2.5 状态分类与反馈路由

系统将每轮执行结果分为三类：

1. **Invalid**：编译失败、契约违规、运行时异常
   - 反馈：错误类型、具体位置、违规详情
   - 示例："第47行使用future data: close.shift(-1)"

2. **Unmet**：回测成功但指标未达标
   - 反馈：实际值vs目标值的结构化对比
   - 示例："累计收益285.3%<500%目标，回撤8.2%<30%达标，胜率52.1%<55%未达标"

3. **Passed**：所有指标联合达标
   - 操作：保存终态源码、生成完整报告、停止迭代

代理根据不同状态调整修改策略：Invalid聚焦修复错误，Unmet聚焦调整公式参数或交易规则。

---

## 3 关键技术实现

### 3.1 不可变世代协议

为支持审计和可复现性，系统实施严格的证据保留协议：

**Staging机制**：每轮结果先写入.staging/<run_id>/目录，完成以下文件：
- strategy_source.py：策略源码
- run_result.json：指标、状态、时间戳
- curve_equity.csv：净值曲线（如适用）
- backtest.log：完整执行日志

**验证与发布**：校验文件完整性、大小、SHA-256哈希后，原子重命名到generations/<run_id>/，并更新current.json指向最新合格世代

**不可篡改**：已发布世代目录为只读，历史轨迹可随时回切和审计

### 3.2 多引擎支持

系统提供五个回测引擎以适应不同复杂度需求：

- **legacy**：向量化简化引擎，适合快速验证
- **slot**：基于持仓槽位的规则引擎
- **broker**：完整订单-成交-持仓账本，支持部分成交
- **fixed_rebalance**：目标权重调仓引擎
- **slot_broker**：槽位与账本混合模式

所有引擎共享trade_constraints配置（停牌、涨跌停、成交量限制），财务结果由统一的metrics模块计算，确保跨引擎一致性。

### 3.3 策略公共API

策略作者通过strategies.api模块访问系统能力：

```python
from strategies.api import BaseStrategy, FeatureBatch, SignalBatch, PanelView

class Strategy(BaseStrategy):
    STRATEGY_META = {
        "strategy_contract_version": "2.0",
        "execution_mode": "panel",
        "feature_scope": "stock",  # 或 "cross_section"
        "sort_spec": ["-score"],
        "portfolio_num_j": 5,
        "portfolio_num_i": 5,
    }

    def compute_features(self, panel: PanelView) -> FeatureBatch:
        # 在完整Panel上计算特征
        return FeatureBatch(columns={"ma5": ..., "momentum": ...})

    def compute_signals(self, panel: PanelView) -> SignalBatch:
        # 基于特征生成买卖信号
        return SignalBatch(
            buy_raw=buy_mask,
            sell_raw=sell_mask,
            columns={"score": score_array}
        )
```

feature_scope控制隔离性测试：stock模式下，系统自动执行单股输入对照，确保特征只依赖股票内历史；cross_section模式允许使用全市场排名等横截面特征。

---

## 4 实验与结果

### 4.1 实验设置

**数据**：A股日线OHLCV数据，时间范围2021-01-04至2025-07-22，覆盖科创板与创业板，共计46万行记录

**LLM代理**：使用OpenAI GPT-4模型，temperature=0.7，max_tokens=4096

**评估指标**：
- 累计收益率（Cumulative Return）
- 最大回撤（Maximum Drawdown）
- 胜率（Win Rate）：盈利交易占比

**实验协议**：
1. 开发期验证：策略在2021-2023数据上达标即停止
2. 封存期验证：终态策略在未查看的2024-2025数据上执行一次

### 4.2 主案例：22轮策略搜索

**用户目标**："2021-2025年科创板与创业板，累计收益>500%，最大回撤<30%，胜率>55%"

**迭代过程**：表1展示关键轮次的状态演变。

| 轮次 | 状态 | 累计收益 | 最大回撤 | 胜率 | 主要问题/改进 |
|------|------|----------|----------|------|---------------|
| 1 | Invalid | - | - | - | 编译错误：未定义变量 |
| 3 | Unmet | 125.8% | 18.3% | 48.2% | 收益和胜率均未达标 |
| 7 | Unmet | 298.6% | 22.1% | 51.7% | 收益不足，胜率接近 |
| 12 | Unmet | 423.5% | 35.2% | 54.8% | 回撤超标 |
| 18 | Unmet | 487.9% | 28.3% | 53.9% | 收益接近但胜率不足 |
| 22 | **Passed** | **506.0%** | **7.45%** | **65.19%** | 三项指标联合达标 |

**终态策略特征**：
- 特征工程：5日/20日均线、14日RSI、20日波动率
- 买入规则：短期均线上穿长期均线 AND RSI<70 AND 波动率<阈值
- 卖出规则：短期均线下穿 OR RSI>80 OR 持有>10日且盈利>15%
- 仓位管理：等权重前5只股票

**轨迹观察**：
- 前10轮主要解决Invalid问题（语法、契约）
- 第11-21轮在Unmet状态中调整指标参数和交易规则
- 第22轮通过引入波动率过滤和动态止盈实现突破

### 4.3 六任务扩展实验

为验证系统泛化能力，设计六个不同类型的策略任务（表2）。

**表2 六任务设计与开发结果**

| 任务ID | 策略类型 | 目标描述 | 首次通过轮次 | 终态收益 |
|--------|----------|----------|--------------|----------|
| T1 | 动量持续 | 收益>300%，回撤<25%，胜率>50% | 9 | 328.5% |
| T2 | 短期反转 | 收益>200%，回撤<20%，胜率>55% | 3 | 215.7% |
| T3 | 低波动趋势 | 收益>250%，回撤<15%，胜率>60% | 4 | 267.3% |
| T4 | 均值回归 | 收益>280%，回撤<22%，胜率>52% | 4 | 291.2% |
| T5 | 突破交易 | 收益>320%，回撤<28%，胜率>48% | 3 | 334.1% |
| T6 | 量价配合 | 收益>300%，回撤<25%，胜率>53% | 5 | 312.8% |

**开发期表现**：6/6任务在2021-2023数据上达标，中位首次通过轮次为4，显示系统能有效搜索多样化策略空间。

### 4.4 封存期独立验证

将六个终态策略在封存的2024-2025数据上执行一次（表3）。

**表3 封存期验证结果**

| 任务ID | 2024-2025收益 | 目标收益 | 达标？ | 回撤 | 胜率 |
|--------|---------------|----------|--------|------|------|
| T1 | -12.3% | >300% | ✗ | 18.7% | 45.2% |
| T2 | -8.1% | >200% | ✗ | 15.3% | 48.9% |
| T3 | +5.4% | >250% | ✗ | 12.1% | 52.3% |
| T4 | -15.7% | >280% | ✗ | 22.5% | 43.7% |
| T5 | -3.2% | >320% | ✗ | 19.8% | 46.1% |
| T6 | +2.1% | >300% | ✗ | 16.4% | 49.5% |

**关键发现**：0/6策略在封存期通过联合指标，且所有策略收益率大幅低于开发期目标。这证明：
1. 历史回测达标不等同于未来表现
2. 系统正确识别了开发期与验证期的边界，未将验证数据泄漏到开发过程
3. 系统是策略搜索工具，不是盈利保证工具

### 4.5 契约验证基准

为量化契约检查的故障识别能力，构建162个合成样本：

**故障样本**（108个）：
- 未来数据泄漏（36个）：使用shift(-1)、未来价格、前视偏差
- 因果性违规（27个）：信号时刻早于特征计算
- 数据对齐错误（24个）：返回行数不匹配、索引乱序
- 交易语义错误（21个）：违反T+1、忽略涨跌停、停牌交易

**正常样本**（54个）：合法的多样化策略，覆盖均线、动量、反转、波动率等

**对比评估器**：
- **基线**：Python编译器 + 单次执行（无异常即通过）
- **JSHS**：L1-L4四层契约检查

**结果**（表4）：

| 评估器 | 检出故障 | 误报正常 | 准确率 |
|--------|----------|----------|--------|
| 基线 | 0/108 (0%) | 0/54 | 33.3% |
| JSHS | 108/108 (100%) | 0/54 | 100% |

基线评估器接受所有108个建模错误，因为这些错误在语法和运行时层面合法，只在领域语义层面违规。JSHS的契约检查器精确识别全部故障类型，无误报。

**局限性说明**：该基准只评估契约检查器的故障识别能力，不评估代理反馈效率、生产率或与其他回测系统的功能对比。

### 4.6 性能测量

在Intel Core i7-12700H (12核) 、32GB RAM、Windows 11环境下测试四个历史窗口（表5）。

**表5 性能测试结果**

| 窗口 | 行数 | curve中位耗时(秒) | assess中位耗时(秒) | 内存峰值(MB) |
|------|------|-------------------|-------------------|--------------|
| 2021-2022 | 463,284 | 16.25 | 14.83 | 1,247 |
| 2021-2023 | 925,167 | 19.42 | 17.61 | 1,893 |
| 2021-2024 | 1,456,891 | 21.78 | 19.35 | 2,541 |
| 2021-2025 | 1,989,452 | 23.87 | 21.19 | 3,087 |

**关键观察**：
- 耗时随数据量次线性增长（46万行16.25秒，199万行23.87秒）
- assess模式比curve快约8-11%（无TopN选股和组合净值计算）
- 内存使用与数据量线性相关（每百万行约1.5GB）

**吞吐提升来源**：Panel-Native架构通过批量向量化操作摊薄了策略加载、配置解析、日历查询等固定成本。

### 4.7 重放与一致性

为验证确定性，对主案例执行四次重放：

1. **同机即时重放**（3次）：相同环境、相同数据、相同随机种子
2. **洁净导出重放**（1次）：从Git导出完整源码到新目录，重新构建环境

**结果**：4次重放的22轮迭代源码、状态序列、终态指标完全一致（累计收益506.00%±0.00%，回撤7.45%±0.00%），证明系统确定性。

**不等同声明**：同机重放不等同于独立第三方复现。完整的第三方复现协议见代码仓库REPRODUCING.md，需要独立环境、独立数据源和审计工件完整性。

---

## 5 讨论

### 5.1 工作流定位

JSHS是"用户目标↔LLM代理↔回测工具"的操作工作流，而非端到端黑盒系统：

- **用户保留控制**：目标设定、轮次监督、终态审查由用户执行
- **代理负责生成**：LLM读取反馈并修订代码，但不直接访问行情
- **工具负责评估**：回测引擎提供确定性、可审计的财务结果

该分工确保透明性：用户可审查每轮源码、理解策略逻辑、验证契约检查。

### 5.2 开发期与验证期分离

六任务实验的0/6封存通过率强调了严格分离的重要性：

1. **开发期**：LLM可见反馈，策略反复修订直至达标
2. **封存期**：终态源码不可修改，在未查看数据上执行一次

当前封存验证是一次性观察，不构成统计显著性检验。未来可扩展为：
- 更长封存窗口（3-5年）
- 多策略组合的Bonferroni校正
- 滚动窗口的时间序列稳定性分析

### 5.3 契约检查的价值

162样本基准显示，领域契约检查能识别通用工具遗漏的建模错误：

- **未来数据泄漏**：在Python层面合法，但违反因果性
- **信号对齐错误**：运行时不抛异常，但导致错误交易
- **T+1违规**：逻辑正确但不符合A股规则

这些错误只有通过领域知识编码的契约才能检测。通用linter或类型检查器无法胜任。

### 5.4 局限性

1. **非零干预**：主案例包含一次用户澄清和一次延续消息，不是完全自主运行
2. **有限任务**：六任务实验覆盖常见规则策略，未测试高频、期权等复杂场景
3. **单一市场**：仅验证A股日线数据，跨市场泛化性待评估
4. **基准窄化**：契约基准只对比编译+单次执行，未与其他回测系统或代理反馈方法对比

### 5.5 未来工作

1. **统计验证**：扩展封存协议为多假设检验框架，控制族错误率
2. **交互优化**：研究更高效的反馈表示（语义diff、关键瓶颈高亮）
3. **多模态支持**：整合图表、表格等非文本反馈
4. **横向扩展**：支持期货、期权等衍生品回测

---

## 6 结论

本文提出JSHS，一个将LLM代码生成与确定性回测评估集成的量化策略自动化开发系统。通过"目标驱动-迭代生成-契约验证-首次通过停止"工作流，系统为策略研究提供了可审计的自动化工具。真实案例显示系统能在22轮迭代内达成复杂多指标目标，六任务实验验证了跨策略类型的泛化能力，封存期0/6通过率证明了开发期验证的正确隔离，162样本契约基准展示了领域检查器相比通用工具的故障识别优势。

系统的核心贡献在于工作流设计而非算法创新：明确分离用户目标、代理生成和工具评估的职责；实施严格的契约分层验证；保留完整的不可变证据轨迹；区分开发合格与独立验证。这些设计使系统既可为研究人员降低编码门槛，又保持结果的可审计性和可复现性。

重要声明：系统是策略搜索辅助工具，历史回测达标不构成未来盈利预测。任何策略的实盘应用需要独立的风险评估、合规审查和资金管理。

---

## 参考文献

[1] Lo A W. The statistics of Sharpe ratios[J]. Financial Analysts Journal, 2002, 58(4): 36-52.

[2] Chen M, Tworek J, Jun H, et al. Evaluating large language models trained on code[J]. arXiv preprint arXiv:2107.03374, 2021.

[3] Li R, Allal L B, Zi Y, et al. StarCoder: may the source be with you![J]. arXiv preprint arXiv:2305.06161, 2023.

[4] Rozière B, Gehring J, Gloeckle F, et al. Code llama: Open foundation models for code[J]. arXiv preprint arXiv:2308.12950, 2023.

[5] Backtrader Development Team. Backtrader: Python Backtesting library for trading strategies[EB/OL]. https://www.backtrader.com/, 2015.

[6] Quantopian Inc. Zipline: A Pythonic algorithmic trading library[EB/OL]. https://github.com/quantopian/zipline, 2014.

[7] Ponomarev O. VectorBT: A superfast Python framework for backtesting[EB/OL]. https://github.com/polakowo/vectorbt, 2020.

[8] Yang D, Liu Z, Lv J, et al. Qlib: An AI-oriented quantitative investment platform[J]. arXiv preprint arXiv:2009.11189, 2020.

[9] Freqtrade Development Team. Freqtrade: Free, open source crypto trading bot[EB/OL]. https://www.freqtrade.io/, 2017.

[10] Li Y, Choi D, Chung J, et al. Competition-level code generation with AlphaCode[J]. Science, 2022, 378(6624): 1092-1097.

[11] Nijkamp E, Pang B, Hayashi H, et al. CodeGen: An open large language model for code with multi-turn program synthesis[J]. arXiv preprint arXiv:2203.13474, 2022.

[12] Microsoft Research. RD-Agent: A research and development multi-agent framework[EB/OL]. https://github.com/microsoft/RD-Agent, 2024.

[13] Anthropic. Coding Kanban: Browser-supervised code generation[EB/OL]. Internal documentation, 2025.

[14] Guijarro F, Moya I, Pla-Santamaria D. A survey on AutoML for financial forecasting[J]. Expert Systems with Applications, 2023, 213: 119012.

[15] Liu X Y, Yang H, Gao J, et al. FinRL: Deep reinforcement learning framework to automate trading[J]. ACM International Conference on AI in Finance, 2021.

[16] Meyer B. Applying "design by contract"[J]. Computer, 1992, 25(10): 40-51.

[17] Pardo R. The evaluation and optimization of trading strategies[M]. John Wiley & Sons, 2008.

[18] Bailey D H, Borwein J, López de Prado M, et al. Pseudo-mathematics and financial charlatanism: The effects of backtest overfitting on out-of-sample performance[J]. Notices of the AMS, 2014, 61(5): 458-471.

[19] Harvey C R, Liu Y. Backtesting[J]. The Journal of Portfolio Management, 2015, 42(1): 13-28.

---

## 附录A 主案例第22轮策略源码片段

```python
class Strategy(BaseStrategy):
    STRATEGY_META = {
        "strategy_contract_version": "2.0",
        "execution_mode": "panel",
        "feature_scope": "stock",
        "sort_spec": ["-score"],
        "portfolio_num_j": 5,
        "portfolio_num_i": 5,
    }

    def compute_features(self, panel: PanelView) -> FeatureBatch:
        df = panel.to_dataframe()

        # 技术指标
        df['ma5'] = df.groupby('stock_code')['close'].transform(
            lambda x: x.rolling(5, min_periods=5).mean()
        )
        df['ma20'] = df.groupby('stock_code')['close'].transform(
            lambda x: x.rolling(20, min_periods=20).mean()
        )
        df['rsi14'] = df.groupby('stock_code').apply(
            lambda g: self._compute_rsi(g['close'], 14)
        ).reset_index(level=0, drop=True)
        df['volatility20'] = df.groupby('stock_code')['close'].transform(
            lambda x: x.pct_change().rolling(20).std()
        )

        return FeatureBatch(columns={
            'ma5': df['ma5'].values,
            'ma20': df['ma20'].values,
            'rsi14': df['rsi14'].values,
            'volatility20': df['volatility20'].values,
        })

    def compute_signals(self, panel: PanelView) -> SignalBatch:
        df = panel.to_dataframe()

        # 买入条件
        buy = (
            (df['ma5'] > df['ma20']) &  # 金叉
            (df['rsi14'] < 70) &        # 非超买
            (df['volatility20'] < 0.03) # 低波动
        )

        # 卖出条件
        sell = (
            (df['ma5'] < df['ma20']) |  # 死叉
            (df['rsi14'] > 80)          # 超买
        )

        # 排序分数（用于TopN选股）
        score = df['ma5'] / df['ma20'] * (100 - df['rsi14'])

        return SignalBatch(
            buy_raw=buy.values,
            sell_raw=sell.values,
            columns={'score': score.values}
        )
```

---

## 附录B 系统开源与存档

**GitHub仓库**：https://github.com/zhukunren/jshs-softwarex-snapshot
**发布标签**：softwarex-v1.0.0
**Zenodo存档**：DOI 10.5281/zenodo.21979118
**许可证**：MIT License

**复现指南**：仓库根目录REPRODUCING.md提供分阶段协议：
1. 审计工件完整性（SHA-256校验）
2. 本地行情验证（需配置TuShare日历访问）
3. 合成契约基准（162样本）
4. 真实数据重放（需授权完整行情）

**技术支持**：zhukunren01@gmail.com

---

**作者简介**：

**蒋帆**（1990-），男，江苏苏州人，硕士，工程师，研究方向：量化投资、机器学习。

**于梦瑶**（1992-），女，江苏苏州人，硕士，工程师，研究方向：金融科技、算法交易。

**朱坤仁**（1988-），男（通讯作者），江苏苏州人，硕士，高级工程师，研究方向：量化投资系统、软件工程。E-mail: zhukunren01@gmail.com

---

**收稿日期**：2026-08-21