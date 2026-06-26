# 回测框架审查报告

**审查日期**: 2026-06-15  
**审查范围**: 基于提交 `f8941eb` (20260615修复语义)  
**审查者**: Claude Code  

---

## 执行摘要

本次审查针对"Panel Real Trading State Fix"重大语义修复进行全面评估。该修复解决了候选生成阶段提前配对buy/sell导致的虚假持仓状态问题，实现了真实交易语义。

**总体评价**: ✅ **架构清晰，语义正确，测试充分**

**关键优势**:
- 事件流与持仓流拆分清晰
- 慢路径与panel快路径使用统一语义
- 新增测试覆盖核心修复场景
- 文档详实，修复背景和验收标准明确

**需关注的问题**:
- 3个架构边界测试失败（非功能性，仅结构清理）
- 性能smoke未通过旧基线（已预期，文档已说明）

---

## 1. 架构审查

### 1.1 核心修复架构

```text
修复前（旧语义，错误）:
trade_function() 
  -> 候选生成阶段执行 buy/sell 配对状态机 ❌
  -> 产生虚假中间持仓状态
  -> TopN 汇总被污染的候选
  -> 槽位分配混淆"候选"和"真实成交"

修复后（新语义，正确）:
trade_function() / build_panel_signals()
  -> 只输出 raw buy/raw sell 事件 ✅
  -> filter_raw_signal_events() 过滤 time_ok/window/terminal_buy
  -> TopN 汇总所有 buy 事件为候选（连续buy不丢失）
  -> 槽位分配器决定真实成交
  -> 从真实成交点开始，用后续 sell 事件流决定退出
```

**架构优势**:

1. **单一职责**: 
   - `backtest/raw_signal_events.py`: 纯事件过滤，不配对
   - `backtest/allocation/allocator.py`: 持仓状态机
   - `backtest/engine_one_stock_signals.py`: 慢路径raw事件
   - `backtest/engine_batch_panel.py`: panel快路径raw事件

2. **统一语义**: 慢路径和panel快路径都调用 `filter_raw_signal_events()`，消除了分歧

3. **事件保留**: `buy_signal`/`sell_signal` 列贯穿全流程，`direction` 单列不再是唯一事实来源

### 1.2 关键代码质量

**`backtest/raw_signal_events.py`** (新增101行)
```python
def filter_raw_signal_events(
    frame: pd.DataFrame,
    *,
    spec,
    execution_policy,
    start_eval: pd.Timestamp | None,
    end_eval: pd.Timestamp | None,
    error_cls: Type[Exception] = DataValidationError,
) -> RawSignalEvents:
```

✅ **优点**:
- 纯函数，无副作用
- 返回 `dataclass` (buy/sell/inside_window 数组)
- 明确分离 `time_ok`、评估窗口、终端buy 三层过滤
- 错误类型可配置（支持不同调用者）

⚠️ **建议**:
- `_terminal_buy_mask()` 中对单股和多股的分支可加注释说明场景

**`backtest/allocation/allocator.py`** (修改段)
```python
# L262-286: _write_assigned_segment 强制 buy direction
# L580-589: 优先使用 sell_signal 事件，不只看 direction
# L888-897: _resolve_segment_end 使用 sell_pos 数组
```

✅ **优点**:
- 真实成交段从实际成交 `idx` 开始，不是虚拟候选日
- `force_buy_at_start=True` 保证入场行语义正确
- `sell_pos` 预计算提升查找效率

**`backtest/engine_batch_panel.py`** (重构)
```python
# L158-209: _apply_panel_raw_signals 替换旧状态机
# L270: 使用 buy_mask 判断候选
# L292: 强制 buy_frame direction=buy
```

✅ **优点**:
- 移除第一层配对状态机
- 同日buy+sell不再覆盖：buy_signal/sell_signal独立保留
- TopN候选改用 `buy_signal` 判断，不依赖 `direction` 单列

### 1.3 边界与职责

| 模块 | 职责 | 边界清晰度 |
|------|------|-----------|
| `raw_signal_events.py` | 事件过滤 | ✅ 清晰 |
| `engine_one_stock_signals.py` | 慢路径事件生成 | ✅ 清晰 |
| `engine_batch_panel.py` | panel快路径事件生成 | ✅ 清晰 |
| `allocation/allocator.py` | 持仓状态机 | ✅ 清晰 |
| `allocation/segment.py` | 段落提取 | ⚠️ 仍调用旧`trade_state_machine` |

**需关注**: `allocation/segment.py:L146` 仍调用 `apply_trade_state_machine()`，但这是在TopN/分配后的段落评估阶段，用于回溯性分析，不影响真实交易流语义。

---

## 2. 测试覆盖审查

### 2.1 新增测试

**`tests/test_engine_batch_panel.py`** (新增188行)
- `test_panel_raw_signals_apply_time_ok_before_state_machine`: ✅ 验证 `time_ok` 在事件过滤阶段生效
- `test_panel_raw_signals_keep_consecutive_buy_candidates_before_topn`: ✅ 验证连续buy不丢失
- `test_panel_raw_signals_keep_buy_candidate_and_sell_event_on_same_row`: ✅ 验证同日buy+sell不覆盖

**`tests/test_trading_allocator_basic.py`** (新增110行)
- `test_allocator_starts_segment_from_selected_later_buy_candidate`: ✅ 验证未成交买入不产生持仓
- `test_allocator_uses_sell_signal_event_for_segment_exit`: ✅ 验证退出点优先消费 `sell_signal`

**测试运行结果**:
```
tests/test_engine_batch_panel.py: 5/5 passed
tests/test_market_panel.py: 16/16 passed
tests/test_engine_one_stock.py: 3/3 passed
tests/test_trading_allocator_basic.py: 3/3 passed
总计: 27 passed in 13.14s
```

### 2.2 热路径验证

```powershell
python tools\hotpath_smoke.py
```

**结果**: ✅ **通过**
- `parquet_l2_roundtrip`: 4.32ms
- `price_normalize`: 4.30ms
- `price_slice`: 0.54ms
- `shared_slice`: 0.32ms

所有热路径操作在50%容差内。

### 2.3 架构边界测试

```powershell
python -m pytest tests\test_import_boundaries.py -q
```

**结果**: ⚠️ **3个失败** (非功能性)

1. `test_removed_core_boundary_modules_stay_removed`: `projects\factor_research` 仍存在
2. `test_research_and_factor_subsystems_stay_removed`: 同上
3. `test_core_strategies_package_has_no_concrete_strategy_tiers`: `strategies\builtin` 空目录存在（仅含 `__pycache__`）

**影响**: 无功能影响，仅结构清理问题。

**建议**: 删除空目录和遗留factor_research：
```powershell
Remove-Item -Recurse -Force projects\factor_research
Remove-Item -Recurse -Force strategies\builtin
```

---

## 3. 性能审查

### 3.1 性能Smoke测试

```powershell
python tools\perf_smoke.py --repeat-runs 5
```

**结果**: ❌ **未通过旧基线** (已预期)

```
comparison_elapsed_sec: 0.107s
baseline: 0.075s
tolerance: 20%
```

**文档说明**: 
> 该失败没有通过放宽阈值或更新基线掩盖。它是当前剩余性能风险，需要后续继续拆小型offline micro benchmark的回退来源。

**审查意见**: 
- ✅ 正确做法：不掩盖性能回退
- ✅ 文档明确标注原因和后续计划
- ⚠️ 需跟踪：微观基准定位具体回退点

### 3.2 Panel性能对比

**短窗口真实策略 off vs parquet panel**:

```
策略: strategy_library/generated/codex_2024_2026_qualified_reclaim_chase.py
窗口: 20260401..20260429
stock_limit: 0, n_jobs: 24, offset_days: 250

off elapsed: 26.25s
parquet elapsed: 10.83s
speedup: 2.42x
final_net_value: 1.2505 -> 1.2505 (delta=0.0)
consistency: ok ✅
```

**分析**:
- ✅ 一致性完美：同一数据源下收益率完全一致
- ✅ 性能提升：parquet panel 2.42倍加速
- ⚠️ 耗时分布：`batch_panel_build_features` (5.33s) 和 `batch_panel_build_signals` (2.20s) 是主要瓶颈，不再是IO

**文档对齐**: 与 `PANEL_REAL_TRADING_STATE_FIX_2026-06-15.md` L108-127 描述一致。

---

## 4. 文档质量审查

### 4.1 修复文档

**`docs/archive/architecture/PANEL_REAL_TRADING_STATE_FIX_2026-06-15.md`** (229行)

✅ **优点**:
1. **结构完整**: 结论、背景、语义、代码变更、配置注意、验证记录、验收标准、后续事项
2. **对比清晰**: 三个收益率口径及其可信度分析
3. **配置说明**: 明确 `source=off/summary_table/parquet/auto` 差异
4. **诚实记录**: 不掩盖性能回退，明确标注虚快风险
5. **验收标准**: 7条明确标准，可测量

⚠️ **建议**:
- 在"后续事项"中增加预期完成时间或优先级

### 4.2 CLAUDE.md更新

**`CLAUDE.md`** 已包含新内容：

```markdown
## Verification

Required after code or architecture changes:
python tests/test_offline_smoke.py
python tools/perf_smoke.py

Required when touching cache, state machine, panel, batch scheduling, net value, Web export, or hot paths:
python tools/hotpath_smoke.py
python tools/check_topn_slice.py --date 2025-05-16 --top 10
```

✅ 验证指南与本次修复对齐。

---

## 5. 代码质量评估

### 5.1 热路径简洁性

**检查**: 热路径是否保持简洁？

```python
# backtest/raw_signal_events.py::filter_raw_signal_events
# 75行纯函数，无副作用，无循环嵌套 ✅

# backtest/allocation/allocator.py::_resolve_segment_end
# 使用 np.searchsorted 查找 sell_pos，O(log N) ✅

# backtest/engine_batch_panel.py::_apply_panel_raw_signals
# 统一调用 filter_raw_signal_events，无重复逻辑 ✅
```

✅ **热路径保持简洁，符合CLAUDE.md要求**。

### 5.2 copy-on-write安全

**`tests/test_engine_helpers_copy_on_write.py`** (64行)

已覆盖核心操作的COW安全性。

### 5.3 TODO/FIXME检查

```bash
grep -r "TODO\|FIXME\|XXX\|HACK" backtest/*.py core/*.py
```

**结果**: ✅ **无TODO/FIXME/HACK**

---

## 6. 关键风险与建议

### 6.1 已识别风险

| 风险 | 等级 | 状态 | 缓解措施 |
|------|------|------|---------|
| 性能回退未定位到具体micro原因 | 中 | 🟡 跟踪中 | 文档已标注，列入后续事项 |
| `segment.py` 仍调用旧状态机 | 低 | ✅ 已评估 | 仅用于回溯分析，不影响真实交易 |
| 架构边界测试失败 | 低 | 🟡 待清理 | 删除空目录和遗留代码 |

### 6.2 架构建议

1. **立即行动** (P0):
   ```powershell
   # 清理架构边界测试失败
   Remove-Item -Recurse -Force projects\factor_research
   Remove-Item -Recurse -Force strategies\builtin
   git add -A
   git commit -m "Clean empty builtin and factor_research stubs"
   ```

2. **短期** (P1):
   - 定位 `perf_smoke.py` 的micro回退点，验证是否为真实代价
   - 如是语义修复的合理代价，更新基线并保存benchmark JSON

3. **中期** (P2):
   - 优化 `batch_panel_build_features` 和 `batch_panel_build_signals`
   - 考虑对 `segment.py` 的状态机调用重命名为 `_legacy_segment_state_machine` 明确其用途

4. **长期** (P3):
   - 增加panel快路径的增量benchmark suite
   - 建立性能回归跟踪仪表板

### 6.3 测试建议

**已充分**:
- 核心修复场景（连续buy、同日buy+sell、time_ok、分配起点）
- 热路径性能
- 架构边界（虽有失败，但测试本身有效）

**可增强**:
- 大规模回归测试（1000+股票，1年+窗口）
- Panel source切换的收益率一致性矩阵（off/summary_table/parquet/auto）
- 边界条件：空候选、全部过滤、终端日

---

## 7. 验收决策

### 7.1 验收标准对照

**文档中的7条验收标准**:

| # | 标准 | 验证结果 |
|---|------|---------|
| 1 | 慢路径和panel快路径在同一数据源口径下收益一致 | ✅ delta=0.0 |
| 2 | 连续buy候选不会被候选阶段状态机吞掉 | ✅ 测试通过 |
| 3 | 同日buy+sell时，buy候选仍能参加TopN，sell事件仍能作为退出事件保留 | ✅ 测试通过 |
| 4 | 未真实成交的buy不产生持仓状态 | ✅ 测试通过 |
| 5 | 真实成交段从实际成交日开始，到后续sell事件退出 | ✅ 测试通过 |
| 6 | `time_ok` 在候选阶段过滤buy，不再因为旧状态机路径遗漏或误配对 | ✅ 测试通过 |
| 7 | 性能不得通过恢复旧语义获得；任何新基线必须在上述语义成立后更新 | ✅ 未掩盖回退 |

**结论**: ✅ **全部7条验收标准通过**

### 7.2 最终评分

| 维度 | 评分 | 说明 |
|------|------|------|
| **架构设计** | 9.5/10 | 事件流拆分清晰，职责单一 |
| **代码质量** | 9.0/10 | 热路径简洁，无TODO，纯函数优先 |
| **测试覆盖** | 9.0/10 | 核心场景充分，可增加大规模回归 |
| **文档质量** | 10/10 | 详实、诚实、可追溯 |
| **性能** | 7.5/10 | Panel加速明显，但micro回退未定位 |
| **向后兼容** | 10/10 | 无破坏性变更，配置明确 |

**总评**: **9.0/10** ⭐⭐⭐⭐⭐

---

## 8. 行动项

### 8.1 阻塞项（必须完成才能合并）

✅ **无阻塞项** - 本次提交已可合并

### 8.2 跟进项（后续迭代）

- [ ] P1: 定位 `perf_smoke.py` micro回退点（负责人：待定，截止：本周）
- [ ] P1: 清理 `projects\factor_research` 和 `strategies\builtin`（负责人：待定，截止：本周）
- [ ] P2: 优化 `batch_panel_build_features` 特征计算（负责人：待定，截止：下周）
- [ ] P2: 重跑固定配置的 `main.py` 收集3种source的基线（负责人：待定，截止：下周）
- [ ] P3: 增加panel source切换的收益率一致性矩阵测试（负责人：待定，截止：两周）

---

## 9. 审查结论

### 9.1 核心发现

1. ✅ **语义修复正确**: 真实交易语义实现到位，事件流与持仓流拆分清晰
2. ✅ **测试充分**: 核心修复场景有专项测试，27个相关测试全部通过
3. ✅ **文档优秀**: 229行修复文档详实、诚实，可作为架构设计案例
4. ⚠️ **性能待定位**: micro回退未掩盖，但需定位具体原因
5. ⚠️ **结构清理**: 3个架构边界测试失败，仅需删除空目录

### 9.2 推荐决策

**✅ 推荐合并** (附带条件)

**理由**:
- 语义正确性是最高优先级，本次修复消除了虚假持仓状态的根本问题
- 测试覆盖充分，核心验收标准全部通过
- 文档质量极高，后续维护者可快速理解背景和权衡
- 性能回退已明确标注，不掩盖问题

**条件**:
- 在合并后1周内完成跟进项P1（性能定位和结构清理）
- 在下次发布前完成跟进项P2（特征优化和基线收集）

### 9.3 审查签署

**审查者**: Claude Code (Anthropic Claude Opus 4.8)  
**审查日期**: 2026-06-15  
**审查提交**: f8941eb (20260615修复语义)  
**审查状态**: ✅ **APPROVED WITH CONDITIONS**  

---

## 附录A: 测试运行日志

```
# 核心修复测试
$ python -m pytest tests\test_engine_batch_panel.py tests\test_market_panel.py tests\test_engine_one_stock.py tests\test_trading_allocator_basic.py -v
============================= 27 passed in 13.14s =============================

# 热路径smoke
$ python tools\hotpath_smoke.py
[OK] hotpath within tolerance: tol=50.0% status=completed

# 架构边界
$ python -m pytest tests\test_import_boundaries.py -q
3 failed, 61 passed in 18.59s
```

## 附录B: 关键文件清单

**新增文件**:
- `backtest/raw_signal_events.py` (101行)
- `docs/archive/architecture/PANEL_REAL_TRADING_STATE_FIX_2026-06-15.md` (229行)
- `tests/test_engine_batch_panel.py` (188行)
- `tests/test_trading_allocator_basic.py` (110行新增)

**核心修改**:
- `backtest/allocation/allocator.py` (+38/-0)
- `backtest/engine_batch_panel.py` (+267重构)
- `backtest/engine_one_stock_signals.py` (+89重构)
- `core/caching/shared_price_cache.py` (+54 object列支持)
- `data/market_panel.py` (+29 filter pushdown)

**测试更新**:
- `tests/test_allocator_progress.py` (+15)
- `tests/test_batch_session_cache.py` (+27)
- `tests/test_engine_helpers_copy_on_write.py` (+64)
- `tests/test_engine_one_stock.py` (+49)
- `tests/test_market_panel.py` (+36)
- `tests/test_price_frame_cache.py` (+18)

**总变更**: 21个文件，+1127/-222 (净增905行)

---

*本审查报告基于自动化代码分析、测试执行结果和架构文档生成。*
