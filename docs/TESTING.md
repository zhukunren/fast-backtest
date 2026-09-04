# 测试指南

## 测试组织

```
tests/
├── test_<module>_unit.py         # 单元测试（隔离，模拟依赖）
├── test_<module>_integration.py  # 集成测试（真实依赖）
├── test_e2e_*.py                 # 端到端测试（完整系统）
└── fixtures/                     # 测试数据和 fixtures
```

---

## 测试类别

### 单元测试

**目的：** 隔离测试单个函数/类

**特征：**
- 快速（< 1 秒/测试）
- 无 I/O（磁盘、网络）
- 模拟依赖
- 高覆盖边缘情况

**示例：**
```python
def test_segment_allocation_normalized():
    segment = Segment(weights={'A': 0.6, 'B': 0.4})
    assert sum(segment.weights.values()) == pytest.approx(1.0)

def test_signal_validation_rejects_missing_columns():
    with pytest.raises(ValidationError):
        validate_signals(pd.DataFrame())  # 缺少必需列
```

---

### 集成测试

**目的：** 测试模块交互与真实依赖

**特征：**
- 中等速度（< 10 秒/测试）
- 真实 I/O（文件系统、数据库）
- 最少模拟
- 测试集成点

**示例：**
```python
def test_backtest_with_real_panel():
    engine = get_engine('panel_native')
    result = engine.run(
        strategy='simple_momentum', 
        period='2024-01-01:2024-12-31'
    )
    assert result.total_trades > 0
    assert result.final_nav > 0

def test_strategy_loading_from_disk():
    strategy = load_strategy('strategy_library/validated/codex_2024_now_ret400_win55_2x2.py')
    assert strategy.execution_mode == 'panel'
    assert hasattr(strategy, 'compute_signals')
```

---

### 端到端测试

**目的：** 从用户角度测试完整工作流

**特征：**
- 慢速（> 10 秒/测试）
- 完整系统栈
- 真实场景
- 回归冒烟测试

**示例：**
```python
def test_e2e_smoke_single_mode():
    """测试完整 CLI 工作流：策略加载 → 回测 → 报告生成"""
    result = subprocess.run([
        'python', '-m', 'backtest.cli',
        '--strategy', 'test_strategy',
        '--period', '2024-01-01:2024-01-31'
    ], capture_output=True)
    
    assert result.returncode == 0
    assert Path('output/backtests/test_strategy/summary.json').exists()

def test_e2e_web_backtest_flow():
    """测试 Web 完整流程：启动服务 → API 调用 → 结果返回"""
    # 启动 Flask 测试客户端
    client = app.test_client()
    
    # 1. 获取策略列表
    resp = client.get('/api/strategies')
    assert resp.status_code == 200
    strategies = resp.json['strategies']
    assert len(strategies) > 0
    
    # 2. 运行回测
    resp = client.post('/api/backtest/run', json={
        'strategy': strategies[0]['name'],
        'period': '2024-01-01:2024-01-31'
    })
    assert resp.status_code == 200
    backtest_id = resp.json['backtest_id']
    
    # 3. 获取结果
    resp = client.get(f'/api/backtest/results/{backtest_id}')
    assert resp.status_code == 200
    assert 'total_return' in resp.json
```

---

## 编写测试

### 1. 选择测试类别

根据测试内容（单元、集成、e2e）。

### 2. 清晰命名

格式：`test_<function>_<scenario>_<expected>`

**示例：**
- `test_allocate_weights_sum_to_one()`
- `test_backtest_invalid_period_raises_error()`
- `test_strategy_generation_creates_valid_code()`

### 3. Arrange-Act-Assert 模式

```python
def test_example():
    # Arrange: 设置测试数据
    strategy = SimpleStrategy(params={'lookback': 20})
    panel = load_test_panel()
    
    # Act: 执行被测代码
    result = strategy.compute_signals(panel, Context())
    
    # Assert: 验证预期结果
    assert result.buy_cond.shape == (100,)
    assert result.buy_cond.sum() > 0  # 至少有一些买入信号
    assert not result.buy_cond.isna().any()  # 无 NaN
```

### 4. 使用 Fixtures 进行通用设置

```python
import pytest

@pytest.fixture
def sample_panel():
    """加载示例 panel 数据"""
    return pd.read_parquet('tests/fixtures/sample_panel_2024.parquet')

@pytest.fixture
def test_strategy():
    """创建测试策略实例"""
    return SimpleStrategy(params={'lookback': 20, 'top_n': 10})

def test_with_fixtures(sample_panel, test_strategy):
    result = test_strategy.compute_signals(sample_panel, Context())
    assert result is not None
```

### 5. 参数化测试

```python
@pytest.mark.parametrize('lookback,expected_signals', [
    (5, 50),   # 短周期 → 更多信号
    (20, 30),  # 中周期 → 中等信号
    (60, 10),  # 长周期 → 更少信号
])
def test_lookback_affects_signal_count(lookback, expected_signals):
    strategy = SimpleStrategy(params={'lookback': lookback})
    result = strategy.compute_signals(sample_panel, Context())
    assert result.buy_cond.sum() == pytest.approx(expected_signals, rel=0.2)
```

---

## 覆盖率要求

### 目标覆盖率

**总体目标：** 80%

**分模块目标：**
- 核心逻辑（backtest/engines/, backtest/allocation/）：90%+
- 策略代码：80%+
- Web API：80%+
- 工具/脚本：尽力而为（通过集成测试验证）

### 豁免

- `__init__.py` 文件
- 类型存根
- 标记为待删除的废弃代码

### 检查覆盖率

```powershell
# 运行测试并生成覆盖率报告
pytest --cov=backtest --cov=strategies --cov=web --cov-report=html

# 查看报告
start htmlcov/index.html
```

---

## 运行测试

### 所有测试

```powershell
pytest
```

### 特定类别

```powershell
pytest tests/test_*_unit.py        # 仅单元测试
pytest tests/test_*_integration.py # 仅集成测试
pytest tests/test_e2e_*.py         # 仅 E2E 测试
```

### 单个测试

```powershell
pytest tests/test_allocation_unit.py::test_segment_allocation_normalized
```

### 带详细输出

```powershell
pytest -v -s
```

- `-v` 详细模式
- `-s` 显示 print 输出

### 带覆盖率

```powershell
pytest --cov=backtest --cov-report=html
```

### 快速失败

```powershell
pytest -x  # 第一个失败时停止
```

### 仅运行失败的测试

```powershell
pytest --lf  # last failed
```

---

## 测试最佳实践

### 1. 独立性

每个测试应独立运行，不依赖其他测试：
```python
# 错误：依赖全局状态
global_state = None

def test_create():
    global global_state
    global_state = create_something()

def test_use():  # 依赖 test_create
    result = use_something(global_state)
    assert result is not None

# 正确：每个测试独立
@pytest.fixture
def state():
    return create_something()

def test_create(state):
    assert state is not None

def test_use(state):
    result = use_something(state)
    assert result is not None
```

### 2. 确定性

测试应该是确定性的，不依赖随机性或时间：
```python
# 错误：依赖当前时间
def test_expiration():
    token = create_token(expires_in=60)
    time.sleep(61)
    assert token.is_expired()  # 不稳定

# 正确：显式控制时间
def test_expiration():
    now = datetime(2024, 1, 1, 12, 0, 0)
    token = create_token(created_at=now, expires_in=60)
    later = now + timedelta(seconds=61)
    assert token.is_expired_at(later)
```

### 3. 最小化 fixtures

只创建测试所需的数据：
```python
# 错误：创建完整 panel（慢）
@pytest.fixture
def full_panel():
    return load_panel('2020-01-01', '2024-12-31')  # 5 年数据

def test_signal_logic(full_panel):
    # 只需要几行数据
    ...

# 正确：最小 fixture
@pytest.fixture
def minimal_panel():
    return pd.DataFrame({
        'trade_date': ['2024-01-01', '2024-01-02'],
        'stock_code': ['000001', '000001'],
        'close': [10.0, 10.5]
    })
```

### 4. 清晰的断言消息

```python
# 基本
assert result > 0

# 更好
assert result > 0, f"Expected positive result, got {result}"

# 最好（使用 pytest 的内置消息）
assert result > 0  # pytest 会自动显示 result 的值
```

---

## CI 测试

完整测试套件在 PR 时由 `.github/workflows/full-ci.yml` 自动运行。

**包括：**
- 所有测试类别
- 覆盖率强制执行（80% 阈值）
- 类型检查（mypy）
- Linting（ruff）
- 性能回归检测

**失败处理：**
- CI 失败会阻止合并
- 查看 GitHub Actions 日志了解详情
- 本地修复后重新推送

---

## 模拟（Mocking）

### 何时模拟

- 外部 API 调用
- 文件系统操作（单元测试）
- 数据库查询（单元测试）
- 时间依赖

### 使用 pytest-mock

```python
def test_api_call_with_mock(mocker):
    # 模拟外部 API
    mock_response = {'data': [1, 2, 3]}
    mocker.patch('requests.get', return_value=mock_response)
    
    result = fetch_data_from_api()
    assert result == mock_response

def test_file_read_with_mock(mocker):
    # 模拟文件读取
    mock_data = "stock_code,close\n000001,10.0"
    mocker.patch('builtins.open', mocker.mock_open(read_data=mock_data))
    
    df = load_stock_data('test.csv')
    assert df.shape[0] == 1
```

---

## 测试数据管理

### Fixtures 位置

```
tests/fixtures/
├── sample_panel_2024.parquet      # 示例 panel 数据
├── test_strategy.py               # 测试策略
└── expected_results/              # 预期结果快照
    └── momentum_strategy.json
```

### 生成测试数据

```python
# tests/conftest.py
import pytest

@pytest.fixture(scope='session')
def sample_panel():
    """生成或加载示例 panel 数据"""
    fixture_path = Path('tests/fixtures/sample_panel_2024.parquet')
    if fixture_path.exists():
        return pd.read_parquet(fixture_path)
    
    # 生成合成数据
    df = generate_synthetic_panel(
        stocks=['000001', '000002', '000003'],
        start='2024-01-01',
        end='2024-01-31'
    )
    df.to_parquet(fixture_path)
    return df
```

---

## 故障排查

见 `docs/TROUBLESHOOTING.md` 了解常见测试失败。

**快速诊断：**
```powershell
# 详细输出
pytest -v -s tests/test_failing.py

# 显示 locals
pytest -l tests/test_failing.py

# 进入调试器
pytest --pdb tests/test_failing.py
```

---

## 相关文档

- **验证指南：** `docs/guides/VERIFICATION_GUIDE.md`
- **贡献指南：** `CONTRIBUTING.md`
- **故障排查：** `docs/TROUBLESHOOTING.md`
- **CI 工作流：** `.github/workflows/full-ci.yml`
