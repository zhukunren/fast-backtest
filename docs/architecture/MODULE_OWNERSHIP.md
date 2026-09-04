# 模块所有权

## 核心模块

| 模块 | 所有者 | 公共 API | 主要消费者 |
|------|--------|----------|-----------|
| `backtest/engines/` | Engine 子系统 | `registry.py`, engine base classes | CLI, batch executor, web API |
| `backtest/allocation/` | Portfolio 子系统 | `segment.py`, allocator interface | Engines, broker |
| `backtest/broker/` | Execution 子系统 | `portfolio_allocator.py`, execution protocols | Engines, evaluation |
| `backtest/panel_native/` | Data 子系统 | `selection.py`, panel access | Engines, strategies |
| `backtest/metrics/` | Metrics 子系统 | `engine_metrics_trade_ops.py`, metric protocols | Evaluation, reporting |
| `backtest/artifacts/` | Artifact 子系统 | `catalog.py`, `generation.py`, artifact protocols | CLI, web, batch |
| `backtest/reporting/` | Reporting 子系统 | `diagnostic_projection.py` | Evaluation, web |
| `backtest/evaluation/` | Evaluation 子系统 | `assess_broker_projection.py` | Engines, reporting |
| `backtest/orchestration/` | Orchestration 子系统 | `mode_runners.py` (四种模式) | CLI, web API |
| `strategies/` | Strategy 子系统 | `API.md`, template base classes | Engines, authoring tools |
| `config/` | Configuration 子系统 | `__init__.py`, `models.py` | All modules |
| `data/` | Data 子系统 | `panel_contract.PanelContract` | Panel native, engines |
| `web/` | Web 子系统 | Flask routes, REST API | Frontend, external clients |
| `web/frontend/` | Frontend 子系统 | Vue 3 components, Vite build | Web backend |
| `tools/` | Tooling 子系统 | CLI scripts, verification gates | Developers, CI |

---

## 子系统详情

### Engine 子系统
**所有者：** `backtest/engines/`  
**职责：** 执行策略逻辑，管理模拟生命周期  

**公共 API：**
- `registry.py::get_engine(name)` - Engine 工厂
- Base engine classes in `engines/base.py`

**消费者：** CLI, batch executor, web API

**导入规则：** 可导入 allocation, broker, panel_native, metrics。不得导入 web 或 tools。

---

### Portfolio 子系统
**所有者：** `backtest/allocation/`  
**职责：** 组合构建，segment 管理  

**公共 API：**
- `segment.py::Segment` - Portfolio segment 抽象
- Allocator interface

**消费者：** Engines, broker  

**导入规则：** 可导入 panel_native, metrics。不得导入 engines 或 web。

---

### Execution 子系统
**所有者：** `backtest/broker/`  
**职责：** 订单执行，成交模拟  

**公共 API：**
- `portfolio_allocator.py` - Portfolio 分配器
- Execution protocols

**消费者：** Engines, evaluation  

**导入规则：** 可导入 allocation, panel_native。不得导入 engines。

---

### Data 子系统
**所有者：** `backtest/panel_native/` 和 `data/`  
**职责：** Panel 数据访问，PIT 数据管理  

**公共 API：**
- `selection.py` - Panel 选择和加载
- `data.panel_contract.PanelContract` - Panel 请求/键/OHLCV/manifest 合同

**消费者：** Engines, strategies, broker  

**导入规则：** 最小依赖。不得导入 engines 或 web。

---

### Metrics 子系统
**所有者：** `backtest/metrics/`  
**职责：** 性能指标计算  

**公共 API：**
- `engine_metrics_trade_ops.py` - 交易操作指标
- Metric protocols

**消费者：** Evaluation, reporting  

**导入规则：** 可导入 panel_native。不得导入 engines 或 broker。

---

### Artifact 子系统
**所有者：** `backtest/artifacts/`  
**职责：** 回测产物管理、生成、剪枝  

**公共 API：**
- `catalog.py` - Artifact 目录
- `generation.py` - 产物生成
- `generation_pruning.py` - 产物剪枝
- Artifact protocols

**消费者：** CLI, web, batch  

**导入规则：** 可导入所有 backtest 子模块。不得导入 web。

---

### Reporting 子系统
**所有者：** `backtest/reporting/`  
**职责：** 诊断报告，broker 投影  

**公共 API：**
- `diagnostic_projection.py` - 诊断投影 owner

**消费者：** Evaluation, web  

**导入规则：** 可导入 evaluation, metrics。

---

### Evaluation 子系统
**所有者：** `backtest/evaluation/`  
**职责：** 回测结果评估，broker 投影评估  

**公共 API：**
- `assess_broker_projection.py` - Broker 成交投影 owner

**消费者：** Engines, reporting  

**导入规则：** 可导入 metrics, broker。

---

### Orchestration 子系统
**所有者：** `backtest/orchestration/`  
**职责：** Panel/single/fixed-rebalance 模式运行器  

**公共 API：**
- `mode_runners.py` - 四种模式 owner (panel curve, panel assess, single, fixed_rebalance)

**消费者：** CLI, web API  

**导入规则：** 可导入所有 backtest 子模块。

---

### Strategy 子系统
**所有者：** `strategies/`  
**职责：** 策略逻辑容器，模板系统  

**公共 API：**
- `API.md` - 策略开发合同
- Template base classes in `templates/`
- `authoring/recipes/` - 作者指南

**消费者：** Engines, authoring tools  

**导入规则：** 最小依赖。不得导入 backtest 内部模块。

---

### Configuration 子系统
**所有者：** `config/`  
**职责：** 配置管理，验证，缓存  

**公共 API：**
- `__init__.py::get_config()` - 配置访问
- `models.py` - Pydantic schemas

**消费者：** All modules  

**导入规则：** 无依赖（base layer）。

---

### Web 子系统
**所有者：** `web/`  
**职责：** Web 服务器，REST API，策略库管理  

**公共 API：**
- Flask routes (`/api/strategies`, `/api/backtest/run`, etc.)
- `library_metadata_contract` - Web metadata owner
- `library_runtime_batch` - Web runtime owner

**消费者：** Frontend, external clients  

**导入规则：** 可导入所有 backtest 和 strategies 模块。不得被 backtest 导入。

---

### Frontend 子系统
**所有者：** `web/frontend/`  
**职责：** Vue 3 用户界面  

**公共 API：**
- Vue components
- Vite build artifacts

**消费者：** Web backend (serves static files)  

**导入规则：** 独立（JavaScript），通过 HTTP API 与后端交互。

---

### Tooling 子系统
**所有者：** `tools/`  
**职责：** 开发工具，验证门禁  

**公共 API：**
- CLI scripts (`verify_changed.py`, `llm_authoring_gate.py`, etc.)

**消费者：** Developers, CI  

**导入规则：** 可导入所有模块用于验证。不得被产品代码导入。

---

## 导入边界强制执行

边界由以下测试：
```powershell
python tools/test_import_boundaries.py
```

详细规则见 `docs/architecture/IMPORT_RULES.md`（即将创建）。

---

## 主要边界规则

### 严格边界

- **Strategies → Backtest：** 策略代码不得导入 backtest 内部模块
- **Backtest → Web：** Backtest 模块不得导入 web
- **Config → All：** Config 是 base layer，无依赖

### 允许的依赖

- **Engines → Allocation, Broker, Panel Native, Metrics：** ✓
- **Web → Backtest, Strategies：** ✓
- **Tools → All：** ✓（仅用于验证）

### 禁止的依赖

- **Strategies → Backtest internals：** ✗
- **Backtest → Web：** ✗
- **Allocation → Engines：** ✗（循环依赖）

---

## 所有权变更

所有权变更需要：

1. **更新本文档**
2. **更新 `docs/architecture/CURRENT_ARCHITECTURE.md`**
3. **审查并更新导入边界**
4. **获得前后所有者批准**
5. **在团队会议中宣布**

---

## 跨模块协作

### 接口合同

模块间通过明确接口交互：
- **Protocols（Python typing）**
- **Abstract base classes**
- **Documented return types**

### 示例

```python
# backtest/engines/base.py
class EngineBase(ABC):
    @abstractmethod
    def run(self, strategy: Strategy, period: str) -> BacktestResult:
        """运行回测"""
        pass

# strategies/base.py
class Strategy(ABC):
    @abstractmethod
    def compute_signals(self, panel: pd.DataFrame, ctx: Context) -> SignalBatch:
        """计算信号"""
        pass
```

---

## 职责边界

### Engine 负责
- 执行策略逻辑
- 管理回测生命周期
- 调用 portfolio allocator

### Engine 不负责
- Portfolio 构建细节（由 Allocation 处理）
- 订单执行细节（由 Broker 处理）
- 数据加载（由 Panel Native 处理）

### Strategy 负责
- 信号生成逻辑
- 特征计算

### Strategy 不负责
- Portfolio 构建
- 订单执行
- 风控（由 Engine 处理）
- TopN 选择（由 Framework 处理）

---

## 测试所有权

每个子系统所有者负责：
- **单元测试：** `tests/test_<module>_unit.py`
- **集成测试：** `tests/test_<module>_integration.py`
- **文档：** 模块内 README 和 API 文档

---

## 相关文档

- **当前架构：** `docs/architecture/CURRENT_ARCHITECTURE.md`
- **导入规则：** `docs/architecture/IMPORT_RULES.md`（即将创建）
- **测试指南：** `docs/TESTING.md`
- **模块清单：** `config/module_inventory.json`
