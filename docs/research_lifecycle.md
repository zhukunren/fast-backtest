# 研究生命周期管理方案

## 一、核心流程设计

```
策略构思 → Spec 编写 → 验证 → 回测 → 审计 → 稳健性测试 → 报告 → 实验登记 → 决策
```

## 二、标准化目录结构

```
research/
├── specs/                           # 策略声明
│   ├── momentum_v1.yaml
│   └── mean_reversion_v2.yaml
│
├── runs/                            # 回测运行记录
│   └── 20260706_143022_momentum_v1/
│       ├── config.json              # 运行配置快照
│       ├── spec.yaml               # 策略 Spec 副本
│       ├── metadata.json           # 运行元数据
│       ├── artifacts/              # 核心产物
│       │   ├── metrics.json       # 绩效指标
│       │   ├── trades.csv         # 交易明细
│       │   ├── equity_curve.csv   # 净值曲线
│       │   ├── positions.csv      # 持仓记录
│       │   ├── target_weights.csv # 目标权重
│       │   └── manifest.json      # 产物清单
│       ├── audit/                  # 审计结果
│       │   ├── reproducibility.json
│       │   ├── research_bias.json
│       │   └── hashes.json        # 四维 hash
│       ├── robustness/             # 稳健性测试
│       │   ├── cost_stress.json
│       │   ├── param_perturbation.json
│       │   ├── is_oos_comparison.json
│       │   └── regime_analysis.json
│       └── report/                 # 研究报告
│           ├── research_report.md
│           ├── research_report.html
│           └── assets/
│               ├── equity_curve.png
│               ├── drawdown.png
│               └── monthly_returns.png
│
├── experiments/                     # 实验登记
│   ├── experiments.jsonl           # 实验日志
│   └── experiments_index.json      # 索引
│
└── templates/                       # 模板
    ├── strategy_spec_template.yaml
    └── report_template.md
```

## 三、策略 Spec 设计（strategy_spec.yaml）

```yaml
schema_version: "1.0"
strategy_id: "momentum_topn_v1"
name: "20日动量TopN轮动策略"

# 研究假设
research:
  hypothesis: "20日动量在短期内具有延续性"
  rationale: "动量效应源于信息扩散延迟和投资者行为偏差"
  author: "研究员A"
  created_at: "2026-07-06"
  
# 市场和数据
market:
  asset_class: "equity"
  region: "cn"
  currency: "CNY"
  
# 股票池
universe:
  type: "static"  # static | index | filter
  symbols: []     # 空表示全市场
  filters:
    - "market_cap > 1e9"
    - "liquidity_rank < 1000"
  point_in_time: false
  survivorship_bias_policy: "warn"
  
# 策略参数
strategy:
  type: "TopN"
  params:
    top_n: 10
    holding_period_days: 5
    indicators:
      momentum_20:
        type: "pct_change"
        params:
          period: 20
    sort_spec:
      - column: "momentum_20"
        order: "desc"
    filters:
      - column: "momentum_20"
        operator: ">"
        value: 0
        
# 执行假设
execution:
  signal_time: "close_t"           # 信号生成时点
  trade_time: "next_open"          # 交易执行时点
  fill_price: "next_open"          # 成交价格
  rebalance_frequency: "weekly"    # 调仓频率
  initial_capital: 1000000
  lot_size: 100
  cash_annual_return: 0.02
  
# 成本模型
cost:
  commission_rate: 0.0003
  stamp_duty_rate: 0.001          # A股印花税
  slippage_rate: 0.001
  min_commission: 5.0
  
# 验证配置
validation:
  train_period:
    start: "2020-01-01"
    end: "2023-12-31"
  test_period:
    start: "2024-01-01"
    end: "2025-12-31"
  required_oos: true
  min_oos_days: 252
  
# 基准
benchmark:
  symbols: ["000300.SH"]  # 沪深300
  
# 稳健性测试配置
robustness:
  cost_multipliers: [1.0, 2.0, 3.0]
  parameter_perturbation:
    top_n: [8, 10, 12]
    momentum_20.period: [15, 20, 25]
  regime_analysis:
    enabled: true
    regimes: ["bull", "bear", "sideways"]
    
# 决策规则
decision_policy:
  reject_if:
    fatal_audit_findings: true
    oos_sharpe_lt: 0.0
    max_drawdown_lt: -0.40
  warn_if:
    oos_sharpe_lt: 0.5
    max_drawdown_lt: -0.30
  promote_if:
    oos_sharpe_gte: 1.0
    max_drawdown_gte: -0.20
    calmar_ratio_gte: 1.5
```

## 四、实施阶段

### Phase 1: 基础设施（2周）

**目标**：建立标准化目录结构和产物输出

#### 1.1 创建核心模块

```python
# core/research/
├── __init__.py
├── lifecycle.py          # 生命周期管理器
├── run_manager.py        # 运行管理器
└── artifact_manager.py   # 产物管理器
```

#### 1.2 Run Manager 实现

```python
# core/research/run_manager.py
from dataclasses import dataclass
from pathlib import Path
from datetime import datetime
import json
import hashlib

@dataclass
class RunMetadata:
    """运行元数据"""
    run_id: str
    strategy_id: str
    strategy_name: str
    created_at: str
    status: str  # running | completed | failed
    config_hash: str
    spec_hash: str
    
class RunManager:
    """管理回测运行的完整生命周期"""
    
    def __init__(self, research_root: Path):
        self.research_root = Path(research_root)
        self.runs_dir = self.research_root / "runs"
        self.runs_dir.mkdir(parents=True, exist_ok=True)
        
    def create_run(self, strategy_name: str, spec_path: Path | None = None) -> Path:
        """创建新的运行目录"""
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        run_id = f"{timestamp}_{strategy_name}"
        run_dir = self.runs_dir / run_id
        
        # 创建标准目录结构
        (run_dir / "artifacts").mkdir(parents=True)
        (run_dir / "audit").mkdir(parents=True)
        (run_dir / "robustness").mkdir(parents=True)
        (run_dir / "report" / "assets").mkdir(parents=True)
        
        # 保存元数据
        metadata = RunMetadata(
            run_id=run_id,
            strategy_id=strategy_name,
            strategy_name=strategy_name,
            created_at=datetime.now().isoformat(),
            status="running",
            config_hash="",
            spec_hash="",
        )
        self._save_metadata(run_dir, metadata)
        
        # 复制 spec（如果提供）
        if spec_path and spec_path.exists():
            import shutil
            shutil.copy(spec_path, run_dir / "spec.yaml")
            
        return run_dir
        
    def _save_metadata(self, run_dir: Path, metadata: RunMetadata):
        """保存运行元数据"""
        with open(run_dir / "metadata.json", "w", encoding="utf-8") as f:
            json.dump(metadata.__dict__, f, indent=2, ensure_ascii=False)
            
    def load_metadata(self, run_dir: Path) -> RunMetadata:
        """加载运行元数据"""
        with open(run_dir / "metadata.json", "r", encoding="utf-8") as f:
            data = json.load(f)
        return RunMetadata(**data)
        
    def update_status(self, run_dir: Path, status: str):
        """更新运行状态"""
        metadata = self.load_metadata(run_dir)
        metadata.status = status
        self._save_metadata(run_dir, metadata)
```

#### 1.3 Artifact Manager 实现

```python
# core/research/artifact_manager.py
from pathlib import Path
from typing import Any
import json
import pandas as pd

class ArtifactManager:
    """管理回测产物的保存和加载"""
    
    def __init__(self, run_dir: Path):
        self.run_dir = Path(run_dir)
        self.artifacts_dir = self.run_dir / "artifacts"
        
    def save_metrics(self, metrics: dict[str, Any]):
        """保存绩效指标"""
        path = self.artifacts_dir / "metrics.json"
        with open(path, "w", encoding="utf-8") as f:
            json.dump(metrics, f, indent=2, ensure_ascii=False)
            
    def save_trades(self, trades: pd.DataFrame):
        """保存交易明细"""
        path = self.artifacts_dir / "trades.csv"
        trades.to_csv(path, index=False, encoding="utf-8-sig")
        
    def save_equity_curve(self, equity: pd.DataFrame):
        """保存净值曲线"""
        path = self.artifacts_dir / "equity_curve.csv"
        equity.to_csv(path, index=True, encoding="utf-8-sig")
        
    def save_positions(self, positions: pd.DataFrame):
        """保存持仓记录"""
        path = self.artifacts_dir / "positions.csv"
        positions.to_csv(path, index=True, encoding="utf-8-sig")
        
    def save_target_weights(self, weights: pd.DataFrame):
        """保存目标权重"""
        path = self.artifacts_dir / "target_weights.csv"
        weights.to_csv(path, index=True, encoding="utf-8-sig")
        
    def create_manifest(self) -> dict:
        """创建产物清单"""
        manifest = {
            "created_at": pd.Timestamp.now().isoformat(),
            "artifacts": []
        }
        
        for artifact_file in self.artifacts_dir.glob("*"):
            if artifact_file.name == "manifest.json":
                continue
            manifest["artifacts"].append({
                "name": artifact_file.name,
                "size_bytes": artifact_file.stat().st_size,
                "path": str(artifact_file.relative_to(self.run_dir)),
            })
            
        path = self.artifacts_dir / "manifest.json"
        with open(path, "w", encoding="utf-8") as f:
            json.dump(manifest, f, indent=2, ensure_ascii=False)
            
        return manifest
        
    def load_metrics(self) -> dict:
        """加载绩效指标"""
        path = self.artifacts_dir / "metrics.json"
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
```

### Phase 2: 审计系统（3周）

#### 2.1 创建审计模块

```python
# core/audit/
├── __init__.py
├── reproducibility.py    # 可复现性审计
├── research_bias.py      # 研究偏差审计
└── hash_tracker.py       # Hash 追踪
```

#### 2.2 Research Bias Auditor

```python
# core/audit/research_bias.py
from dataclasses import dataclass
from typing import Literal
import pandas as pd

@dataclass
class AuditFinding:
    """审计发现"""
    id: str
    level: Literal["fatal", "warning", "info"]
    category: str
    message: str
    details: dict
    
class ResearchBiasAuditor:
    """研究偏差审计器"""
    
    def __init__(self):
        self.findings: list[AuditFinding] = []
        
    def audit(
        self,
        spec: dict,
        trades: pd.DataFrame,
        equity_curve: pd.DataFrame,
        config: dict,
    ) -> list[AuditFinding]:
        """执行完整审计"""
        self.findings = []
        
        self._check_execution_lag(spec)
        self._check_cost_model(spec)
        self._check_oos_validation(spec)
        self._check_benchmark(spec)
        self._check_survivorship_bias(spec)
        self._check_trade_count(trades)
        self._check_drawdown(equity_curve)
        
        return self.findings
        
    def _check_execution_lag(self, spec: dict):
        """检查信号与成交时间冲突"""
        execution = spec.get("execution", {})
        signal_time = execution.get("signal_time", "")
        trade_time = execution.get("trade_time", "")
        
        if signal_time == "close_t" and trade_time == "close_t":
            self.findings.append(AuditFinding(
                id="execution_lag",
                level="fatal",
                category="lookahead_bias",
                message="信号生成和交易执行在同一根K线，存在未来函数风险",
                details={
                    "signal_time": signal_time,
                    "trade_time": trade_time,
                    "fix": "将 trade_time 改为 next_open",
                }
            ))
            
    def _check_cost_model(self, spec: dict):
        """检查成本模型"""
        cost = spec.get("cost", {})
        commission = cost.get("commission_rate", 0)
        slippage = cost.get("slippage_rate", 0)
        
        if commission == 0:
            self.findings.append(AuditFinding(
                id="zero_commission",
                level="fatal",
                category="cost_model",
                message="佣金为零，回测结果不可信",
                details={"commission_rate": commission}
            ))
            
        if slippage == 0:
            self.findings.append(AuditFinding(
                id="zero_slippage",
                level="warning",
                category="cost_model",
                message="滑点为零，可能高估实际收益",
                details={"slippage_rate": slippage}
            ))
            
    def _check_oos_validation(self, spec: dict):
        """检查样本外验证"""
        validation = spec.get("validation", {})
        test_period = validation.get("test_period", {})
        
        if not test_period:
            self.findings.append(AuditFinding(
                id="missing_oos",
                level="fatal",
                category="validation",
                message="缺少样本外测试期，无法验证策略泛化能力",
                details={"validation": validation}
            ))
            
    def _check_benchmark(self, spec: dict):
        """检查基准"""
        benchmark = spec.get("benchmark", {})
        symbols = benchmark.get("symbols", [])
        
        if not symbols:
            self.findings.append(AuditFinding(
                id="missing_benchmark",
                level="warning",
                category="benchmark",
                message="缺少基准对比，难以评估超额收益",
                details={"benchmark": benchmark}
            ))
            
    def _check_survivorship_bias(self, spec: dict):
        """检查幸存者偏差"""
        universe = spec.get("universe", {})
        universe_type = universe.get("type", "")
        pit = universe.get("point_in_time", False)
        
        if universe_type == "static" and not pit:
            self.findings.append(AuditFinding(
                id="survivorship_bias",
                level="warning",
                category="data_quality",
                message="静态股票池且未使用时点数据，可能存在幸存者偏差",
                details={
                    "universe_type": universe_type,
                    "point_in_time": pit,
                    "recommendation": "考虑使用时点股票池或全市场动态筛选"
                }
            ))
            
    def _check_trade_count(self, trades: pd.DataFrame):
        """检查交易次数"""
        trade_count = len(trades)
        
        if trade_count < 30:
            self.findings.append(AuditFinding(
                id="low_trade_count",
                level="warning",
                category="statistical_significance",
                message=f"交易次数过少（{trade_count}），统计显著性不足",
                details={
                    "trade_count": trade_count,
                    "recommendation": "增加样本量或延长回测区间"
                }
            ))
            
    def _check_drawdown(self, equity_curve: pd.DataFrame):
        """检查最大回撤"""
        if "equity" not in equity_curve.columns:
            return
            
        equity = equity_curve["equity"]
        running_max = equity.expanding().max()
        drawdown = (equity - running_max) / running_max
        max_dd = drawdown.min()
        
        if max_dd < -0.40:
            self.findings.append(AuditFinding(
                id="extreme_drawdown",
                level="fatal",
                category="risk",
                message=f"最大回撤过大（{max_dd:.2%}），超出可接受范围",
                details={
                    "max_drawdown": float(max_dd),
                    "threshold": -0.40
                }
            ))
            
    def get_summary(self) -> dict:
        """获取审计摘要"""
        return {
            "total_findings": len(self.findings),
            "fatal_count": sum(1 for f in self.findings if f.level == "fatal"),
            "warning_count": sum(1 for f in self.findings if f.level == "warning"),
            "info_count": sum(1 for f in self.findings if f.level == "info"),
            "has_fatal": any(f.level == "fatal" for f in self.findings),
            "findings": [
                {
                    "id": f.id,
                    "level": f.level,
                    "category": f.category,
                    "message": f.message,
                    "details": f.details,
                }
                for f in self.findings
            ]
        }
```

### Phase 3: Spec 系统（3周）

#### 3.1 Spec Validator

```python
# core/research/spec_validator.py
from typing import Any
import yaml

class SpecValidator:
    """策略 Spec 验证器"""
    
    def __init__(self):
        self.errors: list[str] = []
        self.warnings: list[str] = []
        
    def validate(self, spec_path: str) -> bool:
        """验证 Spec 文件"""
        with open(spec_path, "r", encoding="utf-8") as f:
            spec = yaml.safe_load(f)
            
        self._validate_schema(spec)
        self._validate_research(spec)
        self._validate_universe(spec)
        self._validate_execution(spec)
        self._validate_cost(spec)
        self._validate_validation(spec)
        
        return len(self.errors) == 0
        
    def _validate_schema(self, spec: dict):
        """验证 schema 版本"""
        if "schema_version" not in spec:
            self.errors.append("缺少 schema_version 字段")
            
    def _validate_research(self, spec: dict):
        """验证研究假设"""
        research = spec.get("research", {})
        
        if not research.get("hypothesis"):
            self.errors.append("缺少研究假设（research.hypothesis）")
            
    def _validate_universe(self, spec: dict):
        """验证股票池配置"""
        universe = spec.get("universe", {})
        
        if not universe:
            self.errors.append("缺少股票池配置（universe）")
            
    def _validate_execution(self, spec: dict):
        """验证执行配置"""
        execution = spec.get("execution", {})
        
        if "signal_time" not in execution:
            self.errors.append("缺少信号时间配置（execution.signal_time）")
            
        if "trade_time" not in execution:
            self.errors.append("缺少交易时间配置（execution.trade_time）")
            
    def _validate_cost(self, spec: dict):
        """验证成本模型"""
        cost = spec.get("cost", {})
        
        if not cost:
            self.errors.append("缺少成本模型配置（cost）")
            
    def _validate_validation(self, spec: dict):
        """验证样本外配置"""
        validation = spec.get("validation", {})
        test_period = validation.get("test_period", {})
        
        if not test_period:
            self.warnings.append("建议配置样本外测试期（validation.test_period）")
```

### Phase 4: 稳健性测试（2周）

#### 4.1 Robustness Runner

```python
# core/audit/robustness.py
from dataclasses import dataclass
from typing import Any
import pandas as pd

@dataclass
class RobustnessResult:
    """稳健性测试结果"""
    test_type: str
    status: str  # pass | warn | fail
    baseline_metric: float
    test_metric: float
    degradation_pct: float
    details: dict

class RobustnessRunner:
    """稳健性测试运行器"""
    
    def __init__(self, run_dir: Path):
        self.run_dir = Path(run_dir)
        self.robustness_dir = self.run_dir / "robustness"
        
    def run_all_tests(
        self,
        spec: dict,
        baseline_metrics: dict,
        backtest_fn: callable,
    ) -> list[RobustnessResult]:
        """运行所有稳健性测试"""
        results = []
        
        # 1. 成本压力测试
        results.extend(self._test_cost_stress(spec, baseline_metrics, backtest_fn))
        
        # 2. 参数扰动测试
        results.extend(self._test_parameter_perturbation(spec, baseline_metrics, backtest_fn))
        
        # 3. IS/OOS 对比
        results.append(self._test_is_oos_comparison(spec, baseline_metrics))
        
        # 4. 市场状态分析
        results.extend(self._test_regime_analysis(spec, baseline_metrics, backtest_fn))
        
        # 保存结果
        self._save_results(results)
        
        return results
        
    def _test_cost_stress(
        self,
        spec: dict,
        baseline_metrics: dict,
        backtest_fn: callable,
    ) -> list[RobustnessResult]:
        """成本压力测试"""
        results = []
        multipliers = spec.get("robustness", {}).get("cost_multipliers", [2.0])
        baseline_sharpe = baseline_metrics.get("sharpe_ratio", 0)
        
        for multiplier in multipliers:
            # 修改成本参数
            stressed_spec = self._apply_cost_multiplier(spec, multiplier)
            
            # 重新回测
            stressed_metrics = backtest_fn(stressed_spec)
            stressed_sharpe = stressed_metrics.get("sharpe_ratio", 0)
            
            # 计算退化
            if baseline_sharpe != 0:
                degradation = (stressed_sharpe - baseline_sharpe) / abs(baseline_sharpe)
            else:
                degradation = 0
                
            # 评估状态
            if degradation < -0.5:  # 退化超过50%
                status = "fail"
            elif degradation < -0.3:  # 退化超过30%
                status = "warn"
            else:
                status = "pass"
                
            results.append(RobustnessResult(
                test_type="cost_stress",
                status=status,
                baseline_metric=baseline_sharpe,
                test_metric=stressed_sharpe,
                degradation_pct=degradation * 100,
                details={"cost_multiplier": multiplier}
            ))
            
        return results
        
    def _test_parameter_perturbation(
        self,
        spec: dict,
        baseline_metrics: dict,
        backtest_fn: callable,
    ) -> list[RobustnessResult]:
        """参数扰动测试"""
        results = []
        perturbations = spec.get("robustness", {}).get("parameter_perturbation", {})
        baseline_sharpe = baseline_metrics.get("sharpe_ratio", 0)
        
        for param_path, test_values in perturbations.items():
            for test_value in test_values:
                # 修改参数
                perturbed_spec = self._apply_parameter_change(spec, param_path, test_value)
                
                # 重新回测
                perturbed_metrics = backtest_fn(perturbed_spec)
                perturbed_sharpe = perturbed_metrics.get("sharpe_ratio", 0)
                
                # 计算退化
                if baseline_sharpe != 0:
                    degradation = (perturbed_sharpe - baseline_sharpe) / abs(baseline_sharpe)
                else:
                    degradation = 0
                    
                # 评估状态
                if degradation < -0.4:
                    status = "fail"
                elif degradation < -0.2:
                    status = "warn"
                else:
                    status = "pass"
                    
                results.append(RobustnessResult(
                    test_type="parameter_perturbation",
                    status=status,
                    baseline_metric=baseline_sharpe,
                    test_metric=perturbed_sharpe,
                    degradation_pct=degradation * 100,
                    details={
                        "parameter": param_path,
                        "test_value": test_value
                    }
                ))
                
        return results
        
    def _test_is_oos_comparison(
        self,
        spec: dict,
        baseline_metrics: dict,
    ) -> RobustnessResult:
        """样本内/样本外对比"""
        # 需要分别计算 IS 和 OOS 指标
        is_sharpe = baseline_metrics.get("is_sharpe_ratio", 0)
        oos_sharpe = baseline_metrics.get("oos_sharpe_ratio", 0)
        
        if is_sharpe != 0:
            degradation = (oos_sharpe - is_sharpe) / abs(is_sharpe)
        else:
            degradation = 0
            
        # OOS 显著退化视为失败
        if degradation < -0.5:
            status = "fail"
        elif degradation < -0.3:
            status = "warn"
        else:
            status = "pass"
            
        return RobustnessResult(
            test_type="is_oos_comparison",
            status=status,
            baseline_metric=is_sharpe,
            test_metric=oos_sharpe,
            degradation_pct=degradation * 100,
            details={
                "is_period": spec.get("validation", {}).get("train_period"),
                "oos_period": spec.get("validation", ).get("test_period"),
            }
        )
        
    def _save_results(self, results: list[RobustnessResult]):
        """保存稳健性测试结果"""
        summary = {
            "total_tests": len(results),
            "pass_count": sum(1 for r in results if r.status == "pass"),
            "warn_count": sum(1 for r in results if r.status == "warn"),
            "fail_count": sum(1 for r in results if r.status == "fail"),
            "results": [
                {
                    "test_type": r.test_type,
                    "status": r.status,
                    "baseline_metric": r.baseline_metric,
                    "test_metric": r.test_metric,
                    "degradation_pct": r.degradation_pct,
                    "details": r.details,
                }
                for r in results
            ]
        }
        
        import json
        with open(self.robustness_dir / "summary.json", "w", encoding="utf-8") as f:
            json.dump(summary, f, indent=2, ensure_ascii=False)
```

### Phase 5: 实验登记系统（1周）

#### 5.1 Experiment Registry

```python
# core/research/experiment_registry.py
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
import json

@dataclass
class Experiment:
    """实验记录"""
    experiment_id: str
    strategy_id: str
    strategy_name: str
    run_id: str
    spec_hash: str
    created_at: str
    metrics: dict
    audit_summary: dict
    robustness_summary: dict
    decision: str  # reject | watchlist | candidate | promoted
    notes: str = ""

class ExperimentRegistry:
    """实验登记册"""
    
    def __init__(self, research_root: Path):
        self.research_root = Path(research_root)
        self.experiments_dir = self.research_root / "experiments"
        self.experiments_dir.mkdir(parents=True, exist_ok=True)
        self.log_path = self.experiments_dir / "experiments.jsonl"
        
    def register(
        self,
        run_dir: Path,
        decision: str,
        notes: str = "",
    ) -> Experiment:
        """登记一次实验"""
        # 加载运行数据
        artifact_manager = ArtifactManager(run_dir)
        metrics = artifact_manager.load_metrics()
        
        # 加载审计结果
        audit_path = run_dir / "audit" / "research_bias.json"
        with open(audit_path, "r", encoding="utf-8") as f:
            audit_summary = json.load(f)
            
        # 加载稳健性结果
        robustness_path = run_dir / "robustness" / "summary.json"
        with open(robustness_path, "r", encoding="utf-8") as f:
            robustness_summary = json.load(f)
            
        # 加载元数据
        run_manager = RunManager(self.research_root)
        metadata = run_manager.load_metadata(run_dir)
        
        # 创建实验记录
        experiment = Experiment(
            experiment_id=f"exp_{datetime.now().strftime('%Y%m%d_%H%M%S')}",
            strategy_id=metadata.strategy_id,
            strategy_name=metadata.strategy_name,
            run_id=metadata.run_id,
            spec_hash=metadata.spec_hash,
            created_at=datetime.now().isoformat(),
            metrics=metrics,
            audit_summary=audit_summary,
            robustness_summary=robustness_summary,
            decision=decision,
            notes=notes,
        )
        
        # 追加到日志
        with open(self.log_path, "a", encoding="utf-8") as f:
            f.write(json.dumps(experiment.__dict__, ensure_ascii=False) + "\n")
            
        # 更新索引
        self._update_index()
        
        return experiment
        
    def _update_index(self):
        """更新实验索引"""
        experiments = list(self.list_all())
        
        index = {
            "total_experiments": len(experiments),
            "by_decision": {},
            "recent": [
                {
                    "experiment_id": exp.experiment_id,
                    "strategy_name": exp.strategy_name,
                    "decision": exp.decision,
                    "sharpe_ratio": exp.metrics.get("sharpe_ratio"),
                    "created_at": exp.created_at,
                }
                for exp in sorted(experiments, key=lambda e: e.created_at, reverse=True)[:10]
            ]
        }
        
        # 按决策分组统计
        for exp in experiments:
            decision = exp.decision
            if decision not in index["by_decision"]:
                index["by_decision"][decision] = 0
            index["by_decision"][decision] += 1
            
        with open(self.experiments_dir / "experiments_index.json", "w", encoding="utf-8") as f:
            json.dump(index, f, indent=2, ensure_ascii=False)
            
    def list_all(self):
        """列出所有实验"""
        if not self.log_path.exists():
            return
            
        with open(self.log_path, "r", encoding="utf-8") as f:
            for line in f:
                if line.strip():
                    data = json.loads(line)
                    yield Experiment(**data)
                    
    def get_by_strategy(self, strategy_id: str) -> list[Experiment]:
        """获取特定策略的所有实验"""
        return [exp for exp in self.list_all() if exp.strategy_id == strategy_id]
```

### Phase 6: 命令行工具（2周）

#### 6.1 CLI 设计

```python
# tools/research_cli.py
import click
from pathlib import Path
from core.research.lifecycle import ResearchLifecycle

@click.group()
def cli():
    """急速回测研究生命周期管理工具"""
    pass

@cli.command()
@click.argument("strategy_name")
@click.option("--spec", type=click.Path(exists=True), help="策略 Spec 文件路径")
def create_run(strategy_name: str, spec: str | None):
    """创建新的运行目录"""
    lifecycle = ResearchLifecycle()
    run_dir = lifecycle.create_run(strategy_name, spec)
    click.echo(f"✓ 运行目录已创建: {run_dir}")

@cli.command()
@click.argument("spec_path", type=click.Path(exists=True))
def validate_spec(spec_path: str):
    """验证策略 Spec"""
    from core.research.spec_validator import SpecValidator
    
    validator = SpecValidator()
    is_valid = validator.validate(spec_path)
    
    if validator.errors:
        click.echo("✗ 验证失败:")
        for error in validator.errors:
            click.echo(f"  - {error}", err=True)
            
    if validator.warnings:
        click.echo("⚠ 警告:")
        for warning in validator.warnings:
            click.echo(f"  - {warning}")
            
    if is_valid:
        click.echo("✓ Spec 验证通过")
    else:
        raise click.ClickException("Spec 验证失败")

@cli.command()
@click.argument("run_dir", type=click.Path(exists=True))
def audit(run_dir: str):
    """执行审计"""
    from core.audit.research_bias import ResearchBiasAuditor
    
    run_path = Path(run_dir)
    auditor = ResearchBiasAuditor()
    
    # 加载数据
    import yaml
    with open(run_path / "spec.yaml", "r", encoding="utf-8") as f:
        spec = yaml.safe_load(f)
        
    import pandas as pd
    trades = pd.read_csv(run_path / "artifacts" / "trades.csv")
    equity = pd.read_csv(run_path / "artifacts" / "equity_curve.csv", index_col=0)
    
    # 执行审计
    findings = auditor.audit(spec, trades, equity, {})
    summary = auditor.get_summary()
    
    # 保存结果
    import json
    audit_path = run_path / "audit" / "research_bias.json"
    with open(audit_path, "w", encoding="utf-8") as f:
        json.dump(summary, f, indent=2, ensure_ascii=False)
        
    # 输出摘要
    click.echo(f"审计完成: {summary['total_findings']} 项发现")
    click.echo(f"  致命: {summary['fatal_count']}")
    click.echo(f"  警告: {summary['warning_count']}")
    click.echo(f"  信息: {summary['info_count']}")
    
    if summary["has_fatal"]:
        click.echo("\n✗ 存在致命问题，策略不可用", err=True)
        for finding in summary["findings"]:
            if finding["level"] == "fatal":
                click.echo(f"  - {finding['message']}", err=True)

@cli.command()
@click.argument("run_dir", type=click.Path(exists=True))
def robustness(run_dir: str):
    """执行稳健性测试"""
    from core.audit.robustness import RobustnessRunner
    
    click.echo("稳健性测试功能开发中...")

@cli.command()
@click.argument("run_dir", type=click.Path(exists=True))
@click.option("--decision", type=click.Choice(["reject", "watchlist", "candidate", "promoted"]), required=True)
@click.option("--notes", default="", help="备注")
def register(run_dir: str, decision: str, notes: str):
    """登记实验"""
    from core.research.experiment_registry import ExperimentRegistry
    
    registry = ExperimentRegistry(Path("research"))
    experiment = registry.register(Path(run_dir), decision, notes)
    
    click.echo(f"✓ 实验已登记: {experiment.experiment_id}")
    click.echo(f"  策略: {experiment.strategy_name}")
    click.echo(f"  决策: {experiment.decision}")

@cli.command()
def list_experiments():
    """列出所有实验"""
    from core.research.experiment_registry import ExperimentRegistry
    
    registry = ExperimentRegistry(Path("research"))
    experiments = list(registry.list_all())
    
    if not experiments:
        click.echo("暂无实验记录")
        return
        
    click.echo(f"共 {len(experiments)} 个实验:\n")
    
    for exp in sorted(experiments, key=lambda e: e.created_at, reverse=True)[:20]:
        sharpe = exp.metrics.get("sharpe_ratio", 0)
        click.echo(f"{exp.experiment_id}  {exp.strategy_name:30s}  "
                   f"Sharpe={sharpe:6.2f}  {exp.decision:10s}  {exp.created_at[:10]}")

if __name__ == "__main__":
    cli()
```

#### 6.2 使用示例

```bash
# 1. 创建运行目录
python tools/research_cli.py create-run momentum_v1 --spec research/specs/momentum_v1.yaml

# 2. 验证 Spec
python tools/research_cli.py validate-spec research/specs/momentum_v1.yaml

# 3. 执行回测（使用现有 main.py）
python main.py

# 4. 执行审计
python tools/research_cli.py audit research/runs/20260706_143022_momentum_v1/

# 5. 执行稳健性测试
python tools/research_cli.py robustness research/runs/20260706_143022_momentum_v1/

# 6. 登记实验
python tools/research_cli.py register research/runs/20260706_143022_momentum_v1/ --decision candidate --notes "表现良好"

# 7. 查看实验列表
python tools/research_cli.py list-experiments
```

## 五、完整的生命周期流程

### 工作流示例

```python
# core/research/lifecycle.py
from pathlib import Path
from typing import Any
import yaml

class ResearchLifecycle:
    """研究生命周期管理器"""
    
    def __init__(self, research_root: Path | None = None):
        self.research_root = Path(research_root or "research")
        self.run_manager = RunManager(self.research_root)
        self.experiment_registry = ExperimentRegistry(self.research_root)
        
    def run_complete_pipeline(
        self,
        spec_path: Path,
        backtest_fn: callable,
    ) -> tuple[Path, str]:
        """执行完整的研究管线
        
        Returns:
            (run_dir, decision)
        """
        # 1. 验证 Spec
        print("Step 1/7: 验证 Spec...")
        validator = SpecValidator()
        if not validator.validate(spec_path):
            raise ValueError(f"Spec 验证失败: {validator.errors}")
            
        # 2. 创建运行目录
        print("Step 2/7: 创建运行目录...")
        with open(spec_path, "r", encoding="utf-8") as f:
            spec = yaml.safe_load(f)
        strategy_name = spec.get("strategy_id", "unknown")
        run_dir = self.run_manager.create_run(strategy_name, spec_path)
        
        try:
            # 3. 执行回测
            print("Step 3/7: 执行回测...")
            result = backtest_fn(spec)
            
            # 4. 保存产物
            print("Step 4/7: 保存产物...")
            artifact_manager = ArtifactManager(run_dir)
            artifact_manager.save_metrics(result["metrics"])
            artifact_manager.save_trades(result["trades"])
            artifact_manager.save_equity_curve(result["equity_curve"])
            artifact_manager.create_manifest()
            
            # 5. 执行审计
            print("Step 5/7: 执行审计...")
            auditor = ResearchBiasAuditor()
            findings = auditor.audit(
                spec,
                result["trades"],
                result["equity_curve"],
                result["config"]
            )
            audit_summary = auditor.get_summary()
            
            # 保存审计结果
            import json
            with open(run_dir / "audit" / "research_bias.json", "w", encoding="utf-8") as f:
                json.dump(audit_summary, f, indent=2, ensure_ascii=False)
                
            # 6. 执行稳健性测试
            print("Step 6/7: 执行稳健性测试...")
            robustness_runner = RobustnessRunner(run_dir)
            robustness_results = robustness_runner.run_all_tests(
                spec,
                result["metrics"],
                backtest_fn
            )
            
            # 7. 决策
            print("Step 7/7: 生成决策...")
            decision = self._make_decision(
                spec,
                result["metrics"],
                audit_summary,
                robustness_results
            )
            
            # 8. 登记实验
            experiment = self.experiment_registry.register(
                run_dir,
                decision,
                notes=f"自动生成决策: {decision}"
            )
            
            # 9. 更新运行状态
            self.run_manager.update_status(run_dir, "completed")
            
            print(f"\n✓ 管线执行完成")
            print(f"  运行目录: {run_dir}")
            print(f"  决策: {decision}")
            print(f"  实验ID: {experiment.experiment_id}")
            
            return run_dir, decision
            
        except Exception as e:
            self.run_manager.update_status(run_dir, "failed")
            raise
            
    def _make_decision(
        self,
        spec: dict,
        metrics: dict,
        audit_summary: dict,
        robustness_results: list,
    ) -> str:
        """基于规则生成决策"""
        decision_policy = spec.get("decision_policy", {})
        
        # 检查拒绝条件
        reject_if = decision_policy.get("reject_if", {})
        
        if reject_if.get("fatal_audit_findings") and audit_summary.get("has_fatal"):
            return "reject"
            
        oos_sharpe = metrics.get("oos_sharpe_ratio", 0)
        if oos_sharpe < reject_if.get("oos_sharpe_lt", -999):
            return "reject"
            
        max_dd = metrics.get("max_drawdown", 0)
        if max_dd < reject_if.get("max_drawdown_lt", -1):
            return "reject"
            
        # 检查警告条件
        warn_if = decision_policy.get("warn_if", )
        
        if oos_sharpe < warn_if.get("oos_sharpe_lt", -999):
            return "watchlist"
            
        if max_dd < warn_if.get("max_drawdown_lt", -1):
            return "watchlist"
            
        # 检查稳健性
        robustness_fail_count = sum(1 for r in robustness_results if r.status == "fail")
        if robustness_fail_count > 0:
            return "watchlist"
            
        # 检查晋升条件
        promote_if = decision_policy.get("promote_if", {})
        
        if (oos_sharpe >= promote_if.get("oos_sharpe_gte", 999) and
            max_dd >= promote_if.get("max_drawdown_gte", -1) and
            metrics.get("calmar_ratio", 0) >= promote_if.get("calmar_ratio_gte", 999)):
            return "promoted"
            
        # 默认候选
        return "candidate"
```

## 六、与现有系统集成

### 6.1 集成到 main.py

```python
# main.py 修改
from core.research.lifecycle import ResearchLifecycle
from pathlib import Path

def main() -> int:
    # 判断是否使用研究生命周期模式
    import sys
    if "--research" in sys.argv:
        # 新模式：完整研究管线
        spec_path = Path(sys.argv[sys.argv.index("--research") + 1])
        
        lifecycle = ResearchLifecycle()
        
        def backtest_fn(spec):
            # 调用现有回测逻辑
            from app import run_application
            # ... 转换 spec 到配置
            return run_application()
            
        run_dir, decision = lifecycle.run_complete_pipeline(spec_path, backtest_fn)
        
        print(f"\n研究完成: {decision}")
        return 0
    else:
        # 旧模式：直接回测
        from app import run_application
        return run_application()
```

### 6.2 Web UI 集成

在 `web/` 下添加研究管理页面：

```
web/frontend/src/features/research/
├── ResearchOverview.vue        # 研究概览
├── ExperimentList.vue          # 实验列表
├── RunDetail.vue               # 运行详情
└── SpecEditor.vue              # Spec 编辑器
```

API 端点：

```python
# web/api/research.py
from flask import Blueprint, jsonify, request
from core.research.experiment_registry import ExperimentRegistry

research_bp = Blueprint("research", __name__)

@research_bp.route("/api/research/experiments", methods=["GET"])
def list_experiments():
    """获取实验列表"""
    registry = ExperimentRegistry(Path("research"))
    experiments = [
        {
            "experiment_id": exp.experiment_id,
            "strategy_name": exp.strategy_name,
            "decision": exp.decision,
            "sharpe_ratio": exp.metrics.get("sharpe_ratio"),
            "created_at": exp.created_at,
        }
        for exp in registry.list_all()
    ]
    return jsonify(experiments)

@research_bp.route("/api/research/runs/<run_id>", methods=["GET"])
def get_run_detail(run_id: str):
    """获取运行详情"""
    run_dir = Path("research/runs") / run_id
    
    # 加载各种产物
    artifact_manager = ArtifactManager(run_dir)
    metrics = artifact_manager.load_metrics()
    
    import json
    with open(run_dir / "audit" / "research_bias.json") as f:
        audit = json.load(f)
        
    return jsonify({
        "run_id": run_id,
        "metrics": metrics,
        "audit": audit,
    })
```

## 七、迁移路径

### 阶段 1：非侵入式添加（2周）

**目标**：不修改现有代码，只添加新功能

1. 创建 `core/research/` 模块
2. 创建 `core/audit/` 模块
3. 实现 `RunManager` 和 `ArtifactManager`
4. 实现 CLI 工具

**验证**：可以在现有回测后手动调用审计和产物管理

```bash
# 现有流程
python main.py

# 新增：手动审计
python tools/research_cli.py audit output/latest/
```

### 阶段 2：Spec 系统（3周）

**目标**：引入声明式配置，但保持向后兼容

1. 实现 Spec schema 和 validator
2. 实现 Spec → Strategy 的编译器
3. 支持从 Spec 或代码两种方式运行

**验证**：

```bash
# 新方式：从 Spec
python main.py --spec research/specs/momentum_v1.yaml

# 旧方式：从代码（仍然支持）
python main.py
```

### 阶段 3：完整管线（3周）

**目标**：自动化整个研究流程

1. 实现 `ResearchLifecycle`
2. 集成审计和稳健性测试
3. 实现实验登记

**验证**：

```bash
# 一键完整管线
python main.py --research research/specs/momentum_v1.yaml

# 输出：
# Step 1/7: 验证 Spec...
# Step 2/7: 创建运行目录...
# ...
# ✓ 管线执行完成
# 决策: candidate
```

### 阶段 4：Web UI（2周）

**目标**：可视化研究管理

1. 添加研究概览页
2. 添加实验对比页
3. 集成 Spec 编辑器

### 阶段 5：优化和迭代（持续）

1. 性能优化
2. 更多审计规则
3. 更多稳健性测试
4. 用户反馈迭代

## 八、优先级建议

### 立即开始（高优先级）

1. **标准化产物输出** — RunManager + ArtifactManager
   - 影响：建立标准，后续功能依赖它
   - 工作量：3天
   - 风险：低

2. **Research Bias Auditor** — 核心审计功能
   - 影响：立即提升回测可信度
   - 工作量：5天
   - 风险：低

### 近期添加（中优先级）

3. **Spec 系统** — 声明式配置
   - 影响：提升策略管理能力
   - 工作量：2周
   - 风险：中（需要设计好向后兼容）

4. **Experiment Registry** — 防止选择性记忆
   - 影响：科学化策略评估
   - 工作量：3天
   - 风险：低

### 未来规划（低优先级）

5. **Robustness Runner** — 完整稳健性测试
6. **Web UI 集成** — 可视化管理
7. **Strategy/Universe 分离** — 架构优化

## 九、成功指标

### 定量指标

1. **可复现性**：相同 Spec 100% 产出相同结果
2. **审计覆盖率**：10+ 项常见回测陷阱检测
3. **实验登记率**：所有回测 100% 登记
4. **决策准确率**：自动决策与人工评估 90%+ 一致

### 定性指标

1. **易用性**：新策略从创建到决策 < 30分钟
2. **透明度**：所有决策可追溯、可审计
3. **协作性**：团队成员可共享和对比实验
4. **可信度**：减少"看起来很好实际不行"的策略

## 十、总结

这个方案借鉴了 open-xquant 的优秀设计，同时保持急速回测的工程优势：

**核心价值**：
- 从"快速回测"升级到"科学研究"
- 从"单次运行"升级到"完整生命周期"
- 从"人工判断"升级到"自动化审计"

**实施原则**：
- 渐进式：不破坏现有功能
- 标准化：建立统一规范
- 自动化：减少人工操作
- 可追溯：保证可复现性

开始实施吗？我建议从 Phase 1 的 RunManager 和 ArtifactManager 开始。