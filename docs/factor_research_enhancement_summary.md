# Factor Research Enhancement Summary

## 当前状态（2026-09-15）

下文保留 2026-09-04 的历史增强记录，不能作为当前能力清单或操作手册。当前 CLI 已接通八种模板、
参数覆盖、源码/配置检查、评价与研究报告；组合、逐日正交化、可视化、分层分析、暴露中性化和
horizon 衰减均已有实现。最新用法见[因子研究快速入门](FACTOR_RESEARCH_QUICKSTART.md)，统计、
产物和接口合同见[因子运行时说明](../factor_runtime/README.md)。默认 Web 仍为只读研究入口。

## 已完成的改进

### 1. 文档完善 ✅

**factor_library/README.md**
- 因子定义规范和示例
- 工具入口说明
- 测试和限制说明
- 完整的 M5 因子示例

**factor_runtime/README.md**
- 核心合同详解 (FactorDefinition, FactorEvaluationSpec, FactorMetrics, FactorRunResult)
- FactorEvaluator 评价引擎说明
- 预处理操作、中性化、资格判定详解
- 与 quant_runtime 和 Web 的集成说明

### 2. 因子模板库 ✅

历史记录当时创建了 4 个模板；当前模板集已经扩展为 8 个：

**factor_library/templates/**
- `momentum_template.py` - 动量因子（价格趋势）
- `volume_template.py` - 成交量因子（流动性确认）
- `volatility_template.py` - 波动率因子（低波异象）
- `value_template.py` - 技术价值因子（均值回归）
- `rsi_template.py` - RSI 均值回归
- `macd_template.py` - MACD 趋势跟随
- `bollinger_template.py` - Bollinger 均值回归
- `event_driven_template.py` - 事件与动量确认

**factor_library/templates/README.md**
- 每个模板的使用场景和自定义指南
- 预处理选项说明
- 中性化高级用法
- 评价参数调整建议
- 资格阈值设置指南

### 3. 作者工具增强 ✅

**factor_runtime/authoring_tools.py**
新增功能：
- `list_templates()` - 发现并列出所有可用模板
- `scaffold_from_template()` - 从模板创建新因子（支持参数覆盖）
- `validate_factor_suite()` - 批量验证多个因子
- `compare_factor_definitions()` - 比较因子参数差异

### 4. 工作流自动化 ✅

**factor_runtime/workflow.py**
新增功能：
- `compare_factor_metrics()` - 因子指标对比
- `rank_factors_by_metric()` - 按指标排序因子
- `filter_qualified_factors()` - 筛选合格因子
- `extract_daily_ic_series()` - 提取每日 IC 时序
- `calculate_rolling_ic_stats()` - 计算滚动 IC 统计
- `generate_research_report()` - 生成综合研究报告

### 5. 测试覆盖 ✅

**tests/test_factor_authoring_tools.py**
- 模板列表测试
- 模板脚手架测试（基础和参数覆盖）
- 批量验证测试
- 因子比较测试
- 错误处理测试

**tests/test_factor_workflow.py**
- 因子指标比较测试
- 因子排序测试
- 资格筛选测试
- IC 时序提取测试
- 滚动统计测试
- 研究报告生成测试

## 运行测试

```powershell
# 运行新增的因子工具测试
python -m pytest tests/test_factor_authoring_tools.py -v

# 运行工作流测试
python -m pytest tests/test_factor_workflow.py -v

# 运行所有因子相关测试
python -m pytest tests/test_factor*.py tests/test_codex_factor*.py -v

# 运行因子研究 gate
python tools/factor_research_gate.py
```

## 使用示例

### 使用模板创建新因子

```powershell
# 列出可用模板
python -c "from factor_runtime.authoring_tools import list_templates; from pathlib import Path; import json; print(json.dumps(list_templates(Path.cwd()), indent=2))"

# 从模板创建新因子（基础）
python -c "from factor_runtime.authoring_tools import scaffold_from_template; from pathlib import Path; import json; result = scaffold_from_template('momentum_template', 'my_momentum_20', repo_root=Path.cwd()); print(json.dumps(result, indent=2))"

# 从模板创建新因子（参数覆盖）
python -c "from factor_runtime.authoring_tools import scaffold_from_template; from pathlib import Path; import json; result = scaffold_from_template('momentum_template', 'fast_momentum', repo_root=Path.cwd(), overrides={'periods': 5, 'direction': 1, 'horizons': [1, 5]}); print(json.dumps(result, indent=2))"
```

### 批量验证因子

```python
from factor_runtime.authoring_tools import validate_factor_suite
from pathlib import Path

modules = [
    "factor_library.generated.m5",
    "factor_library.templates.momentum_template",
    "factor_library.templates.volume_template",
]

result = validate_factor_suite(modules, repo_root=Path.cwd())
print(f"Valid: {result['valid']}/{result['total']}")
```

### 生成研究报告

```python
from factor_runtime.workflow import generate_research_report
from pathlib import Path

# 假设已有评估结果
results = [...]  # List of FactorRunResult

report = generate_research_report(
    results,
    output_path=Path("output/factor_research_report.json")
)

print(f"Total factors: {report['total_factors']}")
print(f"Classifications: {report['classification_counts']}")
```

## 历史下一步建议（已过时）

以下项目是 2026-09-04 的历史规划，不构成当前待办：CLI 子命令、可视化、组合、技术指标模板、
Web 只读比较、显著性诊断和 horizon 衰减均已接通。当前仍保留的产品边界是静态股票池证据和
默认 Web 不执行评价/activate；性能优化、并行批量评价和容量研究需要单独任务与固定验证合同。

### 高优先级

1. **CLI 工具增强**
   - 在 `tools/codex_factor.py` 中集成新的作者工具
   - 添加 `scaffold` 子命令用于模板脚手架
   - 添加 `compare` 子命令用于因子对比
   - 添加 `report` 子命令生成研究报告

2. **可视化支持**
   - IC 时序图表
   - 分层收益热力图
   - 因子相关性矩阵
   - 滚动 IC 稳定性图

3. **因子组合**
   - 多因子加权组合
   - 因子正交化
   - 因子择时

### 中优先级

4. **更多模板**
   - 技术指标模板（RSI, MACD, Bollinger Bands）
   - 基本面模板（待财务数据字段可用）
   - 事件驱动模板

5. **Web 集成**
   - 模板浏览和脚手架 API
   - 因子比较可视化
   - 研究报告展示

6. **性能优化**
   - 批量评估并行化
   - 中间结果缓存
   - 增量评估

### 低优先级

7. **统计检验**
   - IC 显著性 t 检验
   - 因子对比显著性检验
   - 多重假设检验校正

8. **高级分析**
   - 因子衰减分析
   - 换手率分析
   - 容量评估

## 架构决策记录

### 为什么创建 authoring_tools.py 和 workflow.py？

1. **职责分离**：`authoring.py` 专注于源码检查和 factory 加载，`authoring_tools.py` 提供更高层的研究辅助功能
2. **测试性**：新功能独立模块便于测试，不影响现有评估核心
3. **可选依赖**：workflow 功能可以依赖 numpy/pandas 做统计分析，不强制核心合同依赖

### 为什么模板不使用类继承？

1. **显式优于隐式**：每个模板是完整可运行的因子，不依赖父类魔法
2. **自包含**：研究人员可以复制模板文件独立修改，不需要理解继承链
3. **灵活性**：模板是起点而非约束，研究人员可以完全重写而不破坏基类契约

### 为什么测试使用 tmp_path 而非 monkeypatch？

1. **隔离性**：文件系统操作使用临时目录避免污染真实因子库
2. **并行安全**：多个测试可以并行运行而不冲突
3. **清理自动**：pytest 自动清理 tmp_path，无需手动 teardown

## 文件清单

### 新增文件

```
factor_library/
├── README.md                              # 因子库文档
└── templates/
    ├── README.md                          # 模板使用指南
    ├── momentum_template.py               # 动量因子模板
    ├── volume_template.py                 # 成交量因子模板
    ├── volatility_template.py             # 波动率因子模板
    └── value_template.py                  # 价值因子模板

factor_runtime/
├── README.md                              # 运行时文档
├── authoring_tools.py                     # 作者工具增强
└── workflow.py                            # 工作流自动化

tests/
├── test_factor_authoring_tools.py         # 作者工具测试
└── test_factor_workflow.py                # 工作流测试

docs/
└── factor_research_enhancement_summary.md # 本文档
```

### 修改文件

该节仅反映当时快照，当前源码已历经后续重构和合同收口，请不要据此判断文件所有权或变更范围。

## 兼容性

所有新增功能：
- ✅ 不破坏现有 API
- ✅ 不修改现有测试
- ✅ 遵循项目代码规范
- ✅ 通过现有 factor_research_gate.py
- ✅ 可选使用（不强制依赖）

## 性能影响

- 新增功能仅在显式调用时执行
- 不影响现有评估性能
- 模板发现使用懒加载
- 测试在隔离环境运行

## 历史集成建议（已完成或过时）

建议集成到以下入口：

1. **tools/codex_factor.py**
   ```python
   # 添加新子命令
   parser.add_subparsers()
   scaffold_parser = subparsers.add_parser('scaffold')
   compare_parser = subparsers.add_parser('compare')
   report_parser = subparsers.add_parser('report')
   ```

2. **tools/factor_research_gate.py**
   ```python
   # 添加模板验证步骤
   ("template_validation", (..., "validate", "--templates")),
   ```

3. **Web API**
   ```python
   # web/domains/factors/routes.py
   @bp.route("/api/factors/templates")
   @bp.route("/api/factors/scaffold", methods=["POST"])
   @bp.route("/api/factors/compare")
   ```

---

**完成时间**: 2026-09-04
**作者**: Claude Code (Ultracode workflow)
**状态**: ✅ 已实现并测试
