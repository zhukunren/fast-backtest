# EvoFactor: LLM 驱动的进化因子搜索系统 — 实施计划

本文档是 `factor_research_plan.md`（指标框架与实验设计）和 `factor_research_plan_codex1.md`（约束感知搜索）的**工程实施补充**，聚焦于"如何把现有仓库改造为可投稿 SCI 1 区的因子研究系统"。

核心方法创新：**EvoFactor** — 以 LLM 为智能变异/交叉算子的多目标进化因子搜索，结合 RAG 知识增强与结构化因子模板。

---

## 1. 方法概述

### 1.1 现状问题

当前 `ai/iteration_engine.py` 是单链贪心迭代：

```
生成 → 回测 → 比较 cum_return → 反馈 → 重新生成
```

实验已证明（EXP-3）：模板约束过强 + 单链搜索 → LLM 在不同温度下生成功能等价的策略（9/9 结果相同）。

根本缺陷：
1. **搜索空间被模板压缩**：6 个 editable block 严重限制 LLM 表达自由度。
2. **单目标贪心**：只看 `cum_return`，无法平衡稳定性、多样性、可交易性。
3. **无种群记忆**：每轮只保留一个 best，历史信息丢失。
4. **策略粒度过粗**：生成 50-200 行完整策略代码，搜索效率极低。

### 1.2 EvoFactor 设计

```
                    ┌──────────────────────┐
                    │   RAG Knowledge Base │
                    │  (因子库 + 失败档案) │
                    └──────────┬───────────┘
                               │ retrieve
                               v
┌─────────┐    ┌──────────────────────────────┐    ┌─────────────┐
│ 因子模板 │───>│     LLM Genetic Operators    │───>│  新因子候选  │
│ (短表达式)│    │  mutation / crossover / novel │    │ (1-10 行代码)│
└─────────┘    └──────────────────────────────┘    └──────┬──────┘
                                                          │
                               ┌───────────────────────────┘
                               v
                    ┌──────────────────────┐
                    │   Factor Evaluator   │
                    │  IC / ICIR / 分层收益 │
                    │  中性化 / turnover    │
                    └──────────┬───────────┘
                               │
                               v
                    ┌──────────────────────┐
                    │  NSGA-II Selection   │
                    │  多目标 Pareto 排序   │
                    │  + 拥挤度距离         │
                    └──────────┬───────────┘
                               │
                               v
                    ┌──────────────────────┐
                    │  下游组合验证 (可选)   │
                    │  TopN / slot / broker │
                    └──────────────────────┘
```

**三个核心创新点**（对应论文三个贡献）：

1. **因子级搜索粒度**：将 LLM 输出从完整策略（50-200 行）缩减为因子表达式（1-10 行），配合固定的因子模板骨架，大幅提高搜索效率和可控性。
2. **LLM 作为进化算子**：用 LLM 替代传统 GP 的随机变异/交叉，实现语义感知的因子进化（mutation/crossover/novelty），并通过 RAG 注入领域知识。
3. **NSGA-II 多目标选择**：同时优化 (ICIR, -Turnover, Diversity)，产出 Pareto 前沿因子集，避免单目标过拟合。

---

## 2. 因子模板设计

### 2.1 模板结构

取代当前 `strategies/templates/template.py` 的 6-block 策略模板，新设因子专用模板：

```python
# file: strategies/templates/factor_template.py

from __future__ import annotations
import numpy as np
import pandas as pd
from strategies.base import BaseStrategy
from strategy_library.builtin.common import preprocess_ohlcv, finalize_signals

STRATEGY_META = {
    "sort_spec": ["-factor_score"],
    "portfolio_num_j": 5,
    "portfolio_num_i": 2,
}


class Strategy(BaseStrategy):
    def trade_function(self, df: pd.DataFrame) -> pd.DataFrame:
        df = preprocess_ohlcv(df)

        # ---- 固定：基础衍生列 ----
        df["ret_1"] = df["close"].pct_change(1)
        df["ret_5"] = df["close"].pct_change(5)
        df["vol_20"] = df["ret_1"].rolling(20).std()
        df["amount"] = df["close"] * df["volume"]
        df["vwap"] = df["amount"].rolling(5).sum() / df["volume"].rolling(5).sum()

        # <editable id="factor_expression">
        # LLM 只需填写此处：计算 factor_raw
        df["factor_raw"] = df["close"].pct_change(20)
        # </editable>

        # ---- 固定：因子后处理 ----
        df["factor_raw"] = df["factor_raw"].replace([np.inf, -np.inf], np.nan)
        df["factor_score"] = df["factor_raw"].rank(pct=True).fillna(0.5)

        # ---- 固定：转为买卖信号（TopN 由 sort_spec 控制）----
        df["score"] = df["factor_score"]
        df["buy_signal_raw"] = df["factor_score"] > 0
        df["sell_signal_raw"] = False
        df["direction"] = np.where(df["buy_signal_raw"], "buy", "")

        df = finalize_signals(df)
        return df
```

### 2.2 设计要点

- **只有一个 editable block**（`factor_expression`），LLM 输出 1-10 行因子计算代码。
- 基础衍生列（ret_1, ret_5, vol_20, vwap 等）在模板中预计算，LLM 可直接引用。
- `factor_raw → rank(pct=True) → factor_score` 的标准化流程固定，防止 LLM 产出不可比的因子值。
- 下游买卖信号由 `factor_score` 自动映射，保留与现有回测引擎的兼容性。

### 2.3 因子表达式示例

```python
# 短期反转
df["factor_raw"] = -df["ret_5"]

# 量价背离
df["factor_raw"] = df["ret_5"] - df["volume"].pct_change(5)

# 波动率调整动量
mom_20 = df["close"].pct_change(20)
vol_20 = df["ret_1"].rolling(20).std()
df["factor_raw"] = mom_20 / (vol_20 + 1e-8)

# VWAP 偏离 + 成交量异常
vwap_dev = (df["close"] - df["vwap"]) / (df["vwap"] + 1e-8)
vol_ratio = df["volume"] / df["volume"].rolling(20).mean()
df["factor_raw"] = vwap_dev * vol_ratio.rank(pct=True)
```

---

## 3. 模块架构

### 3.1 新增模块清单

```
ai/
  ├─ factor_template.py         # 因子模板管理（加载、渲染、提取 expression）
  ├─ factor_evaluator.py        # 因子质量评估（IC/ICIR/分层/turnover）
  ├─ factor_generator.py        # LLM 因子表达式生成（mutation/crossover/novel）
  ├─ evolution_engine.py        # EvoFactor 主循环（种群进化 + NSGA-II）
  ├─ rag_store.py               # RAG 知识库（因子代码嵌入 + 检索）
  └─ factor_feedback.py         # 可归因反馈生成
```

### 3.2 模块依赖关系

```
evolution_engine.py
  ├── factor_generator.py      (LLM 调用，生成因子表达式)
  │     ├── rag_store.py       (检索相似因子 / 失败案例)
  │     └── llm_client.py      (现有 LLM 协议)
  ├── factor_template.py       (渲染因子表达式为完整策略代码)
  ├── backtest_executor.py     (现有，执行回测)
  ├── factor_evaluator.py      (计算因子级指标)
  │     └── metrics_analyzer.py (现有，计算组合级指标)
  ├── factor_feedback.py       (生成诊断反馈)
  └── strategy_security.py     (现有，安全校验)
```

### 3.3 核心类接口

#### FactorEvaluator

```python
# ai/factor_evaluator.py

@dataclass
class FactorMetrics:
    """因子评估结果"""
    # 预测能力
    ic_mean: float            # 横截面 Pearson IC 均值
    rank_ic_mean: float       # 横截面 Spearman RankIC 均值
    icir: float               # IC / std(IC)
    positive_ic_ratio: float  # IC > 0 的期数占比

    # 分层表现
    quantile_spread: float    # Q5-Q1 收益差
    monotonicity: float       # 分层收益单调性得分 [0,1]

    # 稳健性
    train_rank_ic: float
    val_rank_ic: float
    test_rank_ic: float
    train_val_gap: float      # |train - val|
    rolling_ic_stability: float

    # 可交易性
    turnover: float           # 日均换手率
    coverage: float           # 因子覆盖率

    # 下游组合（可选）
    topn_cum_return: float
    topn_sharpe: float
    topn_max_drawdown: float


class FactorEvaluator:
    """因子质量评估器

    计算横截面 IC/RankIC/ICIR、分层收益、turnover 等指标。
    需要全市场截面数据（所有股票同日的因子值 + 未来收益）。
    """

    def __init__(self, forward_days: int = 5, n_quantiles: int = 5):
        self.forward_days = forward_days
        self.n_quantiles = n_quantiles

    def evaluate(
        self,
        factor_df: pd.DataFrame,
        split: dict[str, tuple[str, str]],
    ) -> FactorMetrics:
        """
        Args:
            factor_df: 全市场面板数据，columns 至少包含:
                trade_date, stock_code, factor_score, forward_return
            split: {"train": ("20230101","20231231"),
                    "val":   ("20240101","20241231"),
                    "test":  ("20250101","20251231")}
        Returns:
            FactorMetrics
        """
        ...

    def compute_cross_sectional_ic(
        self, factor_df: pd.DataFrame, method: str = "spearman"
    ) -> pd.Series:
        """逐日计算横截面相关系数，返回日期索引的 IC 序列"""
        ...

    def compute_quantile_returns(
        self, factor_df: pd.DataFrame
    ) -> pd.DataFrame:
        """按因子分位分组，计算各组平均收益"""
        ...
```

#### FactorGenerator

```python
# ai/factor_generator.py

class FactorGenerator:
    """LLM 因子表达式生成器

    支持三种进化操作：
    - mutate:    基于单个父因子做变异
    - crossover: 基于两个父因子做交叉
    - novel:     无父因子，从头生成新因子
    """

    def __init__(
        self,
        client: LLMClient,
        rag: RAGStore,
        template_path: Path,
        *,
        temperature: float = 0.4,
        max_tokens: int = 1024,
    ):
        ...

    def mutate(
        self,
        parent: FactorIndividual,
        feedback: str,
        temperature: float | None = None,
    ) -> str:
        """变异：基于父因子的弱点做定向修改

        Args:
            parent: 父因子个体（含代码、指标、诊断）
            feedback: 可归因诊断文本
        Returns:
            新的 factor_expression 代码片段
        """
        ...

    def crossover(
        self,
        parent_a: FactorIndividual,
        parent_b: FactorIndividual,
    ) -> str:
        """交叉：融合两个父因子的优势特征"""
        ...

    def novel(self, context: str = "") -> str:
        """全新生成：基于 RAG 检索结果产出新因子方向"""
        ...
```

#### EvolutionEngine

```python
# ai/evolution_engine.py

@dataclass
class FactorIndividual:
    """种群中的一个因子个体"""
    id: str                          # 唯一标识
    expression: str                  # factor_expression 代码
    generation: int                  # 所属代数
    parent_ids: list[str]            # 父代 ID
    operator: str                    # "mutate" / "crossover" / "novel"
    metrics: FactorMetrics | None    # 评估结果
    fitness: tuple[float, ...] | None  # 多目标适应度向量
    rank: int = 0                    # Pareto rank
    crowding_distance: float = 0.0


@dataclass
class EvolutionConfig:
    """进化参数"""
    population_size: int = 30        # 种群规模
    max_generations: int = 20        # 最大代数
    mutation_ratio: float = 0.5      # 变异占比
    crossover_ratio: float = 0.3     # 交叉占比
    novel_ratio: float = 0.2         # 全新生成占比
    elite_ratio: float = 0.2         # 精英保留比例
    # 多目标权重方向 (True=最大化, False=最小化)
    objectives: dict[str, bool] = field(default_factory=lambda: {
        "icir": True,           # 最大化 ICIR
        "turnover": False,      # 最小化 turnover
        "diversity": True,      # 最大化多样性
    })


class EvolutionEngine:
    """EvoFactor 主进化循环"""

    def __init__(
        self,
        client: LLMClient,
        config: EvolutionConfig,
        factor_template_path: Path,
        output_dir: Path,
    ):
        self.generator = FactorGenerator(client, rag, factor_template_path)
        self.evaluator = FactorEvaluator()
        self.executor = BacktestExecutor()
        self.rag = RAGStore(output_dir / "rag_index")
        self.config = config
        ...

    def run(
        self,
        data_split: dict[str, tuple[str, str]],
        seed_expressions: list[str] | None = None,
    ) -> list[FactorIndividual]:
        """执行完整进化搜索

        Returns:
            Pareto 前沿因子列表
        """
        ...

    def _initialize_population(self, seeds) -> list[FactorIndividual]:
        """初始化种群：种子因子 + LLM novel 生成"""
        ...

    def _evaluate_individual(self, ind: FactorIndividual) -> FactorIndividual:
        """评估单个因子：渲染模板 → 回测 → 因子指标"""
        ...

    def _select_parents(self, population) -> list[FactorIndividual]:
        """锦标赛选择"""
        ...

    def _nsga2_select(
        self, combined: list[FactorIndividual], n: int
    ) -> list[FactorIndividual]:
        """NSGA-II 多目标选择：快速非支配排序 + 拥挤度距离"""
        ...

    def _compute_diversity(self, ind, population) -> float:
        """计算因子与种群的平均代码距离（基于 AST 编辑距离）"""
        ...
```

#### RAGStore

```python
# ai/rag_store.py

@dataclass
class RAGEntry:
    """RAG 知识条目"""
    id: str
    expression: str          # 因子代码
    metrics_summary: str     # 指标摘要
    diagnosis: str           # 诊断/弱点描述
    embedding: np.ndarray    # TF-IDF 或 sentence embedding


class RAGStore:
    """因子知识检索库

    存储历史因子的代码、指标、诊断信息，
    支持基于代码相似度和弱点关键词的检索。
    """

    def __init__(self, index_dir: Path):
        ...

    def add(self, entry: RAGEntry) -> None:
        """添加因子到知识库"""
        ...

    def retrieve(
        self,
        query: str,
        top_k: int = 5,
        exclude_ids: set[str] | None = None,
    ) -> list[RAGEntry]:
        """检索最相关的因子"""
        ...

    def retrieve_failures(
        self,
        weakness_type: str,
        top_k: int = 3,
    ) -> list[RAGEntry]:
        """检索具有特定弱点的因子（用于避免重复错误）"""
        ...
```

---

## 4. NSGA-II 算法细节

### 4.1 目标函数

每个因子个体的适应度向量：

```
fitness = (
    f1: validation ICIR,          # 最大化
    f2: -turnover,                # 最小化换手（取负后最大化）
    f3: avg_ast_distance(ind, P), # 最大化种群多样性
)
```

### 4.2 快速非支配排序

```
输入: 种群 P = {p1, p2, ..., pN}，每个 pi 有 fitness 向量
输出: 前沿层 F1, F2, ...

1. 对每个 pi，计算:
   - n_p: 支配 pi 的个体数
   - S_p: pi 支配的个体集合

2. n_p = 0 的个体组成第一前沿 F1

3. 对 F1 中每个 p:
   对 S_p 中每个 q:
     n_q -= 1
     若 n_q = 0，q 加入下一前沿

4. 重复直到所有个体分层
```

### 4.3 拥挤度距离

同一前沿内，按各目标维度排序，计算相邻个体在该维度上的归一化距离之和。距离越大，个体越"独特"，优先保留。

### 4.4 选择策略

```
combined = parents(N) + offspring(N)  # 2N 个体
sorted_fronts = fast_nondominated_sort(combined)

new_population = []
for front in sorted_fronts:
    if len(new_population) + len(front) <= N:
        new_population.extend(front)
    else:
        # 按拥挤度距离降序补足
        front.sort(key=crowding_distance, reverse=True)
        remaining = N - len(new_population)
        new_population.extend(front[:remaining])
        break
```

---

## 5. LLM 进化算子 Prompt 设计

### 5.1 Mutation Prompt

```
你是一个量化因子工程师。请基于以下父因子进行定向变异改进。

**父因子代码**:
{parent.expression}

**父因子指标**:
- Validation RankIC: {metrics.val_rank_ic:.4f}
- ICIR: {metrics.icir:.4f}
- Turnover: {metrics.turnover:.4f}
- 分层单调性: {metrics.monotonicity:.2f}

**诊断**:
{feedback}

**相似因子参考** (RAG 检索结果):
{rag_context}

**规则**:
1. 只输出 factor_expression 块内的 Python 代码（1-10 行）
2. 最终必须赋值 df["factor_raw"]
3. 可使用的列: open, high, low, close, volume, ret_1, ret_5, vol_20, amount, vwap
4. 只用向量化 Series 运算，禁止 for/while
5. 禁止 shift 负数（未来数据）

请输出改进后的因子代码:
```

### 5.2 Crossover Prompt

```
你是一个量化因子工程师。请融合以下两个因子的优势，生成一个新因子。

**因子 A**:
代码: {parent_a.expression}
RankIC: {a.val_rank_ic:.4f}, ICIR: {a.icir:.4f}, Turnover: {a.turnover:.4f}
优势: {a_strength}

**因子 B**:
代码: {parent_b.expression}
RankIC: {b.val_rank_ic:.4f}, ICIR: {b.icir:.4f}, Turnover: {b.turnover:.4f}
优势: {b_strength}

请融合两者优势，输出新的 factor_expression 代码:
```

### 5.3 Novel Prompt

```
你是一个量化因子工程师。请为 A 股市场设计一个全新的横截面选股因子。

**已有因子方向** (避免重复):
{existing_directions_summary}

**参考知识**:
{rag_novel_context}

请输出一个新颖的 factor_expression 代码:
```

---

## 6. 因子评估核心算法

### 6.1 横截面 IC 计算

```python
def compute_cross_sectional_ic(factor_df, method="spearman"):
    """
    factor_df columns: trade_date, stock_code, factor_score, forward_return
    """
    ic_series = factor_df.groupby("trade_date").apply(
        lambda g: g["factor_score"].corr(g["forward_return"], method=method)
    )
    return ic_series
```

### 6.2 分层收益与单调性

```python
def compute_quantile_returns(factor_df, n_quantiles=5):
    def _quantile_group(g):
        g["quantile"] = pd.qcut(
            g["factor_score"], n_quantiles, labels=False, duplicates="drop"
        )
        return g

    factor_df = factor_df.groupby("trade_date", group_keys=False).apply(_quantile_group)
    quantile_returns = factor_df.groupby("quantile")["forward_return"].mean()
    return quantile_returns

def compute_monotonicity(quantile_returns):
    """分层收益单调性：Spearman rank correlation with group index"""
    from scipy.stats import spearmanr
    ranks = range(len(quantile_returns))
    corr, _ = spearmanr(ranks, quantile_returns.values)
    return abs(corr)
```

### 6.3 获取全市场截面数据

因子评估需要全市场截面数据（当日所有股票的因子值 + 未来 N 日收益）。这需要对现有回测流程做适配：

```python
def build_factor_panel(
    factor_func,       # 因子计算函数
    stock_list,        # 全市场股票列表
    start_date, end_date,
    forward_days=5,
):
    """
    对每只股票运行因子函数，汇总为全市场面板。
    利用现有 data_loader + engine_batch 的并行能力。
    """
    # 1. 并行计算每只股票的因子值
    # 2. 拼接为 (trade_date, stock_code, factor_score) 面板
    # 3. 计算 forward_return = close(t+forward_days) / close(t) - 1
    # 4. 返回完整面板 DataFrame
    ...
```

这是与现有系统集成的关键桥梁。可以复用 `backtest/engine_batch.py` 的 Joblib 并行框架。

---

## 7. 与现有代码的集成方案

### 7.1 复用清单

| 现有模块 | 复用方式 |
|---------|---------|
| `ai/llm_client.py` | 直接复用 LLMClient Protocol |
| `ai/backtest_executor.py` | 下游组合验证时复用 |
| `ai/metrics_analyzer.py` | 下游组合指标计算复用 |
| `ai/strategy_security.py` | 因子代码安全校验复用 |
| `ai/strategy_validator.py` | 因子策略结构校验复用 |
| `backtest/engine_batch.py` | 因子面板并行计算复用 Joblib 框架 |
| `backtest/signal/processor.py` | TopN 信号提取复用 |
| `strategy_library/builtin/common.py` | `preprocess_ohlcv()` / `finalize_signals()` |
| `data/data_loader.py` | 行情数据加载 |
| `indicators/indicator_utils.py` | 技术指标函数（RSI, MACD, BB 等） |

### 7.2 评估流程两条路径

```
路径 A: 因子级评估（快速，主路径）
  factor_expression → factor_template 渲染
  → engine_batch 并行计算全市场因子值
  → factor_evaluator 计算 IC/ICIR/分层

路径 B: 下游组合验证（慢速，验证路径）
  factor_expression → factor_template 渲染为完整策略
  → BacktestExecutor.run() 执行 TopN 回测
  → MetricsAnalyzer.compute() 计算组合指标
```

路径 A 用于进化过程中的快速筛选（每个因子 ~10s）。
路径 B 用于最终 Pareto 前沿因子的落地验证（每个因子 ~60s）。

### 7.3 配置扩展

在 `config/config.ini` 的 `[ai]` section 新增：

```ini
[ai]
# 现有配置保持不变
# ...

# EvoFactor 新增配置
evo_population_size = 30
evo_max_generations = 20
evo_mutation_ratio = 0.5
evo_crossover_ratio = 0.3
evo_novel_ratio = 0.2
evo_elite_ratio = 0.2
evo_forward_days = 5
evo_n_quantiles = 5
evo_factor_template = strategies/templates/factor_template.py
```

---

## 8. 实验设计

### 8.1 数据切分

```
Train:      2023-01-01 ~ 2023-12-31
Validation: 2024-01-01 ~ 2024-12-31
Test (OOS): 2025-01-01 ~ 2025-12-31
```

- Train: 用于因子进化过程中的初筛。
- Validation: 用于 NSGA-II 的适应度函数（主选择依据）。
- Test: 最终只报告一次，不参与搜索过程。

### 8.2 实验矩阵

#### EXP-1: 生成方式对比（核心实验）

| 方法 | 描述 |
|-----|------|
| B1-ZeroShot | LLM 一次性生成 30 个因子，无迭代 |
| B2-GreedyIter | 现有 iteration_engine 单链贪心（改造为因子级） |
| B3-RandomMut | 随机 AST 变异（传统 GP 风格） |
| B4-ClassicFactors | 经典因子基线（反转、动量、波动率、量价） |
| **P1-EvoFactor** | **本文方法：LLM 进化 + NSGA-II + RAG** |

每组运行 5 次（不同随机种子），报告：
- 可执行因子率（executable rate）
- Validation RankIC 分布
- ICIR 分布
- OOS RankIC 保持率
- Pareto 前沿大小
- 分层收益单调性

#### EXP-2: 进化算子消融

| 变体 | 描述 |
|-----|------|
| P1-full | 完整 EvoFactor |
| P1-no-rag | 去掉 RAG 知识注入 |
| P1-no-crossover | 只用 mutation + novel，去掉 crossover |
| P1-single-obj | 单目标（只看 ICIR），去掉 NSGA-II |
| P1-random-select | 保留 LLM 算子，但用随机选择替代 NSGA-II |

#### EXP-3: 搜索效率对比

- X 轴：LLM 调用次数（计算预算）
- Y 轴：最佳 validation ICIR
- 绘制各方法的收敛曲线

#### EXP-4: 中性化与稳健性

对 EXP-1 产出的 Pareto 前沿因子：
- 市值中性化后的 RankIC
- 行业中性化后的 RankIC
- 不同市场状态（牛/熊/震荡）下的 RankIC 稳定性
- 不同 forward_days（1/5/10/20）下的 IC 衰减曲线

#### EXP-5: 下游组合验证

对入选因子通过路径 B 做完整回测：
- TopN long-only 组合收益/夏普/回撤
- 开启交易成本后的表现
- slot/broker 引擎一致性

### 8.3 统计检验

- 组间差异：Mann-Whitney U test（非参数）
- 效应量：Cohen's d 或 Cliff's delta
- 多重检验校正：Bonferroni 或 FDR (Benjamini-Hochberg)
- 置信区间：Bootstrap 95% CI
- 每组至少 5 次独立运行

---

## 9. 实施路线图

### Phase 0: 因子模板与评估器（Week 1-2）

**目标**：跑通 "因子表达式 → 评估指标" 的最小闭环。

任务：
1. 编写 `strategies/templates/factor_template.py`
2. 编写 `ai/factor_template.py`（模板加载、expression 提取与渲染）
3. 编写 `ai/factor_evaluator.py`（IC/RankIC/ICIR/分层/turnover）
4. 编写 `build_factor_panel()` 工具函数（复用 engine_batch 并行）
5. 用 4 个经典因子（反转、动量、波动率、量价）验证评估器正确性

验收标准：
- 经典因子的 IC/ICIR 结果与文献方向一致
- 分层收益图可生成

### Phase 1: LLM 因子生成器（Week 3）

**目标**：LLM 能根据 prompt 生成合法因子表达式。

任务：
1. 编写 `ai/factor_generator.py`（mutate/crossover/novel 三个算子）
2. 编写 prompt 模板
3. 安全校验适配（复用 `strategy_security.py`）
4. 测试：单次 novel 生成 30 个因子，统计可执行率

验收标准：
- 可执行率 > 80%
- 生成的因子表达式 1-10 行，无安全问题

### Phase 2: 进化引擎（Week 4-5）

**目标**：完整 EvoFactor 进化循环可运行。

任务：
1. 编写 `ai/evolution_engine.py`（种群初始化、进化循环、NSGA-II 选择）
2. 实现 AST 编辑距离用于多样性度量
3. 实现种群日志和 Pareto 前沿输出
4. 端到端运行一次完整进化（30 种群 × 20 代）

验收标准：
- 进化过程中 Pareto 前沿逐代扩展
- 最终前沿中至少 5 个因子 validation ICIR > 0.3

### Phase 3: RAG 知识库（Week 5-6）

**目标**：RAG 检索提升因子生成质量。

任务：
1. 编写 `ai/rag_store.py`（TF-IDF 嵌入 + 余弦相似度检索）
2. 编写 `ai/factor_feedback.py`（可归因诊断生成）
3. 将 RAG 注入 mutation/crossover/novel prompt
4. 对比 有/无 RAG 的因子生成质量

验收标准：
- RAG 检索相关性合理（top-5 检索结果与 query 主题一致）
- 有 RAG 的 mutation 相比无 RAG 产出更多样化的因子

### Phase 4: 基线实现与实验运行（Week 6-7）

**目标**：完成全部实验。

任务：
1. 实现 B1-ZeroShot、B2-GreedyIter、B3-RandomMut 基线
2. 准备 B4-ClassicFactors 基线
3. 运行 EXP-1 至 EXP-5
4. 统计检验与图表生成

验收标准：
- 5 组实验全部完成，结果可复现
- EvoFactor 在至少 2 个核心指标上优于所有基线

### Phase 5: 论文写作（Week 8-10）

**目标**：完成可投稿论文。

任务：
1. Introduction + Related Work
2. Methodology（EvoFactor 系统描述）
3. Experiments（5 组实验结果与分析）
4. Discussion + Conclusion
5. 附录（消融实验、参数敏感性、复现指南）

---

## 10. 目标期刊

按 SCI 分区优先级排序：

| 优先级 | 期刊 | 分区 | 方向匹配 |
|-------|------|------|---------|
| 1 | Expert Systems with Applications | Q1 | AI + 金融应用 |
| 2 | Information Sciences | Q1 | 智能系统 + 优化 |
| 3 | IEEE Trans. Evolutionary Computation | Q1 | 进化算法 + LLM |
| 4 | Knowledge-Based Systems | Q1 | 知识驱动 + AI |
| 5 | Applied Soft Computing | Q1 | 计算智能 + 金融 |
| 6 | Quantitative Finance | Q2 | 纯量化金融 |

建议标题方向：

> **EvoFactor: LLM-Guided Evolutionary Search for Cross-Sectional Alpha Factor Discovery with Multi-Objective Selection**

中文对应：

> 基于大语言模型引导的多目标进化因子搜索框架

---

## 11. 风险与缓解

| 风险 | 影响 | 缓解措施 |
|-----|------|---------|
| LLM 生成的因子表达式不可执行 | 进化效率下降 | 编译预检 + 安全沙箱 + 重试机制 |
| 因子全市场评估太慢 | 进化代数受限 | 路径 A 快速评估 + Joblib 并行 |
| NSGA-II 在高维目标上退化 | 选择压力不足 | 限制为 3 个目标 |
| OOS 因子表现塌陷 | 论文结论不成立 | 强化 validation 选择，不在 test 上调参 |
| 与经典因子高度重复 | 增量贡献不足 | RAG 排除已有方向 + 多样性目标 |
| 进化种群早熟收敛 | 搜索空间探索不足 | novel 算子占比 20% + 拥挤度距离 |

---

## 12. 关键判断门槛

以下条件如果不满足，建议调整方向而非强行投稿：

1. EvoFactor 的 validation ICIR 中位数 > B2-GreedyIter 的中位数（p < 0.05）。
2. OOS (test) RankIC 不低于 validation 的 50%。
3. 至少 3 个 Pareto 前沿因子在中性化后仍有效。
4. 下游 TopN 组合在成本开启后 Sharpe > 0.5。
5. 因子与经典基线的平均相关性 < 0.5。
6. 因子可执行率 > 70%。
