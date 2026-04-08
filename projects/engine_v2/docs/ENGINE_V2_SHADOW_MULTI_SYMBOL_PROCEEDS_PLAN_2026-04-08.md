# Engine V2 shadow multi-symbol proceeds 实施文档

**文档状态**: completed
**创建日期**: 2026-04-08
**当前状态**: completed
**主线主题**: extend fixed CLI shadow to one minimal multi-symbol portfolio slice so same-day proceeds reuse is no longer outside the written replace-gate evidence boundary

---

## 1. 背景

`projects/engine_v2/docs/ENGINE_V2_SHADOW_REPLACE_GATE_ASSESSMENT_2026-04-08.md` 已经把当前阶段判断写清：

- V2 已足够成熟，作为 fixed-slice shadow replace-gate diagnostics 使用；
- 但还不够成熟直接替换 V1 主链；
- 当前最大 coverage 盲区之一，是 **multi-symbol portfolio-level buying-power / pending-proceeds chain**。

截至上一轮，fixed shadow suite 已覆盖：

- 11 个 fixed cases；
- 3 个 expected-parity；
- 8 个 intentional-divergence；
- buy/sell-side open-only liquidity / rejection；
- buy/sell-side depth-driven orderbook divergence；
- repo-local V1 structured `orders` / `fills` / `rejections` / `ledger` bridge。

但这批 case 仍然几乎全部停留在：

- single-symbol；
- legacy next-open long-only；
- fixed deterministic slice。

如果继续只补 single-symbol evidence，那么 replace-gate assessment 里已经点出来的 blind spot 就会一直停留在“知道没覆盖”，而不是“开始用最小固定切片收口”。

本轮要补的不是通用 multi-symbol scenario DSL，也不是新的 Phase；而是：

**把 fixed shadow 最小扩到 1 个 multi-symbol same-day proceeds parity case。**

---

## 2. 本轮目标

本轮只推进一个 supporting mainline：

**新增 1 个 multi-symbol fixed shadow parity case，并把 shadow harness 最小扩到能稳定跑这类 case。**

完成后应满足：

1. `ShadowCase.frame` 不再被强制压成单 symbol
2. V2 request 能从 combined frame 派生：
   - `RunSpec.universe`
   - `PricePanel.frames`
   - shared trading calendar
3. repo-local V1 runner 对 multi-symbol fixed case 不再复用 single-stock `backtest_results()`，而是切到最小 broker-portfolio bridge
4. fixed shadow registry 至少新增：
   - 1 个 `same-day proceeds / sell-then-buy chain` multi-symbol parity case
5. 这轮实现仍严格留在：
   - repo-local CLI shadow
   - `projects/engine_v2/`
   - minimal fixed cases
6. 不把 supporting line 膨胀成通用 portfolio shadow framework

---

## 3. 本轮范围

### 3.1 要做

1. 给 fixed shadow 增加最小 multi-symbol frame 支持
2. 给 V1 bridge 增加最小 portfolio-shaped fixed case runner
3. 新增 1 个 multi-symbol same-day proceeds round-trip parity case
4. 冻结 case manifest / suite manifest 的新增 coverage 维度
5. 回写 replace-gate assessment、README、docs index、standalone plan、baseline diff

### 3.2 明确不做

- 不重开 `Phase 4`
- 不扩到 `app/ / web / ai/`
- 不新增默认引擎切换
- 不把 shadow harness 扩成通用 DSL
- 不顺手接入更复杂的 multi-order / margin / short shadow cases
- 不为了 multi-symbol case 去改主项目默认 broker 主线

---

## 4. 关键设计决定

### 4.1 multi-symbol 只扩最小固定合同

本轮只接受一种最小 multi-symbol 形态：

- 一个 combined `ShadowCase.frame`
- 其中显式带 `stock_code`
- CLI adapter 在运行时按 symbol 拆成 `PricePanel.frames`
- `run_spec.universe` 从 frame 中派生

不引入：

- 新场景 DSL
- 外部信号文件
- candidate pool
- 通用 portfolio adapter 配置面

### 4.2 V1 bridge 分两条路径

为了不破坏现有 single-symbol fixed shadow：

- single-symbol case 继续走当前 repo-local `backtest_results()` bridge
- multi-symbol case 改走 repo-local `run_broker_portfolio()` bridge

原因很明确：

- `backtest_results()` 本质上仍是 single-index / single-stock 语义；
- same-day proceeds blind spot 本来就是 portfolio-level；
- 如果还硬把 multi-symbol case 塞回 single-stock bridge，只会制造伪对照。

### 4.3 只冻结一个高信号 blind spot

本轮固定的 blind spot 只选：

- `sell A -> buy B on the same execution date using pending proceeds`

暂不继续扩到：

- multi-order cash chain partial fill
- multi-symbol orderbook depth divergence
- margin / short / closeout portfolio shadow

因为当前收益最高的是先证明：

- fixed shadow 已经不再完全是 single-symbol；
- same-day proceeds 这个 replace-gate 盲区开始有固定证据。

---

## 5. 目标合同

### 5.1 新 case 合同

新增 case 至少应冻结：

- `comparison_type = expected_parity`
- `portfolio_shape = multi_symbol_topn_rotation`
- `cash_shape = same_day_proceeds_reuse`
- V1 / V2 `summary.end_equity` 保持一致
- V1 / V2 `curve` 的 equity path 保持一致
- V1 / V2 `orders` / `fills` 的最小 broker facts 保持一致
- V2 在 `BBB` buy fill metadata 上显式留下：
  - `pending_proceeds_before > 0`
  - `buying_power_before > 0`

### 5.2 suite 合同

本轮完成后，fixed shadow suite 至少应变为：

- `case_count = 12`
- `expected_parity = 4`
- `intentional_divergence = 8`
- `portfolio_shape` 不再只有 single-symbol

---

## 6. 涉及文件

预计涉及：

- `projects/engine_v2/src/engine_v2/adapters/cli.py`
- `projects/engine_v2/tests/test_cli_shadow.py`
- `projects/engine_v2/docs/ENGINE_V2_SHADOW_REPLACE_GATE_ASSESSMENT_2026-04-08.md`
- `projects/engine_v2/docs/ENGINE_V2_NEXT_STEP_SEQUENCE_PLAN_2026-04-08.md`
- `projects/engine_v2/docs/README.md`
- `projects/engine_v2/README.md`
- `projects/engine_v2/docs/ENGINE_V2_STANDALONE_PROJECT_PLAN_2026-04-05.md`
- `projects/engine_v2/docs/ENGINE_V2_V1_BASELINE_DIFF_2026-04-05.md`
- `docs/README.md`

---

## 7. 分步计划

1. 先落本实施文档
2. 扩 `ShadowCase` / CLI adapter 的 multi-symbol 最小合同
3. 为 multi-symbol case 增加 repo-local V1 broker bridge
4. 新增 same-day proceeds fixed parity case 与 regression
5. 回写文档与 assessment
6. 跑验证并提交保存

---

## 8. 实施进度

- [x] 已确认 blind spot 目标收敛为 `same-day proceeds / multi-symbol rotation`
- [x] 已确认本轮不重开 `Phase 4`
- [x] 已落盘本实施文档
- [x] multi-symbol shadow harness 已落地
- [x] repo-local V1 broker bridge 已落地
- [x] same-day proceeds parity case 已冻结
- [x] CLI regression 已更新
- [x] 文档已回写
- [x] 验证通过并提交保存

当前结论：

- 本轮方向已从“继续补 single-symbol evidence”收敛为“最小 multi-symbol fixed shadow enablement”
- 目标不是通用 multi-symbol shadow framework，而是收口 replace-gate assessment 已明确指出的一个高信号 portfolio blind spot

---

## 9. 验证记录

已执行并通过：

```powershell
python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q
python -m pytest projects/engine_v2/tests -q
python -m pytest tests/test_documentation_contracts.py -q
$env:PYTHONPATH=(Resolve-Path 'projects/engine_v2/src').Path
python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_multi_symbol
```

结果：

- `projects/engine_v2/tests/test_cli_shadow.py` 通过，新增 multi-symbol same-day proceeds parity 回归已冻结
- `projects/engine_v2/tests -q` 通过
- `tests/test_documentation_contracts.py -q` 通过
- CLI smoke 通过，12 个 fixed shadow cases 全部 `unexpected_diffs = 0`
- 临时输出目录 `projects/engine_v2/.tmp_shadow_multi_symbol` 已清理

---

## 10. 风险与约束

1. 最大风险是把“新增 1 个 multi-symbol fixed slice”误扩成“重写 shadow harness 架构”
2. V1 bridge 的 multi-symbol 路径必须明确限定为 repo-local fixed broker bridge，不能滑向主项目默认入口接入
3. assessment 回写时必须明确：即使本轮完成，fixed shadow 也只是开始覆盖 portfolio blind spot，而不是已经足够替换 V1
4. 仍然必须遵守：先文档、按文档实施、随进度回写、验证后提交，再进入下一轮主线

---

## 11. 完成状态

- [x] multi-symbol fixed shadow 合同已落地
- [x] same-day proceeds blind spot 已有固定 parity evidence
- [x] replace-gate assessment 已同步回写
- [x] 文档已更新到最终状态
- [x] 本轮已提交保存
