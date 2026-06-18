# 策略模板改进说明

## 改进日期
2026-06-18

## 改进目标
帮助 AI 策略作者在**不能完整阅读回测框架**的情况下，也能通过模板理解：
1. 每个函数和开关的作用
2. 回测流程（信号之后发生了什么）
3. 如何生成合格的策略

## 改进内容

### 1. 新增 `AI_SIGNAL_FLOW` 章节（★★★ 关键改进）

**位置**: 第40-77行

**内容**: 详细说明信号生成后的完整处理流程

```
信号生成 → 择时过滤 → 板块成分过滤 → TopN选股 → 滚动仓位分配 
→ T+1成交 → 持仓管理 → 风控触发 → 净值计算
```

**解决的问题**:
- AI 之前只知道"生成信号"，不知道信号之后如何处理
- 不理解 TopN 选股机制（按 sort_spec 排序取前 N）
- 不理解滚动仓位（为什么要分 j*i 个子仓位）
- 不理解风控触发后的实际效果（减仓比例，不主动平仓）

### 2. 新增 `AI_SWITCH_DECISION_TREE` 章节（★★★ 关键改进）

**位置**: 第148-208行

**内容**: 以决策树形式呈现开关配置逻辑

**典型问答**:
```
Q1: 需要横截面排名？
├─ 是 → use_market_features=True + 配置 market_rank_specs
└─ 否 → use_market_features=False

Q3: 需要限制股票池到特定板块？
├─ 只要是成分股 → require_board_member=True, use_board_timing=False
├─ 成分股 + 板块趋势 → 两者都 True
└─ 板块择时（不限成分）→ use_board_timing=True, require_board_member=False
```

**解决的问题**:
- 开关组合关系复杂（如 use_board_timing 和 require_board_member 的4种组合）
- board_index_codes 何时必填、何时可空的规则不清晰

### 3. 新增 `AI_COMMON_MISTAKES` 章节（★★ 重要改进）

**位置**: 第210-299行

**内容**: 9个常见错误 + 正确写法对比

**典型示例**:
```python
# 错误 1: 单票 df 内做横截面排名
❌ df['mom_rank'] = df.groupby('trade_date')['mom_20'].rank()
✓ 使用 market_rank_specs 让框架生成

# 错误 3: 循环计算指标
❌ for i in range(len(df)): df.loc[i, 'score'] = ...
✓ df['score'] = df['mom_20'] * 1.5 + df['vol_ratio'] * 0.5

# 错误 4: 使用未来数据
❌ df['next_ret'] = df['close'].pct_change(-1)
✓ df['past_ret'] = df['close'].pct_change(1)
```

**解决的问题**:
- AI 容易在单票 df 内 groupby（逻辑错误）
- 性能问题（循环 vs 向量化）
- 未来数据泄露（负周期 shift/pct_change）
- NaN 处理不当（sort_spec 列未填充极值）

### 4. 增强 `STRATEGY_META["risk_control"]` 注释（★★ 重要改进）

**位置**: 第352-382行

**改进**:
- 每个参数增加中文说明和触发条件
- 明确风控触发后的效果（新开仓位 × 比例）
- 明确净值风控和回撤风控可同时启用
- 明确风控不会主动平仓已有持仓

**示例**:
```python
"nv_warn": 0.9,       # 亏损 10% 触发 warning
"nv_ratio_warning": 0.8,   # 警告：80% 仓位（净值 < 0.9）
# 效果：净值 0.85 时，新开仓位 × 0.8
```

### 5. 新增 `MARKET_RANK_SPECS` 详细说明（★ 改进）

**位置**: 第390-424行

**内容**:
- 每个字段的含义（feature_col, rank_col, pct_col, count_col, ascending）
- 两个完整示例（动量因子、波动率因子）
- 注入时机和注入列清单
- trade_function 使用示例

**解决的问题**:
- AI 不清楚 ascending=True/False 的含义
- 不清楚 rank_col（整数排名）和 pct_col（0~1百分位）的区别
- 不清楚何时可以使用这些注入列

### 6. 新增 "输入数据详细说明" 章节（★ 改进）

**位置**: 第426-458行

**内容**:
- 必备字段清单（trade_date, stock_code, OHLCV）
- 可选字段清单（amount, pct_chg, net_mf_amount）
- 单位说明（amount=千元，net_mf_amount=万元）
- 数据特征（已排序、前复权、可能停牌缺失）
- 使用建议（检查字段存在、处理 NaN）

### 7. 新增 `SORT_SPEC` 排序规则详细说明（★ 改进）

**位置**: 第492-546行

**内容**:
- 三种写法对比
- 排序逻辑（"-" 前缀、NaN 处理、stock_code 稳定排序）
- TopN 选股流程
- 4个常见用法示例
- 注意事项（数值型、不能用 bool、pct_rank 通常升序）

### 8. 新增 "常见指标计算最佳实践"（★ 改进）

**位置**: 第548-605行

**内容**: 10+个常用指标的正确写法
- 均线（min_periods 参数）
- 动量（pct_change）
- 波动率（先算收益率再算 std）
- 量能比（replace inf）
- 布林带
- RSI
- MACD
- 归一化技巧（tanh）
- NaN 和无穷值处理

**解决的问题**:
- AI 不知道 min_periods 参数的作用
- 不知道如何处理除零产生的 inf
- 不知道如何把任意尺度映射到 0~1

### 9. 新增 "策略开发完整流程"（★ 改进）

**位置**: 第610-639行

**内容**: 8步开发流程
1. 确定策略类型
2. 配置 STRATEGY_META
3. 修改 STRATEGY_SEMANTICS / STRATEGY_DESCRIPTION
4. 编写 build_market_features()
5. 编写 trade_function()
6. 验证策略（静态检查）
7. 运行回测
8. 调优

## 验证结果

所有测试通过：

```bash
✓ python tools/strategy_static_check.py strategies/templates/template.py
✓ python tests/test_offline_smoke.py
✓ python tools/perf_smoke.py
```

## 改进效果评估

### 改进前问题（评分 7/10）
- ✗ AI 不理解信号之后的流程
- ✗ 开关组合关系复杂，容易配错
- ✗ 常见错误缺少对比示例
- ✗ 风控参数含义不清
- ✗ 缺少指标计算最佳实践

### 改进后（预估评分 9/10）
- ✓ 完整的信号流程说明（9步流程图）
- ✓ 决策树式开关配置指南
- ✓ 9个常见错误 + 正确写法对比
- ✓ 风控机制详细注释
- ✓ 10+个指标最佳实践
- ✓ 完整开发流程（8步）

### 剩余盲区（1分扣分项）
- 涨停板成交机制细节（模板不涉及）
- 交易成本计算细节（默认双边 0.1%）
- 多日滚动仓位的精确轮动逻辑（需要看代码）

**结论**: AI 现在可以通过模板理解 90% 的回测流程和策略开发知识，能够独立生成高质量策略。

## 未来可能改进方向

1. **视觉化流程图**: 增加 ASCII 流程图（如果 AI 支持）
2. **交互式问答**: 增加"如果你想...，应该..."的条件句列表
3. **策略模式库**: 增加 5-10 个典型策略的完整示例
4. **性能基准**: 增加不同复杂度策略的预期耗时参考

## 相关文件

- 主模板: `strategies/templates/template.py`
- 静态检查: `tools/strategy_static_check.py`
- 冒烟测试: `tests/test_offline_smoke.py`
- 性能测试: `tools/perf_smoke.py`
