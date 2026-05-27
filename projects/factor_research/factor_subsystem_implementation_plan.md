# 因子子系统实施规划

最后更新：2026-03-20

## 目标

在当前“策略开发 + 回测 + 诊断”系统之外，建设一个独立的因子研究子系统，并以清晰边界接入现有系统：

- `factors/`
  - 因子定义、模板、内置因子、生成因子
- `factorlab/`
  - 因子加载、校验、安全、评估、中性化、注册、桥接、执行入口
- `[factors]`
  - 独立配置段，禁止混入 `[ai]`

核心原则：

1. 因子是独立研究对象，不附属于旧 AI 执行器。
2. 先建立稳定的因子契约、评估、注册、桥接，再决定由哪种编码工具生成。
3. 与现有回测系统通过桥接层连接，不把因子研究逻辑污染到主回测链路。
4. 规划文件必须同步维护完成状态，不允许只更新代码不更新计划。

## 目标目录

```text
factors/
  __init__.py
  base.py
  loader.py
  builtin/
  generated/
  templates/

factorlab/
  __init__.py
  schema.py
  validator.py
  security.py
  labels.py
  neutralizer.py
  evaluator.py
  selector.py
  registry.py
  bridge.py
  runner.py
```

## 阶段计划

| 阶段 | 内容 | 状态 |
|------|------|------|
| P0 | 规划文件、docs 索引、独立 `[factors]` 配置 | `completed` |
| P1 | `factors/` 与 `factorlab/` 完整骨架 | `completed` |
| P2 | 因子加载/静态校验/安全校验/模板 | `completed` |
| P3 | 因子评估：标签、RankIC、ICIR、分组收益、单调性、中性化接口 | `completed` |
| P4 | 因子注册表、选择器、执行工具 | `completed` |
| P5 | 策略桥接层：把批准因子接入策略模板/运行时 | `completed` |
| P6 | 测试、离线验证、文档收口 | `completed` |

## 任务清单

### P0

- [x] 新增本规划文件
- [x] docs 索引加入因子子系统规划入口
- [x] 新增 `[factors]` 配置段
- [x] `AppConfig` 增加 `factors` 配置模型

### P1

- [x] 新增 `factors/` 包
- [x] 新增 `factorlab/` 包
- [x] 建立 `projects/factor_research/factors/templates/factor_template.py`
- [x] 建立内置基线因子模块

### P2

- [x] `factorlab/validator.py`
- [x] `factorlab/security.py`
- [x] `factors/loader.py`
- [x] `factors/base.py`

### P3

- [x] `factorlab/labels.py`
- [x] `factorlab/neutralizer.py`
- [x] `factorlab/evaluator.py`
- [x] `factorlab/schema.py`

### P4

- [x] `factorlab/registry.py`
- [x] `factorlab/selector.py`
- [x] `factorlab/runner.py`
- [x] `projects/factor_research/factorlab/tools/evaluate_factor.py`（`projects/factor_research/tools/evaluate_factor.py` 保留项目内兼容转发）

### P5

- [x] `factorlab/bridge.py`
- [x] 因子接入策略层的标准接口
- [x] 批准因子列表/因子包机制

### P6

- [x] 单元测试
- [x] 离线端到端验证
- [x] README / handbook / docs 索引更新
- [x] 回写本规划文件状态

## 已完成实现

### 配置与边界

- 新增独立 `[factors]` 配置段，接入 `AppConfig.factors`
- 因子域与主回测链解耦，独立入口为 `python -m projects.factor_research.factorlab.tools.evaluate_factor`
- `factorlab.__init__` 改为惰性导出，消除 `factors <-> factorlab` 导入环路

### 因子定义域

- `factors/base.py`：因子元信息、输出契约、`build_factor` 适配
- `factors/loader.py`：路径 / 模块双形态加载，接入安全与结构校验
- `projects/factor_research/factors/templates/factor_template.py`：三块 editable 因子模板
- `factors/builtin/price_volume_trend.py`：基线量价趋势因子

### 因子研究域

- `factorlab/security.py`：AST 级危险导入 / 调用拦截
- `factorlab/validator.py`：`FACTOR_META` 与 `build_factor(df)` 结构校验
- `factorlab/labels.py`：多周期 forward return 标签
- `factorlab/neutralizer.py`：行业 / size 中性化
- `factorlab/evaluator.py`：RankIC、ICIR、分组收益、单调性；支持 `lower_better` 方向统一化
- `factorlab/selector.py`：validation 门槛与因子池相关性检查
- `factorlab/registry.py`：JSONL 注册表与批准因子列表加载
- `factorlab/bridge.py`：单因子 / 多因子 / 注册表批准因子桥接到策略输入 DataFrame
- `factorlab/runner.py`：股票池加载、因子面板生成、split 评估、产物写出、注册表写入

### 文档与使用入口

- `README.md` 新增因子子系统入口、配置与测试说明
- `docs/README.md` 新增因子域实施规划入口
- `docs/handbook.md` 新增 `factors/` / `factorlab/` 目录、运行契约与命令说明

## 验证记录

已执行：

```text
python -m pytest projects/factor_research/tests -q
python -m pytest tests/test_basic.py -q
```

结果：

- 因子域定向测试 `6 passed`
- 基础项目导入 / 配置 / 策略加载 / 数据读取测试 `5 passed`

## 进度日志

- 2026-03-20：建立规划文件，准备按“架构合理优先”实施因子域分层。
- 2026-03-20：完成独立 `[factors]` 配置段接入与 `factors/` / `factorlab/` 基础骨架。
- 2026-03-20：完成 `registry / selector / bridge / runner / projects/factor_research/factorlab/tools/evaluate_factor.py`，形成独立因子研究链路。
- 2026-05-26：因子域整体迁入 `projects/factor_research/`，默认输出同步迁到 `projects/factor_research/output/`。
- 2026-03-20：完成离线测试、基础回归与文档收口，当前计划项全部完成。`projects.factor_research.factorlab.bridge.attach_registered_factors()` 与 `strategies/templates/factor_driven_template.py` 已作为策略接入样板补充。

