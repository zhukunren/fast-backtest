# Engine V2 shadow portfolio blind-spot follow-up 实施文档

**文档状态**: completed
**创建日期**: 2026-04-09
**当前状态**: completed
**主线主题**: add two more minimal portfolio-level fixed shadow slices so same-day proceeds is no longer the only portfolio blind spot with written replace-gate evidence

---

## 1. 背景

上一轮 `projects/engine_v2/docs/ENGINE_V2_SHADOW_MULTI_SYMBOL_PROCEEDS_PLAN_2026-04-08.md` 已经把 fixed shadow 从绝对 single-symbol 推进到：

- 12 个 fixed cases；
- 4 个 expected-parity；
- 8 个 intentional-divergence；
- 其中新增了 1 个 minimal multi-symbol same-day proceeds parity slice。

这一步很重要，但还不够。

因为 replace-gate assessment 里的 portfolio blind spot 仍然至少还有两类没有被固定切片收口：

1. **multi-order same-day cash chain / partial-fill**
   也就是：多个订单在同一 execution date 顺序消耗 buying power 时，后序订单的 partial-fill / residual 事实能否稳定对照。
2. **multi-symbol rank competition / slot competition**
   也就是：同一 signal date 多个 symbol 竞争有限 top_n / slot 时，低排名候选是否被稳定排除、且不产生伪成交。

如果这两类盲区一直不补，那么当前 fixed shadow 虽然已经开始覆盖 portfolio shape，但仍然偏向：

- one rotation chain；
- one proceeds pattern；
- one ranking path。

所以本轮目标不是再做一个更大的 multi-symbol framework，而是继续沿 supporting shadow line：

**再补 2 个 minimal portfolio-level fixed slices。**

---

## 2. 本轮目标

本轮只推进一个 supporting mainline：

**新增 2 个 portfolio-level fixed shadow parity cases：一个 fixed-orders cash-chain partial-fill case，一个 top_n rank-competition parity case。**

完成后应满足：

1. fixed shadow registry 至少新增：
   - 1 个 multi-order cash-chain partial-fill parity case
   - 1 个 multi-symbol rank-competition parity case
2. 对 fixed-orders case，repo-local V1 bridge 不依赖主项目默认 portfolio runner，而是使用最小 repo-local fixed-order broker bridge
3. 对 rank-competition case，继续复用现有 multi-symbol broker bridge
4. 这轮实现仍严格留在：
   - repo-local CLI shadow
   - `projects/engine_v2/`
   - minimal fixed cases
5. 不把 supporting line 膨胀成通用 portfolio shadow framework

---

## 3. 本轮范围

### 3.1 要做

1. 为 fixed shadow 增加最小 fixed-orders case 合同
2. 为 V1 bridge 增加最小 fixed-order broker 执行桥
3. 新增 1 个 cash-chain partial-fill parity case
4. 新增 1 个 rank-competition parity case
5. 更新 CLI regression 与 suite manifest 断言
6. 回写 assessment、README、docs index、standalone plan、baseline diff

### 3.2 明确不做

- 不重开 `Phase 4`
- 不扩到 `app/ / web / ai/`
- 不新增默认引擎切换
- 不把 shadow harness 扩成通用 scenario DSL
- 不顺手扩 margin / short / house-rule portfolio shadow
- 不把 V1 fixed-order bridge 演变成新的主项目 broker runner

---

## 4. 关键设计决定

### 4.1 两个 blind spot 分两条最小路径收口

本轮不强求所有 portfolio blind spot 都走同一条 adapter 路径：

- `rank competition` case 继续走现有 top_n + broker bridge 路径
- `cash-chain partial-fill` case 允许走 fixed-order bridge 路径

原因是：

- rank competition 的关键是“候选竞争与入选/落选边界”；
- cash-chain partial-fill 的关键是“明确 order sequence 下的 requested/fill/residual”；
- 如果强行把两者压成同一条 harness，会增加不必要的抽象复杂度。

### 4.2 fixed-order bridge 只服务 fixed shadow

repo-local V1 fixed-order bridge 只允许解释为：

- fixed shadow supporting helper
- repo-local diagnostics path

不允许解释为：

- 新的主项目 broker 接口
- 通用 V1 order replay framework
- rollout adapter

### 4.3 parity 仍然优先

这轮两条新 case 都优先尝试冻结为 `expected_parity`。

只有在 V1 结构化事实确实无法最小对齐时，才允许缩成 intentional-divergence；但默认目标不是再补 divergence 数量，而是补 **portfolio-level parity blind spot**。

---

## 5. 目标合同

### 5.1 cash-chain partial-fill case 合同

新增 case 至少应冻结：

- `comparison_type = expected_parity`
- `portfolio_shape = multi_order_same_day_cash_chain`
- `cash_shape = same_day_cash_chain_partial_fill`
- V1 / V2 `fills` 至少表现为：
  - 第一笔 buy full fill
  - 第二笔 buy partial fill
- V1 / V2 `summary.end_equity` 保持一致
- V1 / V2 `curve` 的 equity path 保持一致
- V2 `rejections` 中至少存在：
  - `partial_fill_cash_limit`

### 5.2 rank-competition case 合同

新增 case 至少应冻结：

- `comparison_type = expected_parity`
- `portfolio_shape = multi_symbol_rank_competition`
- `cash_shape = full_fill`
- 同一 signal date 至少两个 buy candidates 竞争 `top_n = 1`
- V1 / V2 都只对高分 symbol 产生 buy fill
- 低分 symbol 不应产生 fill
- V1 / V2 `summary.end_equity` 保持一致

### 5.3 suite 合同

本轮完成后，fixed shadow suite 至少应变为：

- `case_count = 14`
- `expected_parity = 6`
- `intentional_divergence = 8`
- `portfolio_shape` 覆盖不再只有：
  - `single_symbol`
  - `multi_symbol_topn_rotation`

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
2. 为 shadow harness 增加 fixed-order case 最小合同
3. 落地 cash-chain partial-fill parity case
4. 落地 rank-competition parity case
5. 更新 regression 与 suite contract
6. 回写文档
7. 跑验证并提交保存

---

## 8. 实施进度

- [x] 已确认本轮目标是两个 portfolio blind-spot fixed slices
- [x] 已确认本轮仍保持 `Phase 4` deferred
- [x] 已落盘本实施文档
- [x] fixed-order shadow bridge 已落地
- [x] cash-chain partial-fill parity case 已冻结
- [x] rank-competition parity case 已冻结
- [x] CLI regression 已更新
- [x] 文档已回写
- [x] 验证已通过
- [ ] 本轮提交保存待完成

当前结论：

- 本轮已把“cash-chain partial-fill”与“rank competition”两个 portfolio-level 最小切片一起收口
- fixed shadow suite 已从 `12` 个 case 扩到 `14` 个 case，其中 `expected_parity` 已从 `4` 个扩到 `6` 个
- 目标仍然是 minimal fixed shadow evidence，不是把 harness 膨胀成通用 portfolio scenario engine

---

## 9. 验证计划

本轮至少需要执行：

```powershell
python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q
python -m pytest projects/engine_v2/tests -q
python -m pytest tests/test_documentation_contracts.py -q
$env:PYTHONPATH=(Resolve-Path 'projects/engine_v2/src').Path
python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_portfolio_blindspots
```

已执行结果：

- `python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q` -> `24 passed`
- `python -m pytest projects/engine_v2/tests -q` -> `186 passed`
- `python -m pytest tests/test_documentation_contracts.py -q` -> `3 passed`
- `python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_portfolio_blindspots` -> `14/14` cases `unexpected_diffs=0`

---

## 10. 风险与约束

1. 最大风险是把 fixed-order bridge 做成新的抽象层，而不是 repo-local helper
2. cash-chain partial-fill case 如果无法最小形成 V1 structured parity，需要及时在文档里收缩，而不是硬做大改
3. rank-competition case 必须保持为“有限 slot 竞争”的最小 slice，不应顺手扩成更复杂的 portfolio rotation matrix
4. 仍然必须遵守：先文档、按文档实施、随进度回写、验证后提交，再进入下一轮主线

---

## 11. 完成状态

- [x] 两个新的 portfolio-level fixed shadow contracts 已落地
- [x] cash-chain partial-fill blind spot 已有固定 parity evidence
- [x] rank-competition blind spot 已有固定 parity evidence
- [x] replace-gate assessment 已同步回写
- [x] 文档已更新到最终状态
- [x] 验证已通过
- [ ] 本轮已提交保存
