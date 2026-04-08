# Engine V2 shadow replace-gate 阶段判断

**文档状态**: active
**创建日期**: 2026-04-08
**判断对象**: `projects/engine_v2/` 当前 fixed shadow suite（截至 12-case 阶段）
**结论级别**: stage assessment / not a rollout approval

---

## 1. 当前结论

当前结论可以直接写清楚：

1. V2 的 repo-local fixed shadow 已经足够成熟，可以作为 **replace-gate 诊断器** 使用
2. 但 V2 **仍不够成熟直接替换 V1 主链**
3. 原因不是核心执行完全不可用，而是当前 shadow 覆盖边界仍然太窄：
   - 虽然已经有 1 个 minimal multi-symbol same-day proceeds parity slice，但仍主要是 single-symbol
   - 仍主要是 legacy next-open long-only
   - 仍主要是 fixed slices，而不是 portfolio-level runtime

换句话说：

- “能不能帮助判断哪里会替换出问题” -> 现在已经可以
- “能不能直接 cut over 替换 V1” -> 现在还不可以

---

## 2. 当前 fixed shadow 已覆盖什么

截至当前，fixed shadow suite 已扩到：

- `case_count = 12`
- `expected_parity = 4`
- `intentional_divergence = 8`

### 2.1 parity 已覆盖

当前已稳定冻结：

- legacy next-open hold parity
- legacy next-open round-trip parity
- neutral orderbook round-trip parity
- multi-symbol same-day proceeds rotation parity

这说明 V2 在最基础的 next-open long-only 固定切片上，已经能和 V1 保持最小 summary / curve / structured facts 对照；而且 fixed shadow 也不再是绝对意义上的 single-symbol。

### 2.2 intentional divergence 已覆盖

当前已稳定冻结：

- bid/ask round-trip spread
- ask-depth VWAP
- ask-spread cash-limit partial fill
- buy-side open-only volume-cap partial fill
- buy-side zero-volume rejection
- sell-side open-only volume-cap partial fill
- sell-side zero-volume rejection
- sell-side bid-depth VWAP

这说明 V2 当前已经不再只是“可能和 V1 不一样”，而是能把一批关键差异固定为：

- 已知理由
- 已知证据
- 已知 suite-level reason summary

### 2.3 structured bridge 已覆盖

当前 repo-local V1 shadow bridge 已经具备最小结构化：

- `orders`
- `fills`
- `rejections`
- `ledger`

因此 current shadow diff 已经不再停留在 summary/curve-only，而是具备最小 broker-fact 级比较能力。

---

## 3. 当前 replace-gate 能回答什么

### 3.1 已经能回答

当前 fixed shadow 已经能稳定回答：

1. 最基础的 next-open long-only 固定切片是否还能 parity
2. 某些差异究竟是 bug，还是 intentional divergence
3. buy/sell side 在 open-only tradability / liquidity 上是否出现：
   - `partial_fill_volume_cap`
   - `no_volume`
4. orderbook spread / depth 的价格差异是否真实存在于 V2 evidence 中
5. V1/V2 是否已经能在最小 `orders/fills/rejections/ledger` 结构化层面对齐
6. 一个最小 multi-symbol `sell A -> buy B` same-day proceeds 链，是否已经能保持 parity

### 3.2 还不能回答

当前 fixed shadow 还不能稳定回答：

1. 更一般的 multi-symbol portfolio 级 buying-power / pending-proceeds 链
2. portfolio policy 对多标的排名、竞争、现金顺序的真实替换风险
3. margin / short / borrow / locate / house-rule 级替换风险
4. GTC / replace / modify / lineage 这类更复杂 control-order 语义在 shadow 场景下的 replace gate
5. forced-closeout / maintenance / house-buffer 组合状态空间
6. corporate action / calendar edge / production IO 边界

所以当前 fixed shadow 的价值是“先把基础 replace risk 解释清楚”，而不是“已经足够代表全系统”。

---

## 4. 为什么现在仍不能替换 V1

原因很明确，而且不是一句“还不够成熟”这么简单。

### 4.1 coverage 边界仍然太窄

当前 fixed shadow 仍然主要是：

- single-symbol 为主，仅新增了 1 个 minimal multi-symbol same-day proceeds slice
- legacy next-open long-only
- fixed deterministic slices

这和真实主项目运行时之间还有很大距离。

### 4.2 已覆盖的是高信号切片，不是全局行为

现在覆盖的是“替换最容易出问题、也最值得先固定”的部分，例如：

- spread/depth 价格差异
- volume / zero-volume tradability
- minimal structured broker facts
- 1 个 multi-symbol same-day proceeds parity slice

但这不代表 portfolio-level、margin-level、house-rule-level 的替换风险已经被收口。

### 4.3 supporting shadow 线并不等于 rollout gate 已打开

当前这条线的目标一直是：

- 提高可解释性
- 冻结差异
- 收口 replace-gate 盲区

而不是：

- 直接接主项目默认入口
- 做 rollout/cutover
- 把 V2 宣布为现成替代品

---

## 5. 为什么 `Phase 4` 仍继续 deferred

当前仍然不应该主动重开 `Phase 4`，原因是：

1. 当前 shadow 还没有暴露必须由 forced-closeout / house-rule 才能解释的新 diff
2. 如果现在主动扩大状态空间，会把 attention 从高价值 fixed evidence 上分散出去
3. 当前收益最高的路线仍然是：
   - 用更少的 fixed cases
   - 补更高信号的 evidence
   - 让 replace-gate 判断边界越来越清晰

所以 `Phase 4 deferred` 不是“永远不做”，而是：

- 只有当 shadow diff 真给出证据时才做

---

## 6. 当前建议的后续顺序

1. 继续保持 `Phase 4` deferred
2. fixed shadow 后续只再补 1-2 个真实高信号 case
3. 优先补“当前 assessment 明确指出的 replace blind spot”，而不是为了扩 case 数量而扩
4. 在 fixed shadow 边界足够清晰后，再决定是否写更正式的 adapter gate / rollout gate 文档

---

## 7. 阶段判断

当前阶段判断可以压缩成一句话：

**V2 当前已经足够成熟，作为 fixed-slice shadow replace-gate diagnostics 使用；但还远不够成熟，直接替换 V1 主链。**

这是一个“诊断器已成熟、替代品未成熟”的阶段。
