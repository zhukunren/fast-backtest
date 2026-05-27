# Engine V2 shadow legacy trade_function parity surface follow-up 实施计划

**文档状态**: completed
**创建日期**: 2026-04-15
**适用范围**: `projects/engine_v2/` 独立子项目
**用途**: 在 fixed shadow 已冻结真实 legacy `trade_function(df)` -> `LegacySignalAdapter` 输入下的 pure orderbook price-path blind spot 之后，继续把 replace-gate 从“adapter-generated 输入下已能稳定暴露一批 intentional divergence”推进到“adapter-generated 输入下也能稳定保持一组高信号 parity surface 不被桥接噪声误伤”

---

## 1. 81-case 审计结论

截至 `projects/engine_v2/docs/ENGINE_V2_SHADOW_LEGACY_TRADE_FUNCTION_ORDERBOOK_PRICE_PATH_PLAN_2026-04-14.md` 完成后，fixed shadow suite 已有：

- `case_count = 81`
- `expected_parity_verified = 42`
- `intentional_divergence_verified = 39`

当前 replace-gate 已冻结的真实 legacy adapter 输入 evidence，已经覆盖：

1. top_n same-day funding-chain continuity blind spot
2. pending-bucket release-order blind spot
3. settled-cash source-precedence blind spot
4. settlement-lag carry / convergence blind spot
5. settlement-mix intermediate-row blind spot
6. mixed-source reentry fill-time funding-path blind spot
7. multi-symbol same-day proceeds run-end cash split blind spot
8. single-symbol ask-spread cash-limit partial-fill blind spot
9. single-symbol open-only volume-cap partial-fill blind spot
10. single-symbol zero-volume hard-rejection blind spot
11. single-symbol sell-side bid-depth VWAP exit blind spot
12. single-symbol sell-side open-only volume-cap partial-exit blind spot
13. single-symbol sell-side zero-volume hard-rejection blind spot
14. single-symbol buy-side pure ask-depth VWAP blind spot
15. single-symbol symmetric bid/ask round-trip reference-price blind spot

但这 81 个 case 之后，adapter-generated line 仍有一个边界缺口：

- **当前 suite 已经能证明：真实 legacy adapter 输入下，多条 blind spot 会不会仍稳定暴露。**
- **但当前 suite 还不能证明：真实 legacy adapter 输入下，原本就应该 parity 的 benign surface 会不会仍稳定保持 parity，而不会因为 `LegacySignalAdapter`、single-symbol old bridge、multi-symbol broker bridge 或 raw-frame stripping 本身引入新的伪 diff。**

也就是说，当前 suite 已能回答：

- adapter-generated 输入下，真实 blind spot 会不会仍保持为 intentional divergence
- adapter-generated 输入下，shared shadow signal path 会不会把已知 execution / funding / cash-runtime blind spot 稳定暴露出来

但还不能回答：

- **如果 raw frame 不再预写 `direction/score`，而是由真实 legacy `trade_function(df)` 生成 signal rows；在一个原本就应当完全 match 的 single-symbol hold slice 上，adapter path 会不会仍保持 parity，而不是引入伪差异。**
- **如果 raw frame 不再预写 `direction/score`，而是由真实 legacy `trade_function(df)` 生成 signal rows；在一个原本 bid/ask 对称且不该分叉的 neutral round-trip slice 上，adapter path 会不会仍保持 parity，而不是把 benign orderbook surface 错误转成 divergence。**
- **如果 raw frame 不再预写 `direction/score`，而是由真实 legacy `trade_function(df)` 生成 multi-symbol signal rows；在一个原本 same-day proceeds reuse 就应当完全 match 的 rotation parity slice 上，multi-symbol broker bridge 会不会仍保持 parity，而不是只在 blind spot case 上看起来“稳定”。**

这就是本轮选题。

---

## 2. 压缩版差距清单

### A. 当前 adapter-generated parity surface 线上的最高 ROI 缺口

1. `legacy trade_function adapter-generated hold parity`
   - 当前状态：**未冻结**
   - 问题：真实 legacy `trade_function(df)` 输出经 `LegacySignalAdapter` 转换后，single-symbol hold slice 是否仍稳定表现为：
     - `signal_input_mode = legacy_trade_function`
     - `raw_signal_count = 0`
     - `signal_count = 1`
     - `fills` / `summary` / `ledger` / `orders` / `rejections` 全部 match
   - 本轮动作：**直接补**

2. `legacy trade_function adapter-generated neutral orderbook round_trip parity`
   - 当前状态：**未冻结**
   - 问题：真实 legacy `trade_function(df)` 输出经 `LegacySignalAdapter` 转换后，single-symbol neutral bid/ask round-trip slice 是否仍稳定表现为：
     - `signal_input_mode = legacy_trade_function`
     - `raw_signal_count = 0`
     - `signal_count = 2`
     - buy leg `ask_price_1`
     - sell leg `bid_price_1`
     - 但整体仍保持 parity，而不是伪造 divergence
   - 本轮动作：**直接补**

3. `legacy trade_function adapter-generated multi_symbol same_day_proceeds round_trip parity`
   - 当前状态：**未冻结**
   - 问题：真实 legacy `trade_function(df)` 输出经 `LegacySignalAdapter` 转换后，multi-symbol rotation parity slice 是否仍稳定表现为：
     - `signal_input_mode = legacy_trade_function`
     - `raw_signal_count = 0`
     - `signal_count = 4`
     - same-day proceeds reuse 路径继续 match
   - 本轮动作：**直接补**

### B. 本轮仍不重开的更大状态空间

1. `Phase 4 forced-closeout / house-rule`
2. margin / short / borrow / locate blind spot
3. 主项目 `app/ / web/ / ai/` 接入
4. production IO / artifact surface

### C. 当前最高 ROI 结论

- 在“真实 legacy adapter 输入 + parity surface”这条线上，**收益最高的下一轮**就是：
  - `legacy_next_open_trade_function_hold_parity`
  - `legacy_next_open_trade_function_neutral_orderbook_round_trip_parity`
  - `legacy_next_open_multi_symbol_trade_function_same_day_proceeds_round_trip_parity`

原因：

1. 它们直接补上当前 adapter-generated line 最明显的结构性空白：**只有 divergence，没有 parity**
2. 它们同时覆盖 single-symbol old bridge 与 multi-symbol broker bridge
3. 它们能回答“adapter path 是否只会暴露已知 blind spot，而不会在 benign surface 上制造伪 diff”
4. 三个 base case 都已现成存在，变更主要集中在 clone helper 放宽到 parity case 与 registry/test/doc contract
5. 仍完全停留在 repo-local `v2_shadow` 内，不会把 V2 滑向主项目接入或 `Phase 4`

---

## 3. 为什么现有边界仍然不对

当前边界的问题，不是“adapter-generated intentional divergence 还不够多”，而是：

1. **已经冻结很多 adapter-generated blind spot，不等于已经证明 adapter-generated benign surface 也稳定。**
2. 如果 replace-gate 只看到：
   - adapter-generated 输入下，funding / cash-runtime blind spot 已稳定成立
   - adapter-generated 输入下，buy/sell-side execution blind spot 已稳定成立
   - adapter-generated 输入下，pure orderbook price-path blind spot 已稳定成立
   - 就把它误当成
   - adapter-generated 输入路径本身已经足够稳定，不会在本该 parity 的切片上制造噪声
   - 这条推断本身就是错的
3. 当前 adapter-generated line 缺的，不是更多“会分叉”的 case，而是最小一组“本来就不该分叉”的 case
4. 如果本轮不补这几条 adapter-generated parity case，当前边界仍会把：
   - “legacy adapter 输入下许多已知 blind spot 还能暴露”
   - 错当成
   - “legacy adapter 输入下 shared path 本身没有引入新的伪差异”

所以当前边界仍然不对，缺的不是继续扩张更大状态空间，而是**把 adapter-generated parity surface 也正式推进到 fixed evidence**。

---

## 4. 本轮实施对象

### 4.1 目标 case

- 计划新增：
  - `legacy_next_open_trade_function_hold_parity`
  - `legacy_next_open_trade_function_neutral_orderbook_round_trip_parity`
  - `legacy_next_open_multi_symbol_trade_function_same_day_proceeds_round_trip_parity`

### 4.2 复用基座

- 直接复用现有 base case：
  - `_case_legacy_next_open_hold()`
  - `_case_legacy_next_open_neutral_orderbook_round_trip_parity()`
  - `_case_legacy_next_open_multi_symbol_same_day_proceeds_round_trip_parity()`
- 优先复用并最小放宽现有 helper：
  - `_clone_shadow_case_with_legacy_trade_function_input(...)`

### 4.3 本轮预期冻结的关键证据

至少冻结：

1. `signal_input_mode = legacy_trade_function`
2. `raw_signal_count = 0`
3. `signal_count = 1 / 2 / 4`
4. three new parity cases 的：
   - `unexpected_diff_count = 0`
   - `summary/curve/orders/fills/rejections/ledger` 都保持 `expected_parity + match`
5. neutral bid/ask parity case 仍显式保留：
   - buy leg `reference_price_source = ask_price_1`
   - sell leg `reference_price_source = bid_price_1`
   - 但整体仍不分叉
6. multi-symbol same-day proceeds parity case 仍显式保留：
   - same-day proceeds reuse 行为保持 match
   - V1/V2 `summary.end_equity` 都为 `1200.0`

---

## 5. 预期变更范围

### 必改

1. `projects/engine_v2/src/engine_v2/adapters/cli.py`
   - 让 legacy trade_function clone helper 能承接 non-fixed parity case
   - 新增 3 个 adapter-generated parity case factory
   - 把 case 注册到 fixed shadow registry

2. `projects/engine_v2/tests/test_cli_shadow.py`
   - 更新 stable registry tuple
   - 更新 suite summary 与 coverage counts
   - 新增针对 adapter-generated parity surface 的固定断言

3. `projects/engine_v2/docs/ENGINE_V2_SHADOW_LEGACY_TRADE_FUNCTION_PARITY_SURFACE_PLAN_2026-04-15.md`
   - 持续回写实施进度、验证结果与最终结论

### 实施后需同步回写

1. `projects/engine_v2/docs/README.md`
2. `projects/engine_v2/docs/ENGINE_V2_SHADOW_REPLACE_GATE_ASSESSMENT_2026-04-08.md`
3. `projects/engine_v2/docs/ENGINE_V2_NEXT_STEP_SEQUENCE_PLAN_2026-04-08.md`
4. `projects/engine_v2/README.md`
5. `projects/engine_v2/docs/ENGINE_V2_STANDALONE_PROJECT_PLAN_2026-04-05.md`
6. `projects/engine_v2/docs/ENGINE_V2_V1_BASELINE_DIFF_2026-04-05.md`
7. `docs/README.md`（只提交 V2 对应 hunk）

---

## 6. 预期 suite 变化

本轮完成后，预期 fixed shadow suite 从：

- `81 / 42 / 39`

变为：

- `84 / 45 / 39`

并至少新增这些计数变化：

1. `case_status_counts.expected_parity_verified`
   - `42 -> 45`
2. `coverage_counts.portfolio_shape.single_symbol`
   - `19 -> 21`
3. `coverage_counts.portfolio_shape.multi_symbol_topn_rotation`
   - `13 -> 14`
4. `coverage_counts.trade_pattern.hold`
   - `11 -> 12`
5. `coverage_counts.trade_pattern.round_trip`
   - `13 -> 15`
6. `coverage_counts.cash_shape.full_fill`
   - `55 -> 57`
7. `coverage_counts.cash_shape.same_day_proceeds_reuse`
   - `1 -> 2`
8. `coverage_counts.orderbook_shape.open_only`
   - `49 -> 51`
9. `coverage_counts.orderbook_shape.neutral_bid_ask`
   - `1 -> 2`

---

## 7. 执行步骤

### Step 1 - 落盘本轮计划

- 把 81-case 审计结论写进本文
- 明确为什么 adapter-generated divergence 已冻结仍不够
- 明确本轮选题是 adapter-generated parity surface

### Step 2 - 放宽 clone helper 并新增 parity case

- 允许现有 non-fixed parity base case 也能复用 legacy trade_function clone path
- 新增 3 个 raw frame 自身不写 `direction/score` 的 legacy trade_function parity variant

### Step 3 - 收口测试与 suite contract

- 更新 stable registry tuple、suite summary 与 coverage axis counts
- 新增 CLI assertions，固定：
  - `signal_input_mode`
  - raw signal count vs effective signal count
  - parity sections 仍保持 `expected_parity + match`

### Step 4 - 验证、回写与提交

- 跑 targeted shadow tests、全量 V2 tests、文档合同测试与全量 CLI shadow suite
- 回写实际结果、风险与下一步建议
- 完成后提交保存

---

## 8. 实施进度

- [x] Step 1 已完成：81-case 审计、当前 adapter-generated parity surface 缺口与本轮选题已落盘
- [x] Step 2 已完成：`projects/engine_v2/src/engine_v2/adapters/cli.py` 已放宽 `_clone_shadow_case_with_legacy_trade_function_input(...)` 到 non-fixed parity base case，并新增 3 个 adapter-generated parity case
- [x] Step 3 已完成：`projects/engine_v2/tests/test_cli_shadow.py` 已更新 stable registry tuple、suite summary、coverage axis counts，并新增 3 条 dedicated CLI assertions
- [x] Step 4 已完成：targeted shadow tests、全量 V2 tests、文档合同测试与全量 CLI shadow suite 已跑通，相关 V2 文档已同步回写

---

## 9. 验证计划

至少执行：

```powershell
python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q -k "trade_function or parity or neutral_orderbook or same_day_proceeds_round_trip or registry_is_stable or summarizes_coverage_contract"
python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q
python -m pytest projects/engine_v2/tests -q
python -m pytest tests/test_documentation_contracts.py -q
$env:PYTHONPATH=(Resolve-Path 'projects/engine_v2/src').Path
python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_legacy_trade_function_parity_surface
```

实际结果：

- `python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q -k "trade_function or parity or neutral_orderbook or same_day_proceeds_round_trip or registry_is_stable or summarizes_coverage_contract"` -> `64 passed, 33 deselected, 194 warnings in 51.88s`
- `python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q` -> `97 passed, 194 warnings in 62.76s`
- `python -m pytest projects/engine_v2/tests -q` -> `259 passed, 518 warnings in 57.70s`
- `python -m pytest tests/test_documentation_contracts.py -q` -> `3 passed in 0.10s`
- `python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_legacy_trade_function_parity_surface` -> `shadow_suite_manifest.json` 已稳定落 `case_count = 84`、`comparison_status_counts.verified = 84`、`comparison_type_counts.expected_parity = 45`、`comparison_type_counts.intentional_divergence = 39`、`unexpected_diff_case_count = 0`、`unexpected_diff_total = 0`；并确认 `coverage_counts.portfolio_shape.single_symbol = 21`、`coverage_counts.portfolio_shape.multi_symbol_topn_rotation = 14`、`coverage_counts.trade_pattern.hold = 12`、`coverage_counts.trade_pattern.round_trip = 15`、`coverage_counts.cash_shape.full_fill = 57`、`coverage_counts.cash_shape.same_day_proceeds_reuse = 2`、`coverage_counts.orderbook_shape.open_only = 51`、`coverage_counts.orderbook_shape.neutral_bid_ask = 2`；临时输出目录随后已清理

---

## 10. 风险与遗留项

### 当前风险

1. 这轮不是 divergence case，而是 parity case；因此任何 helper 改动都必须确认不会误伤已有 intentional-divergence expectation contract
2. multi-symbol parity case 会同时覆盖 broker bridge；如果 helper 放宽不当，可能把 single-symbol / multi-symbol 路由边界一起带偏
3. 顶层 `docs/README.md` 仍可能有非 V2 脏改动，提交时必须只暂存 V2 hunk

### 本轮完成后仍明确不解决

1. `Phase 4 forced-closeout / house-rule`
2. margin / short / borrow / locate blind spot
3. production adapter / IO / rollout gate

---

## 11. 完成判定

本轮只有在以下条件同时满足时才算完成：

1. 3 条 adapter-generated parity case 已加入 fixed shadow registry
2. dedicated tests 已固定 adapter-generated parity surface evidence
3. suite summary 已更新到 `84 / 45 / 39`
4. 文档索引、assessment、standalone/baseline diff 与顶层 `docs/README.md` 的 V2 hunk 已同步更新
5. targeted / full tests、doc contracts、CLI shadow suite 已跑通
6. 本轮改动已提交保存，才允许进入下一轮主线
