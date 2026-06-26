# A股回测框架交易规则合规性审查报告

**审查日期**: 2026-06-15  
**审查范围**: 急速回测系统 V1 引擎  
**审查目标**: 验证回测框架是否符合A股实际交易规则，识别不合理之处和潜在bug

---

## 一、核心交易规则审查

### 1.1 T+1 交易制度 ✅ **合规**

**实现位置**: `backtest/trade_state_machine.py`, `backtest/execution_semantics.py`

**审查结果**:
- ✅ 状态机正确实现了T+1限制：买入当日不能卖出
- ✅ `exec_shift_t1 = 1` (config.ini:61) 启用T+1顺延逻辑
- ✅ 当买入次日出现卖出信号时，自动顺延到第三日执行（`trade_state_machine.py:223-228`）
- ✅ 阻止同一位置重复买入信号（`blocked_buy_pos` 机制，`trade_state_machine.py:202-206`）

**代码证据**:
```python
# trade_state_machine.py:223-228
if shift_t1_sell and i == buy_pos + 1:
    shift_pos = i + 1
    if shift_pos < n:
        sell_trade[shift_pos] = True
        blocked_buy_pos = shift_pos
        shift_cnt += 1
```

**潜在改进**: 
- shift_fail统计记录了顺延失败（数据末尾无法顺延）的次数，但这种情况下默认当日平仓，实际A股无法当日平仓。建议增加告警或强制持仓到末日。

---

### 1.2 涨跌停板限制 ⚠️ **基本合规，有改进空间**

**实现位置**: `trading/market_rules.py`, `backtest/constraints.py`

#### 涨停板买入限制 ✅
- ✅ 主板 9.8%: `LIMIT_UP_PCT_MAIN = 0.098` (constants.py:69)
- ✅ 创业板/科创板 19.8%: `LIMIT_UP_PCT_CYTECH = 0.198` (constants.py:70)
- ✅ 北交所 29.8%: `LIMIT_UP_PCT_BEIJING = 0.298` (constants.py:71)
- ✅ ST股票 4.9%: `LIMIT_UP_PCT_ST = 0.049` (constants.py:72)
- ✅ 代码前缀自动识别板块 (`market_rules.py:65-68`)
- ✅ ST标记识别：支持代码注册表 + 名称正则 (`market_rules.py:38-45`)

**买入涨停判定逻辑** (`constraints.py:70-111`):
```python
# 一字板判定：open == high == low == close
is_flat = (abs(o - h) <= FLOAT_TOLERANCE 
           and abs(h - l) <= FLOAT_TOLERANCE 
           and abs(l - c) <= FLOAT_TOLERANCE)
if is_flat and math.isfinite(prev_close) and prev_close > FLOAT_TOLERANCE:
    limit_up = prev_close * (1.0 + meta.get("limit_up_pct", 0.1))
    if close_price >= limit_up - FLOAT_TOLERANCE:
        return False, "limit_locked"
```

✅ **判定合理**: 只有一字板（无任何波动）才视为封死，有波动说明有成交机会。

#### 跌停板卖出限制 ❌ **存在严重遗漏**

**问题**: 
1. **买入检查有涨停判定，但卖出检查缺少跌停判定**
   - `constraints.py:70-111` 的 `is_limit_locked` 函数中，`side == "sell"` 分支有跌停判定（108-110行）
   - 但 `HardRuleConstraint.check_meta` 只检查买入涨停，**未检查卖出跌停** (212-214行)
   
2. **allocator.py 中只用于买入预检**
   - `allocator.py` 调用 `HardRuleConstraint.check_meta` 时只传了买入场景
   - 卖出时没有对应的跌停检查

**代码证据**:
```python
# constraints.py:211-214 - 只检查涨停，未检查跌停
if is_flat and math.isfinite(prev_close) and prev_close > FLOAT_TOLERANCE:
    limit_up = prev_close * (1.0 + meta.get("limit_up_pct", 0.1))
    if close_price >= limit_up - FLOAT_TOLERANCE:
        return False, "limit_locked"
# 没有对应的 limit_down 检查
```

**实际影响**: 
- **跌停日仍可卖出成交**，这违反A股规则
- 回测收益会高估（跌停封死日应该无法出货，但系统允许成交）

**修复建议**: 在 `HardRuleConstraint.check_meta` 中增加跌停判定：
```python
# 在 constraints.py:211 之后增加
if side == "sell":
    limit_down = prev_close * (1.0 - meta.get("limit_down_pct", 0.1))
    if close_price <= limit_down + FLOAT_TOLERANCE:
        return False, "limit_locked"
```

---

### 1.3 交易时间与成交价格 ✅ **合规**

**实现位置**: `backtest/execution_semantics.py`, `config/config.ini`

#### 默认执行语义 (config.ini:56-59):
```ini
exec_buy_timing = next_open      # 买入信号次日开盘价
exec_sell_timing = signal_close  # 卖出信号当日收盘价
exec_shift_t1 = 1                # T+1顺延
exec_allow_intraday = 0          # 禁止日内交易
```

✅ **符合A股特点**:
- A股无法盘中追涨，次日开盘成交是合理建模
- 卖出当日收盘可成交（假设尾盘挂单）
- 不允许日内买卖（T+0）

#### 支持的组合 (`execution_semantics.py:55-78`):
| buy_timing | sell_timing | 含义 | A股合规性 |
|------------|-------------|------|----------|
| next_open | signal_close | 次日开盘买，当日收盘卖 | ✅ 推荐（默认） |
| next_open | next_open | 次日开盘买，次日开盘卖 | ✅ 保守策略 |
| signal_close | signal_close | 当日收盘买卖 | ⚠️ 仅适用于集合竞价策略 |
| signal_close | next_open | 当日收盘买，次日开盘卖 | ⚠️ 不常见 |

**风险提示**: `signal_close` 买入需谨慎，A股收盘集合竞价时间短（14:57-15:00），实际成交难度大。

---

### 1.4 停牌与无量交易日 ✅ **合规**

**实现位置**: `backtest/constraints.py:29-60`

**检查逻辑**:
```python
def is_no_trade_day(open, high, low, close, volume):
    # 1. 价格缺失或非有限数 → 不可成交
    if any((not math.isfinite(p)) for p in prices_f): return True
    # 2. 任一价格为0 → 不可成交
    if any(abs(p) <= FLOAT_TOLERANCE for p in prices_f): return True
    # 3. 成交量为0或缺失 → 不可成交
    if volume is None or not math.isfinite(vol_f) or vol_f <= FLOAT_TOLERANCE:
        return True
```

✅ **判定合理**: 覆盖停牌、缺数据、无量等不可成交场景。

---

### 1.5 交易成本模型 ✅ **合规**

**实现位置**: `backtest/costs.py`, `config/config.ini`

#### 费率配置 (config.ini:89-102):
```ini
commission_rate = 0.0003        # 双边佣金 0.03%
min_commission = 5              # 最低佣金 5元
stamp_duty_rate = 0.0005        # 卖出印花税 0.05%
slippage_bps = 5                # 滑点 5个基点 (0.05%)
```

✅ **与A股实际费率对比**:
| 项目 | 系统配置 | A股实际范围 | 评估 |
|------|---------|------------|------|
| 佣金 | 0.03% | 0.02%-0.03% (券商差异) | ✅ 合理（偏保守） |
| 最低佣金 | 5元 | 5元 | ✅ 正确 |
| 印花税 | 0.05% | 0.05% (单边卖出) | ✅ 正确 |
| 滑点 | 0.05% | 取决于流动性 | ✅ 合理（中等假设） |

**成本计算逻辑** (`costs.py:81-105`):
```python
def calc_trade_costs(notional, side, ...):
    commission = 0.0
    if side == "buy" and include_buy_commission:
        commission = max(notional * rate, min_commission)
    elif side == "sell" and include_sell_commission:
        commission = max(notional * rate, min_commission)
    
    stamp_tax = 0.0
    if side == "sell" and stamp_duty_rate > 0:
        stamp_tax = notional * stamp_duty_rate
    
    return commission + stamp_tax
```

✅ **买入成本**: 佣金  
✅ **卖出成本**: 佣金 + 印花税  
✅ **最低佣金**: 正确应用于小额交易

---

## 二、资金与仓位管理审查

### 2.1 手数限制 (整百股) ✅ **合规**

**实现位置**: `config/config.ini:126`, `backtest/broker/engine.py:162-177`

```ini
lot_size = 100  # A股默认100股一手
```

```python
# broker/engine.py:162-164
lot = max(int(self.cfg.lot_size or 1), 1)
qty = (qty // lot) * lot
if qty <= 0: return None  # 不足一手，拒绝成交
```

✅ **正确实现**: 强制向下取整到100股倍数。

---

### 2.2 现金管理 ✅ **合规**

**实现位置**: `backtest/broker/engine.py`

#### Broker模式现金池 (engine.py:139-287):
```python
def buy(self, trade_date, stock_code, price, qty):
    # 1. 计算所需资金（名义金额 + 佣金）
    notional, commission, stamp_tax, total_cost = _buy_cost_breakdown(...)
    needed = notional + total_cost
    
    # 2. 资金不足处理
    if needed > self.cash:
        if not self.cfg.allow_partial_fill:
            return None  # 拒绝成交
        # 3. 允许部分成交：二分查找最大可买数量
        qty, ... = _max_affordable_buy_qty(
            cash=self.cash, qty_limit=qty, lot_size=lot, ...
        )
    
    # 4. 扣减现金
    self.cash -= needed
```

✅ **逻辑正确**: 
- 买入前检查现金充足性
- 支持部分成交（缩量）
- 使用二分查找优化（`engine.py:46-78`）

**卖出回款** (engine.py:288-372):
```python
def sell(self, trade_date, stock_code, price, qty):
    notional = qty * exec_price
    costs = commission + stamp_tax
    proceeds = notional - costs  # 回款 = 名义金额 - 成本
    self.cash += proceeds
```

✅ **正确扣除卖出成本**。

---

### 2.3 持仓限制 ⚠️ **有待完善**

**配置位置**: `config/config.ini:115-120`

```ini
max_positions = 0                # 0=不限制持仓数量
max_single_position_pct = 0.25   # 单只最大25%
max_gross_exposure = 1.0         # 总仓位100%
cash_buffer_pct = 0.05           # 现金缓冲5%
```

**问题**:
1. `max_positions = 0` 时不限制持仓数量
   - A股实际有单账户持仓上限（一般几百只）
   - 建议默认设为合理值（如50-100只）

2. `max_single_position_pct = 0.25` (25%)
   - ✅ 合理的风控参数
   - 但未在代码中强制执行检查（仅在portfolio_allocator.py中用于分配）

**修复建议**:
```python
# 在 broker/engine.py:buy() 中增加检查
if len(self.positions) >= cfg.max_positions > 0:
    if stock_code not in self.positions:
        return None  # 拒绝：已达持仓数量上限
```

---

### 2.4 融资融券 ❌ **不支持（符合预期）**

**审查结果**: 
- 系统不支持融资融券、配资、卖空
- 所有交易均为现金账户多头策略
- ✅ **符合大多数A股回测场景**（融资融券比例低）

**V2引擎支持**: 通过 `engine_v2/execution/margin.py` 和 `long_short_*.py` 支持保证金和多空，但主项目仅用V1。

---

## 三、TopN选股与槽位分配审查

### 3.1 涨停预检逻辑 ✅ **合规**

**实现位置**: `backtest/allocation/allocator.py`, `config/config.ini:82`

```ini
precheck_tradable_topn = 1  # TopN预检：跳过涨停/停牌
```

**逻辑** (`allocator.py:154-169`):
1. 策略输出 TopN 信号
2. **预检阶段**: 过滤涨停、停牌、无量的候选
3. **候补机制**: 按 `topn_candidate_factor` 倍数取候选池（config.ini:85）
4. **逐一尝试**: 依次检查可成交性，填满仓位

✅ **符合实盘逻辑**: 涨停买不进，需要候补。

**候补倍数配置** (config.ini:84-85):
```ini
topn_candidate_factor = 1.0  # 1.0=不候补, >1=取更多候选
```

⚠️ **建议**: 默认 1.0 可能导致涨停日无票可买，建议设为 1.5-2.0。

---

### 3.2 槽位分配顺序 ✅ **改进合理**

**实现位置**: `config/config.ini:140-143`

```ini
slot_assignment_mode = round_robin  # 轮转模式
```

**对比**:
| 模式 | 行为 | 收益分布 |
|------|------|---------|
| fixed | 固定顺序 df_1_1, df_1_2... | ❌ 集中在前排槽位 |
| round_robin | 轮转优先级 | ✅ 分散到各槽位 |

✅ **改进合理**: 避免固定槽位始终抢到排名靠前的票。

---

### 3.3 行业分散约束 ⚠️ **逻辑复杂，需谨慎使用**

**实现位置**: `config/config.ini:144-157`, `backtest/allocation/allocator.py`

```ini
enable_group_diversify = 0           # 默认关闭
diversify_group_by = industry        # 按行业分组
max_per_group_per_day = 10           # 每行业每天最多10只
group_cap_fallback = strict          # strict=宁可空仓, relax=优先满仓
```

**逻辑**:
1. 同日候选按 `industry` 列分组
2. 每组最多取 `max_per_group_per_day` 只
3. `strict` 模式：超限后拒绝，`relax` 模式：后续回补

⚠️ **风险**:
- `strict` + `max_per_group_per_day=1` 可能导致大量空仓（行业轮动时无票可选）
- 需要信号表有 `industry` 列（需要额外数据源）

**建议**: 
- 新用户关闭（`enable_group_diversify=0`）
- 进阶用户测试后再启用

---

## 四、数据质量与边界条件

### 4.1 交易日历完整性检查 ✅ **已实现**

**实现位置**: `config/config.ini:64-68`

```ini
check_trade_calendar = 1                         # 启用检查
trade_calendar_missing_warn_ratio = 0.05         # 缺失>5%告警
```

✅ **合理**: 防止行情数据缺失导致回测失真。

---

### 4.2 信号缺失容忍度 ✅ **已实现**

**实现位置**: `config/config.ini:86-87`

```ini
signal_read_fail_ratio = 0.0  # 0=严格模式，任何失败都中断
```

✅ **默认严格**: 保证回测数据完整性。

---

### 4.3 末日持仓处理 ⚠️ **需要明确**

**问题**: 回测结束日如果仍持仓，如何处理？

**当前行为** (推测自 `broker/engine.py`):
- `close_all()` 方法存在，会按最后收盘价平仓
- 但未在文档中明确说明

**建议**: 
- 在 `CLAUDE.md` 中明确：回测末日强制按收盘价清仓
- 或增加配置项 `force_close_on_end`

---

## 五、发现的BUG与严重问题汇总

### 🔴 严重问题

#### BUG-1: 卖出时未检查跌停板 ⚠️ **高优先级**
- **位置**: `backtest/constraints.py:156-241`
- **问题**: `HardRuleConstraint.check_meta` 只检查买入涨停，未检查卖出跌停
- **影响**: 跌停封死日仍可卖出，高估收益
- **修复**: 见 1.2 节修复建议

#### BUG-2: T+1顺延失败时默认当日平仓 ⚠️ **中优先级**
- **位置**: `backtest/trade_state_machine.py:237-245`
- **问题**: 数据末尾T+1顺延失败时，回退到当日卖出（违反T+1）
- **影响**: 边界情况下允许T+0交易
- **修复建议**:
```python
else:  # shift_pos >= n
    # 不应fallback到当日卖出，而是持仓到末日或告警
    logger.warning(f"T+1 shift failed at end: hold to last day")
    # 不设置 sell_trade[i] = True
```

---

### 🟡 改进建议

#### IMPROVE-1: 候补倍数默认值过低
- **位置**: `config/config.ini:85`
- **当前**: `topn_candidate_factor = 1.0`
- **建议**: 改为 `1.5` 或 `2.0`，减少涨停日空仓

#### IMPROVE-2: 持仓数量不限制
- **位置**: `config/config.ini:115`
- **当前**: `max_positions = 0` (不限制)
- **建议**: 默认值改为 `50` 或 `100`

#### IMPROVE-3: 缺少融券费率（即使不支持融券）
- **影响**: 如未来支持融券，需补充借券费率、融资利率等
- **优先级**: 低（当前不支持融券）

---

## 六、正面评价

### ✅ 设计亮点

1. **执行语义可配置**: 支持多种买卖时机组合，灵活性强
2. **T+1状态机健壮**: 使用JIT加速，逻辑清晰，有统计数据
3. **涨停预检 + 候补**: 符合实盘逻辑，避免不可成交信号
4. **成本模型完整**: 佣金、印花税、滑点、最低佣金均考虑
5. **现金管理严谨**: 二分查找部分成交，避免过度拟合
6. **板块识别自动化**: 代码前缀 + ST名称自动推断涨跌停幅
7. **槽位轮转**: 避免收益集中在固定槽位，改进合理

---

## 七、总结与建议

### 合规性总评: 🟢 **基本合规，有改进空间**

| 维度 | 评分 | 说明 |
|------|------|------|
| T+1制度 | ⭐⭐⭐⭐☆ | 4/5 - 主逻辑正确，边界情况需改进 |
| 涨跌停限制 | ⭐⭐⭐☆☆ | 3/5 - **买入涨停OK，卖出跌停缺失** |
| 交易成本 | ⭐⭐⭐⭐⭐ | 5/5 - 完整准确 |
| 停牌检测 | ⭐⭐⭐⭐⭐ | 5/5 - 覆盖全面 |
| 现金管理 | ⭐⭐⭐⭐⭐ | 5/5 - 严谨合理 |
| 整体合规性 | ⭐⭐⭐⭐☆ | 4/5 - 优秀，需修复跌停bug |

### 优先修复顺序

1. **立即修复**: BUG-1 卖出跌停检查
2. **近期改进**: BUG-2 T+1顺延失败处理
3. **建议优化**: IMPROVE-1 候补倍数, IMPROVE-2 持仓上限

### 测试建议

执行以下场景测试验证修复:
```powershell
# 1. 跌停日卖出测试（修复后应无法成交）
python tools/check_topn_slice.py --date 2024-03-15 --top 10

# 2. T+1边界测试
python tests/test_runtime_cache_boundaries.py -q

# 3. 涨停候补测试
python tools/hotpath_smoke.py
```

---

**审查人**: Claude Code (Opus 4.8)  
**报告版本**: 1.0  
**下次审查**: 修复BUG后重新验证
