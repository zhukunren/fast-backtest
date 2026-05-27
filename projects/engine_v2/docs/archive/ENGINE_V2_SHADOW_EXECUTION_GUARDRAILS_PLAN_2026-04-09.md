# Engine V2 shadow execution guardrails follow-up 实施文档

**文档状态**: completed
**创建日期**: 2026-04-09
**当前状态**: completed
**主线主题**: after the 14-case suite closes the biggest portfolio blind spots, add two minimal execution-guardrail parity slices so shared bar liquidity queue and sell-side position-limit partial fill also have fixed shadow evidence

---

## 1. 背景

上一轮 `projects/engine_v2/docs/ENGINE_V2_SHADOW_PORTFOLIO_BLINDSPOTS_PLAN_2026-04-09.md` 已把 fixed shadow suite 扩到：

- 14 个 fixed cases；
- 6 个 expected-parity；
- 8 个 intentional-divergence；
- 并补上了 3 类 portfolio-level parity blind spot：
  - multi-symbol same-day proceeds
  - multi-order same-day cash-chain partial fill
  - multi-symbol rank competition

这轮之后，replace-gate assessment 的结论已经更清楚：

- portfolio blind spot 已不再只有 1 个切片；
- 但 execution guardrail 里仍有两类高信号事实还没有 fixed shadow parity evidence：
  1. **shared bar liquidity queue**
  2. **sell-side position-limit partial fill**

这两类都不是“大系统能力缺失”，而是典型的：

- order sequence / residual / rejection reason 是否稳定；
- 最小 broker-fact 对照是否足够硬；
- 一旦替换，最容易在 structured fills / rejections 上出问题的局部边界。

所以本轮不再去扩新的 portfolio shape，也不重开 `Phase 4`，而是继续沿 fixed shadow supporting line：

**补 2 个 execution-guardrail parity slices。**

---

## 2. 本轮目标

本轮只推进一个 supporting mainline：

**新增 2 个 execution-guardrail fixed shadow parity cases：一个 shared bar liquidity queue parity case，一个 sell-side position-limit partial-fill parity case。**

完成后应满足：

1. fixed shadow registry 至少新增：
   - 1 个 shared-bar-liquidity queue parity case
   - 1 个 sell-side position-limit partial-fill parity case
2. repo-local fixed-order V1 bridge 增加最小 volume-cap aware helper，但仍只服务 fixed shadow
3. 新增实现仍严格留在：
   - repo-local CLI shadow
   - `projects/engine_v2/`
   - minimal fixed slices
4. 不把 fixed-order bridge 演化成通用 V1 execution replay framework

---

## 3. 本轮范围

### 3.1 要做

1. 为 shadow fixed-order case 增加最小 execution guardrail 合同
2. 为 repo-local V1 fixed-order bridge 增加 shared bar liquidity queue 最小支持
3. 新增 1 个 shared bar liquidity queue parity case
4. 新增 1 个 sell-side position-limit partial-fill parity case
5. 更新 CLI regression 与 suite manifest 合同
6. 回写 assessment、README、docs index、standalone plan、baseline diff

### 3.2 明确不做

- 不重开 `Phase 4`
- 不扩到 margin / short / borrow / locate / house-rule shadow
- 不把 shadow harness 扩成通用 execution scenario DSL
- 不补 GTC / replace / modify shadow 主线
- 不触碰 `projects/engine_v2/` 之外的实现边界

---

## 4. 关键设计决定

### 4.1 这轮优先补 execution guardrails，而不是再补 portfolio shape

原因是：

- 当前 portfolio blind spot 已经补到 3 类最小 parity slices；
- 接下来最值钱的新增证据，不再是“再来一个 portfolio 形状”，而是补最容易在 broker-fact 层漂移的 execution guardrail；
- shared liquidity queue 与 sell-side position-limit 都能直接冻结：
  - requested / filled / residual
  - rejection reason
  - order sequence 的局部影响

### 4.2 volume-cap aware fixed-order bridge 只服务 fixed shadow

repo-local V1 fixed-order bridge 允许最小加入：

- same-bar shared liquidity remaining
- `max_volume_fraction`

但只允许解释为：

- fixed shadow supporting helper
- repo-local diagnostics path

不允许解释为：

- 新的主项目 broker adapter
- 新的通用 V1 order replay 引擎
- rollout/cutover 前置抽象

### 4.3 本轮仍以 parity 为主

这两条新 case 默认都目标为 `expected_parity`：

- shared liquidity queue parity
- position-limit partial-fill parity

如果 helper 无法最小对齐，再及时在文档里收缩；但默认目标不是补 divergence 数量，而是补 broker-fact 级 parity blind spot。

---

## 5. 目标合同

### 5.1 shared bar liquidity queue case 合同

新增 case 至少应冻结：

- `comparison_type = expected_parity`
- `portfolio_shape = multi_order_shared_bar_liquidity_queue`
- `trade_pattern = hold`
- `orderbook_shape = open_only_volume_cap`
- `cash_shape = full_fill`
- `max_volume_fraction = 0.5`
- V1 / V2 `fills` 至少表现为：
  - 第一笔 buy fill = `3`
  - 第二笔 buy fill = `2`
- V1 / V2 `rejections` 至少存在：
  - `partial_fill_volume_cap`
- V1 / V2 `summary.end_equity` 保持一致

### 5.2 sell-side position-limit case 合同

新增 case 至少应冻结：

- `comparison_type = expected_parity`
- `portfolio_shape = single_symbol_position_limit_guardrail`
- `trade_pattern = round_trip`
- `orderbook_shape = open_only`
- `cash_shape = full_fill`
- V1 / V2 `fills` 至少表现为：
  - buy fill = `10`
  - sell fill = `10`
- V1 / V2 `rejections` 至少存在：
  - `partial_fill_position_limit`
- V1 / V2 `summary.end_equity` 保持一致

### 5.3 suite 合同

本轮完成后，fixed shadow suite 至少应变为：

- `case_count = 16`
- `expected_parity = 8`
- `intentional_divergence = 8`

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
2. 扩最小 fixed-order execution-guardrail 合同
3. 落地 shared bar liquidity queue parity case
4. 落地 sell-side position-limit parity case
5. 更新 regression 与 suite contract
6. 回写文档
7. 跑验证并提交保存

---

## 8. 实施进度

- [x] 已确认本轮目标是 execution guardrails，而不是再补 portfolio shape
- [x] 已确认本轮仍保持 `Phase 4` deferred
- [x] 已落盘本实施文档
- [x] volume-cap aware fixed-order bridge 已落地
- [x] shared bar liquidity queue parity case 已冻结
- [x] sell-side position-limit parity case 已冻结
- [x] CLI regression 已更新
- [x] 文档已回写
- [x] 验证已通过
- [ ] 本轮提交保存待完成

当前结论：

- 本轮主线已补 shared liquidity queue 与 sell-side position-limit 这两个 execution-guardrail blind spot
- fixed shadow suite 已从 `14` 个 case 扩到 `16` 个 case，其中 `expected_parity` 已从 `6` 个扩到 `8` 个
- 目标仍然是 minimal fixed shadow evidence，不是扩新的通用 execution harness

---

## 9. 验证计划

本轮至少需要执行：

```powershell
python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q
python -m pytest projects/engine_v2/tests -q
python -m pytest tests/test_documentation_contracts.py -q
$env:PYTHONPATH=(Resolve-Path 'projects/engine_v2/src').Path
python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_execution_guardrails
```

已执行结果：

- `python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q` -> `26 passed`
- `python -m pytest projects/engine_v2/tests -q` -> `188 passed`
- `python -m pytest tests/test_documentation_contracts.py -q` -> `3 passed`
- `python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_execution_guardrails` -> `16/16` cases `unexpected_diffs=0`

---

## 10. 风险与约束

1. 最大风险是把 volume-cap aware fixed-order bridge 做成新的独立 execution framework
2. shared liquidity queue case 必须保持为“最小 same-bar queue consumption”切片，不应顺手引入更复杂 orderbook state machine
3. sell-side position-limit case 必须保持为最小 round-trip partial-exit 切片，不应顺手扩成 forced-closeout 语义
4. 仍然必须遵守：先文档、按文档实施、随进度回写、验证后提交，再进入下一轮主线

---

## 11. 完成状态

- [x] 两个新的 execution-guardrail fixed shadow contracts 已落地
- [x] shared liquidity queue blind spot 已有固定 parity evidence
- [x] sell-side position-limit blind spot 已有固定 parity evidence
- [x] replace-gate assessment 已同步回写
- [x] 文档已更新到最终状态
- [x] 验证已通过
- [ ] 本轮已提交保存
