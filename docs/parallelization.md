# 多核并行化文档

## 概述

本项目实现了基于 joblib 的多核并行化支持，主要用于加速多策略批量回测。并行化设计遵循以下原则：

1. **向后兼容**：`n_jobs=1` 时保持原有顺序执行逻辑，用于调试
2. **线程安全**：所有并行操作使用只读数据，避免共享状态竞争
3. **保守启用**：只在明确独立的任务上启用并行化

## 配置

### 全局配置

在 `config/config.ini` 的 `[performance]` section 中配置：

```ini
[performance]
n_jobs = 1  # 并行任务数，1=顺序执行，>1=并行执行，-1=使用所有核心
```

或通过环境变量：

```bash
export N_JOBS=24  # 使用 24 个核心
```

### 命令行覆盖

多数工具支持 `--n-jobs` 参数：

```bash
# 使用 24 核并行
python tools/multi_strategy_backtest.py --n-jobs 24

# 顺序执行（调试模式）
python tools/multi_strategy_backtest.py --n-jobs 1

# 使用所有可用核心
python tools/multi_strategy_backtest.py --n-jobs -1
```

## 已并行化的模块

### 1. tools/multi_strategy_backtest.py

**并行化范围**：策略级并行

- 每个策略作为独立子进程回测
- 策略间完全独立，无共享状态
- 适合大批量策略回测

**使用示例**：

```bash
# 24 核并行回测 generated 目录下所有策略
python tools/multi_strategy_backtest.py --n-jobs 24

# 并行回测指定策略
python tools/multi_strategy_backtest.py --n-jobs 24 strategy_a strategy_b strategy_c
```

**性能考虑**：

- 每个策略回测时间较长（>30秒）时效果最佳
- 短策略（<10秒）可能因进程创建开销而收益有限
- 建议根据策略复杂度和数量调整 `n_jobs`

### 2. backtest/engine_batch.py

**当前状态**：大 panel 可启用股票分区并行

- 只并行特征和 raw signal 计算；组合分配、broker、现金、持仓、风险和净值仍按交易日顺序执行
- worker 保留每只股票的完整历史，主进程按原始连续行位回填 `ColumnStore`
- 阈值：panel 行数超过 100,000 时才考虑分区（可通过 `parallel_partition_threshold` 配置）

**并行化范围**：股票分区级特征并行

- 将 stock-major panel 按股票边界划分为多个连续分区
- 每个分区包含所分配股票的全部可用日期；worker 只执行 `compute_features()`，
  任何 `compute_signals()` 都在主进程的完整 panel 上执行
- 分区结果按原始行位合并，不重新排序、不拼接一个新的行情 panel

策略必须声明 `feature_scope = "stock"`（默认值）并遵守 stock-local 合同：
`shift`、`rolling`、`pct_change` 等操作只能在股票边界内进行，不能读取其他股票或依赖跨股票状态。
若策略的特征本身依赖横截面，应声明 `feature_scope = "cross_section"`，系统会回退顺序执行。
声明的 `market_features`/`cross_section_transforms` 不会被分区截断：特征分区结果先合并，
再在完整 panel 上执行市场聚合、排名、横截面变换和信号阶段。即使策略未声明高级横截面能力，
信号 hook 也不会收到单股票分区，避免未声明的横截面信号逻辑被静默改变。

**安全限制**：

- `feature_scope != "stock"` 的策略自动回退顺序执行并记录日志。
- `market_features` 和 `cross_section_transforms` 允许股票特征分区，但其全局阶段和
  `compute_signals()` 只在完整 panel 上执行；不能把这类阶段直接放进 worker。
- broker、组合分配、现金、持仓、风险和净值投影始终按交易日顺序在主进程执行。
- worker descriptor cache 同时绑定源码 SHA-256 和本次 panel 执行 token；复用 loky worker
  不会复用上一轮回测的策略实例。

**配置参数**：

```ini
[performance]
# Panel 分区并行阈值（行数）
parallel_partition_threshold = 100000
# Panel 最大分区数
parallel_partition_max = 32
```

**使用示例**：

```bash
# 使用 8 核并行处理大 panel（先与 n_jobs=1 对比结果）
export N_JOBS=8
python main.py

# 调整分区阈值（仅对行数超过 200000 的 panel 启用并行）
export PARALLEL_PARTITION_THRESHOLD=200000
export N_JOBS=8
export STRATEGY_MODULE=strategy_library.generated.my_strategy
python main.py
```

**性能考虑**：

- 最适合行数 > 100,000 且股票数足够多的 panel（例如全市场 5000+ 股票 × 250+ 交易日）
- 分区数约等于 `n_jobs`，并受 `parallel_partition_max` 和股票数限制
- 每个分区至少包含一个完整股票序列（不会在股票中间切分）
- `n_jobs=-1` 会使用可用 CPU，但实际 worker 数不会超过分区数；Windows/内存受限机器建议先从 2 或 4 开始，
  通过实测和内存监控逐步增加

**内存保护**：

- Windows 的 `loky` worker 需要序列化各自的 pandas 分区，滚动计算还会产生临时数组；因此 worker 数不等于可安全使用的核心数。
- 运行时会根据实际 panel `memory_usage(deep=True)`、股票/分区数和可用内存估算父进程与 worker
  的拷贝预算；不足时自动降到可用 worker 数，无法安全启动 2 个 worker 时直接顺序执行。
- 并行阶段只有明确的 `MemoryError`/allocator failure 才会清理 worker 并按相同股票分区顺序重试；
  普通策略异常、native 崩溃和 broken/terminated pool 会继续失败，不会被伪装成串行成功。
- 外层多策略并行时，子进程会自动将 `N_JOBS=1`，避免策略级与 panel 级并行叠加造成内存爆炸。

## 不并行化的模块

以下模块因**状态依赖**或**顺序敏感**而保持顺序执行：

### backtest/allocation/allocator.py

**原因**：状态机依赖

- `AllocationState` 跨交易日累积持仓、资金状态
- 交易日 T 的决策依赖 T-1 的状态
- 强制顺序执行

### backtest/broker/entry_execution.py

**原因**：共享 broker 状态

- `SimpleBroker` 维护全局持仓和资金账户
- 订单执行顺序影响成交结果（资金不足时）
- 同一交易日内的多个订单存在优先级和资金竞争
- 强制顺序执行

## 核心工具模块

### core/parallel.py

提供并行化的统一工具接口。

**主要函数**：

```python
from core.parallel import parallel_apply, get_effective_n_jobs

# 并行应用函数到多个项目
results = parallel_apply(
    func=my_function,
    items=["item1", "item2", "item3"],
    n_jobs=24,
    desc="Processing items",
    backend="loky",  # 推荐：隔离进程，适合 CPU 密集
)

# 解析 n_jobs 参数
n_jobs = get_effective_n_jobs(n_jobs=None, default=1)  # None -> 1
n_jobs = get_effective_n_jobs(n_jobs=-1, default=1)    # -1 -> cpu_count()
```

**参数说明**：

- `func`: 要并行执行的函数（必须可 pickle）
- `items`: 输入项目列表
- `n_jobs`: 并行任务数（1=顺序，-1=所有核心）；0 和小于 -1 的值会被拒绝
- `desc`: 进度条描述（需要安装 tqdm）
- `backend`: joblib 后端
  - `loky`（默认）：隔离进程，适合 CPU 密集
  - `threading`：线程池，适合共享大数组（GIL 限制）
  - `multiprocessing`：标准多进程
- `verbose`: joblib 详细程度（0-50，0=静默）

## 使用指南

### 何时使用并行化

✅ **适合并行化**：

- 独立任务：多个策略、多个股票、多个参数组合
- CPU 密集：特征计算、信号生成、指标计算
- 任务时长 > 10 秒：进程创建开销可忽略
- 只读数据：输入数据不被修改

❌ **不适合并行化**：

- 状态依赖：累积状态、时序依赖
- 共享写入：修改共享数据结构
- 顺序敏感：结果依赖执行顺序
- 轻量任务：任务时长 < 1 秒，开销占比高

### 调试建议

1. **先用 n_jobs=1 验证正确性**

   ```bash
   python tools/multi_strategy_backtest.py --n-jobs 1 test_strategy
   ```

2. **小规模测试并行性能**

   ```bash
   # 先用 4 核测试
   python tools/multi_strategy_backtest.py --n-jobs 4 test_strategy
   ```

3. **逐步扩展到目标核数**

   ```bash
   python tools/multi_strategy_backtest.py --n-jobs 24
   ```

### 性能优化提示

1. **任务粒度**：

   - 过细：进程开销大于并行收益
   - 过粗：负载不均衡，部分核心空闲
   - 推荐：单任务 10-60 秒

2. **内存管理**：

   - 避免每个进程加载独立的大数据集
   - 使用共享内存或预加载到父进程
   - 监控内存使用：`n_jobs * 单进程内存 < 系统内存`

3. **I/O 瓶颈**：

   - 减少每个任务的文件读写
   - 使用内存缓存或 Parquet 预加载
   - 避免并发写入同一文件

## 依赖

- **joblib** (>= 1.3.0)：必需，提供并行执行后端
- **tqdm** (>= 4.64.0)：可选，提供进度条

安装：

```bash
pip install joblib tqdm
```

## 测试

验证并行化功能：

```bash
# 验证配置加载
python -c "from config import get_config; print(get_config().performance.n_jobs)"

# 验证工具模块
python -c "from core.parallel import parallel_apply; print(parallel_apply(lambda x: x*2, [1,2,3], n_jobs=2))"

# 实际回测测试
python tools/multi_strategy_backtest.py --n-jobs 2 --dir strategy_library/builtin
```

## 注意事项

1. **Windows 特殊性**：

   - joblib 的 `loky` 后端在 Windows 上需要 `if __name__ == "__main__"` 保护
   - 本项目的脚本已正确设置，直接使用即可

2. **GIL 限制**：

   - Python 的 GIL 限制单进程多线程的 CPU 并行
   - 使用 `backend="loky"` 绕过 GIL，实现真正并行

3. **进程隔离**：

   - 每个子进程独立，无法直接修改父进程状态
   - 结果通过序列化（pickle）传递
   - 确保返回值可序列化

4. **异常处理**：
   - 子进程异常会被捕获并在主进程抛出
   - 使用 `try/except` 包装单个任务以避免整体失败

## 未来路线图

1. **Phase 1（已完成）**：

   - ✅ 核心并行工具模块 `core/parallel.py`
   - ✅ 配置系统支持 `n_jobs`
   - ✅ `multi_strategy_backtest.py` 策略级并行

2. **Phase 2（已完成）**：

   - ✅ `engine_batch.py` stock-local panel 分区并行
   - ✅ 按原始行位合并 ColumnStore 和 raw signals
   - ✅ 顺序/并行等价性与确定性回归

3. **Phase 3（待评估）**：
   - ⏳ 因子计算并行化
   - ⏳ 指标评估并行化
   - ⏳ 横截面策略的 warm-up 分区协议
   - ⏳ 共享内存/内存映射以降低大 panel 的序列化成本

## 参考资料

- [joblib 官方文档](https://joblib.readthedocs.io/)
- [Python 多进程最佳实践](https://docs.python.org/3/library/multiprocessing.html)
- `AGENTS.md`：确定性要求（所有并行实现必须遵守排序规则）
