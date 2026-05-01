# Engine V2 shadow replace-gate 阶段判断

**文档状态**: historical assessment
**创建日期**: 2026-04-08
**判断对象**: `projects/engine_v2/` 当前 fixed shadow suite（截至 117-case 阶段）
**结论级别**: stage assessment / not a rollout approval

---

## 1. 当前结论

当前结论可以直接写清楚：

1. V2 的 repo-local fixed shadow 已经足够成熟，可以作为 **replace-gate 诊断器** 使用
2. 但 V2 **仍不够成熟直接替换 V1 主链**
3. 原因不是核心执行完全不可用，而是当前 shadow 覆盖边界仍然太窄：
   - 虽然现在已经有 52 个高信号 expected-parity slices，但仍只是 fixed evidence，不是 runtime surface
   - 仍主要是 legacy next-open long-only
   - 仍主要是 fixed slices，而不是 portfolio-level runtime

换句话说：

- “能不能帮助判断哪里会替换出问题” -> 现在已经可以
- “能不能直接 cut over 替换 V1” -> 现在还不可以

---

## 2. 当前 fixed shadow 已覆盖什么

截至当前，fixed shadow suite 已扩到：

- `case_count = 117`
- `expected_parity = 52`
- `intentional_divergence = 65`

### 2.1 parity 已覆盖

当前已稳定冻结：

- legacy next-open hold parity
- legacy next-open round-trip parity
- neutral orderbook round-trip parity
- multi-symbol same-day proceeds rotation parity
- legacy trade_function exact-order same-day proceeds round-trip parity
- legacy trade_function exact-order rank-competition round-trip parity
- legacy trade_function exact-order buy-side open-only volume-cap hold parity
- legacy trade_function exact-order sell-side open-only volume-cap round-trip parity
- multi-order same-day cash-chain partial-fill parity
- multi-symbol rank-competition parity
- shared bar liquidity queue parity
- sell-side position-limit partial-fill parity
- GTC resting-priority queue parity
- GTC replacement-leaf priority-reset parity
- GTC cancel-acknowledged parity
- GTC modify-in-place parity
- GTC modify-replace-cancel-same-day parity
- GTC replace-modify-cancel-residual parity
- GTC replace-cancel-stale-root-rejected parity
- GTC replace-cancel-stale-root-replace-rejected parity
- GTC replace-cancel-incompatible-stale-root-replace-rejected parity
- GTC post-cancel-future-target-cancel-rejected parity
- GTC post-cancel-future-target-modify-rejected parity
- GTC post-cancel-future-target-replace-rejected parity
- GTC post-cancel-future-unsupported-target-cancel-rejected parity
- GTC post-cancel-future-incompatible-target-replace-rejected parity
- GTC post-cancel-future-incompatible-target-modify-rejected parity
- GTC post-cancel-future-unsupported-incompatible-target-cancel-rejected parity
- GTC post-cancel-future-unsupported-incompatible-target-modify-rejected parity
- GTC post-cancel-future-unsupported-incompatible-target-replace-rejected parity
- GTC post-cancel-missing-target-cancel-rejected parity
- GTC post-cancel-missing-target-modify-rejected parity
- GTC post-cancel-missing-target-replace-rejected parity
- GTC post-cancel-unsupported-target-cancel-rejected parity
- GTC post-cancel-unsupported-target-modify-rejected parity
- GTC post-cancel-unsupported-target-replace-rejected parity
- GTC replace-modify-cancel-inactive-leaf-rejected parity
- GTC replace-modify-cancel-inactive-leaf-replace-rejected parity
- GTC replace-then-cancel-new-leaf parity
- GTC multi-modify-then-cancel parity
- GTC stale-cancel-ignored parity
- GTC stale-competing-replace-ignored parity
- GTC stale-modify-ignored parity
- GTC multi-replace-chain parity
- GTC modify-then-replace-same-day parity
- GTC replace-modify-residual parity

这说明 V2 在最基础的 next-open long-only 固定切片上，已经能和 V1 保持最小 summary / curve / structured facts 对照；而且 fixed shadow 现在已经不再只靠单一 portfolio slice、单一 execution guardrail slice，或只补 queue/control-order/control-event/control-runtime/stale-lineage-ignore/lineage-runtime 而缺 post-cancel target-resolution / terminal target-boundary / terminal target-precedence / terminal target-kind / terminal crossover / terminal multi-branch / terminal action-matrix closure / pure future-target action-matrix / higher-order multi-branch action-matrix 的状态来代表 replace risk。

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
- buy-side `IOC` not-marketable expiry
- sell-side `IOC` not-marketable expiry
- buy-side `DAY` not-marketable expiry
- sell-side `DAY` not-marketable expiry
- run-end `pending_proceeds` carry
- multi-symbol same-day proceeds run-end cash split
- legacy trade_function adapter-generated multi-symbol same-day proceeds run-end cash split
- settlement-lag two-day carry + later settlement convergence
- multi-symbol same-day proceeds settlement-lag runtime divergence + final convergence
- multi-symbol same-day proceeds partial-reuse settlement-mix divergence + final convergence
- multi-symbol same-day proceeds partial-reuse mixed-source reentry divergence + final convergence
- multi-symbol same-day proceeds partial-reuse settled-cash precedence divergence + final convergence
- same-day multi-order funding-chain divergence + final convergence
- multi-symbol top_n same-day funding-chain divergence + final convergence
- legacy trade_function adapter-generated top_n same-day funding-chain divergence + final convergence
- legacy trade_function exact-order top_n same-day funding-chain divergence + final convergence
- multi-symbol same-day proceeds pending-bucket-order divergence + final convergence
- legacy trade_function adapter-generated same-day proceeds pending-bucket-order divergence + final convergence
- legacy trade_function adapter-generated same-day proceeds partial-reuse settled-cash-precedence divergence + final convergence
- legacy trade_function exact-order pending-bucket-order divergence + final convergence
- legacy trade_function exact-order settled-cash-precedence divergence + final convergence
- legacy trade_function exact-order partial-reuse settlement-mix divergence + final convergence
- legacy trade_function exact-order partial-reuse mixed-source reentry divergence + final convergence
- legacy trade_function exact-order single-symbol run-end pending-proceeds carry divergence
- legacy trade_function exact-order single-symbol settlement-lag two-day carry + later settlement convergence
- legacy trade_function exact-order same-day proceeds run-end carry divergence
- legacy trade_function exact-order settlement-lag runtime divergence + final convergence
- legacy trade_function exact-order FOK insufficient-depth expiry
- legacy trade_function exact-order later-bar GTC resting-limit cross
- legacy trade_function exact-order buy-side limit IOC ask-side expiry
- legacy trade_function exact-order sell-side limit DAY bid-side expiry
- legacy trade_function exact-order buy-side zero-volume hold divergence
- legacy trade_function exact-order sell-side zero-volume round-trip divergence
- legacy trade_function exact-order ask-spread cash-limit partial-fill hold divergence
- legacy trade_function exact-order sell-side bid-depth VWAP round-trip divergence
- legacy trade_function exact-order bid/ask round-trip spread divergence
- legacy trade_function exact-order buy-side depth VWAP hold divergence
- legacy trade_function adapter-generated same-day proceeds settlement-lag runtime divergence + final convergence
- legacy trade_function adapter-generated same-day proceeds partial-reuse settlement-mix runtime divergence + final convergence
- legacy trade_function adapter-generated same-day proceeds partial-reuse mixed-source reentry divergence + final convergence
- legacy trade_function adapter-generated ask-spread cash-limit partial-fill hold divergence
- legacy trade_function adapter-generated buy open-only volume-cap partial-fill hold divergence
- legacy trade_function adapter-generated buy zero-volume hold divergence
- legacy trade_function adapter-generated sell bid-depth VWAP round-trip divergence
- legacy trade_function adapter-generated sell open-only volume-cap partial-exit divergence
- legacy trade_function adapter-generated sell zero-volume round-trip divergence
- legacy trade_function adapter-generated buy-side pure ask-depth VWAP hold divergence
- legacy trade_function adapter-generated symmetric bid/ask round-trip spread divergence
- legacy trade_function adapter-generated single-symbol hold parity
- legacy trade_function adapter-generated neutral bid/ask round-trip parity
- legacy trade_function adapter-generated multi-symbol same-day proceeds round-trip parity
- legacy trade_function adapter-generated single-symbol open-only round-trip parity
- legacy trade_function adapter-generated multi-symbol rank-competition round-trip parity
- legacy trade_function adapter-generated FOK insufficient-depth expiry
- legacy trade_function adapter-generated later-bar GTC resting-limit cross
- legacy trade_function adapter-generated buy-side limit IOC not-marketable expiry
- legacy trade_function adapter-generated sell-side limit DAY not-marketable expiry
- `FOK` insufficient-depth full-or-kill expiry
- later-bar `GTC` resting-limit cross

这说明 V2 当前已经不再只是“可能和 V1 不一样”，而是能把一批关键差异固定为：

- 已知理由
- 已知证据
- 已知 suite-level reason summary

### 2.3 structured bridge 已覆盖

当前 repo-local V1 shadow bridge 已经具备最小结构化：

- `orders`
- `fills`
- `events`
- `rejections`
- `ledger`
- shared adapter-generated signal path：V1 侧与 V2 request 现都能复用 legacy adapter 输入，manifest 也会显式记录 `signal_input_mode`、`raw_signal_count` 与有效 `signal_count`
- single-symbol legacy `trade_function(df)` shadow case 现不再错误退回 raw-frame single-stock bridge，也不再被粗暴改写成 broker `next_open` 卖出语义；当前边界已收口为：single-symbol legacy trade_function 先重建 effective signal，再保留旧单标的 `backtest_results(..., sell_timing="signal_close")` 语义，而 multi-symbol legacy trade_function 继续走 broker bridge
- shared adapter-generated signal path 现也已在 benign surface 上冻结 3 条 fixed evidence：single-symbol hold、neutral bid/ask round-trip 与 multi-symbol same-day proceeds round-trip 都能在 raw frame 不再预写 `direction/score` 时继续保持 parity
- shared adapter-generated signal path 现也已把 remaining non-fixed open-only parity base case 收口为 fixed evidence：single-symbol open-only round-trip 与 multi-symbol rank-competition round-trip 也都能在 raw frame 不再预写 `direction/score` 时继续保持 parity
- shared adapter-generated signal path 现也已把最小 order intent runtime bridge 接通：legacy `trade_function(df)` 输出除 `direction/score` 之外，也能把 `requested_order_type / requested_time_in_force / requested_limit_price` 带入 V2 订单层，因此 adapter-generated FOK 与 resting GTC runtime branch 不再只能靠 `fixed_orders` 覆盖
- shared adapter-generated signal path 现也已开始具备 side-specific immediate-expiry 证据：buy-side `limit + IOC` ask-side expiry 与 sell-side `limit + DAY` bid-side expiry 现都已能通过 real legacy adapter 输入稳定冻结，因此 order-intent bridge 已不再只覆盖 buy-side non-immediate branch
- shared adapter-generated signal path 现也已开始具备更一般 exact-order funding-source 证据：policy-generated case materialize 后可通过 `requested_quantity + requested_order_sequence` 反向注入 legacy hint frame，V1 则继续走 repo-local `fixed_orders_from_signal_hints` bridge，因此 pending-bucket release-order 与 settled-cash precedence blind spot 已不再依赖 `top_n` sizing 才能稳定暴露
- shared adapter-generated signal path 现也已开始具备更一般 exact-order settlement-runtime、mixed-source reentry 与 terminal run-end carry 证据：同一条 exact-order hint bridge 现在既能把 partial-reuse settlement-mix 与 settlement-lag carry blind spot 一直投影到后续 ledger row，也能把 later CCC buy 对 `settled_cash + pending_proceeds` 的联合消费，以及 final BBB sell 后 terminal `cash = 0 + pending_proceeds > 0 + buying_power > 0` 的 cash split 一起稳定冻结下来，因此 exact-order bridge 已不再只证明 fill-time funding source、静态 settlement projection 或中途 mixed-source consumption，也开始证明 downstream terminal carry
- shared adapter-generated signal path 现也已开始具备 exact-order benign parity surface 证据：同一条 exact-order hint bridge 现在不只会把 pending-bucket-order / settled-cash-precedence / settlement-runtime / mixed-source reentry / run-end carry 这类 blind spot 稳定投影出来，也已能在 same-day proceeds round-trip base case 上继续保持 `expected_parity + match`，因此 exact-order bridge 不再只是“只会暴露 divergence 的桥”，也开始证明“不会把 benign surface 误伤成伪 diff 的桥”。
- shared adapter-generated signal path 现也已进一步把 exact-order benign parity surface 推进到 rank-competition candidate-filter 边界：当 raw frame 仍保留 loser candidate rows 时，policy-generated exact-order hint bridge 现在会先清空原始 signal hints，再只注入 materialized winner order stream，因此 real legacy `trade_function(df)` exact-order rank-competition slice 也已稳定冻结为“只成交 AAA、不泄漏 BBB”的 `expected_parity + match`，这说明 exact-order bridge 已不只对 same-day proceeds benign，也对 policy-resolved candidate filtering benign。
- shared adapter-generated signal path 现也已开始具备 exact-order minimum order-intent runtime fidelity：policy-generated exact-order case 在 materialize 后再反向注入 legacy hint frame 时，`requested_order_type / requested_time_in_force / requested_limit_price` 也会继续落回 runtime，因此 real legacy `trade_function(df)` exact-order `FOK` 与 resting `GTC` branch 已不再只证明 `requested_quantity / requested_order_sequence` continuity，也开始证明 exact-order hint bridge 不会把 order-intent runtime 降级回默认 market/DAY。
- shared adapter-generated signal path 现也已把 exact-order minimum order-intent runtime fidelity 继续推进到 side-specific limit-marketability runtime fidelity：同一条 policy-generated exact-order hint bridge 现在不仅保留 keyword-level `limit / ioc / day` intent，也会继续把 buy-side `limit + IOC` ask-side expiry 与 sell-side `limit + DAY` bid-side expiry 投影到 runtime，因此 real legacy `trade_function(df)` exact-order path 已能稳定冻结 `ioc_expired + reference_price_source = ask_price` 与 `limit_not_reached + reference_price_source = bid_price`，而不会在 hint bridge 上退化回 legacy open-price fill。
- shared adapter-generated signal path 现也已把 exact-order side-specific limit-marketability runtime fidelity 继续推进到 pure orderbook price-path runtime fidelity：同一条 policy-generated exact-order hint bridge 现在不仅保留 keyword-level intent 与 ask/bid marketability branch，也会继续把 buy-side ask-spread cash-limit partial fill 与 sell-side bid-depth VWAP exit 投影到 runtime，因此 real legacy `trade_function(df)` exact-order path 已能稳定冻结 ask-side case 的 `reference_price_source = ask_price_1` / `liquidity_pool = ask_depth` / `partial_fill_cash_limit`，以及 sell-side case 的 `reference_price_source = bid_price_1` / `liquidity_pool = bid_depth` / `depth_level_count_consumed = 2`，而不会在 hint bridge 上退化回 legacy open-price fill 或 shallow-price exit。
- shared adapter-generated signal path 现也已把 exact-order pure orderbook price-path runtime fidelity 继续推进到 open-only liquidity 最小闭环：同一条 policy-generated exact-order hint bridge 现在不仅保留 execution path，也已经把 buy-side zero-volume hard rejection、sell-side zero-volume structured rejection、sell-side open-only volume-cap partial-exit parity 与 buy-side open-only volume-cap hold parity 一起冻结下来；这说明 exact-order bridge 现在不只会暴露 remaining `no_volume` blind spot，也开始以 buy/sell × volume-cap/no-volume 的最小闭环证明：不会把 benign open-only liquidity surface 误伤成伪 diff，也不会把 structured rejection surface 压回 legacy baseline。
- shared adapter-generated signal path 现也已把 exact-order side-specific limit-marketability evidence 从 representative pair 推进到最小闭环：同一条 policy-generated exact-order hint bridge 现在不仅冻结 buy-side `limit + IOC` ask-side expiry 与 sell-side `limit + DAY` bid-side expiry，也已经把 buy-side `limit + DAY` ask-side single-bar expiry 与 sell-side `limit + IOC` bid-side immediate expiry 一起冻结下来；这说明 exact-order bridge 在 marketability surface 上已不再只是抽样覆盖，而是开始以 `IOC / DAY x buy / sell` 四象限证明 `reference_price_source`、`observed_price` 与 expiry reason contract 都不会在 hint bridge 上退化。
- shared adapter-generated signal path 现也已把 exact-order pure orderbook price-path evidence 从 representative pair 推进到最小闭环：同一条 policy-generated exact-order hint bridge 现在不仅冻结 buy-side `ask_spread + cash_limit` partial-fill 与 sell-side `bid_depth VWAP` exit，也已经把 buy-side pure `ask_depth` multi-level walking 与 symmetric `ask_price_1 -> bid_price_1` round-trip spread 一起冻结下来；这说明 exact-order bridge 在 pure orderbook price-path surface 上已不再只是抽样覆盖，而是开始以最小 closure 证明更纯的 depth-walk 与 bid/ask reference split 也不会在 hint bridge 上退化。

因此 current shadow diff 已经不再停留在 summary/curve-only，而是具备最小 broker-fact + control-runtime 级比较能力。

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
7. 一个最小 same-day multi-order cash chain，是否会稳定表现为“前序 full fill、后序 partial fill”
8. 同一 signal date 的多 symbol top_n slot competition，是否会只让高分候选成交、让低分候选稳定不成交
9. 同一 execution bar 的多订单是否会按 queue sequence 顺序消耗共享流动性池
10. 卖单请求超过 open long position 时，是否会稳定表现为 partial exit + `partial_fill_position_limit`
11. older pending GTC 是否会在与 later day order 的同一 execution bar 上保持 queue priority
12. replacement leaf 是否会失去旧 queue age，并在 shared bar liquidity 下落后于更早 resting demand
13. pending GTC cancel request 是否会稳定产生最小 `cancel_acknowledged` event，并把 target order 终止为 `order_cancelled`
14. pending GTC modify request 是否会稳定产生最小 `modify_acknowledged` event，并把新 quantity / limit-price 冻结进 `events` diff
15. same-day replacement 是否会立刻激活新 leaf，并允许更晚 sequence 的同日 cancel 正确 target 这个新 leaf
16. multi-revision modify 是否会保留同一 target identity，并在 later cancel 前冻结正确 fill / event / residual trail
17. stale ancestor cancel request 是否会在 active leaf 仍存在时被稳定 ignore，而不是错误产出 `cancel_acknowledged`
18. competing stale replacement request 是否会被稳定 ignore，而不是错误变成 executable competing leaf
19. stale ancestor modify request 是否会在 active leaf 仍存在时被稳定 ignore，而不是错误产出 `modify_acknowledged`
20. 两步 replacement lineage chain 是否会只保留最后一个 active leaf，并把 earlier root / mid leaf 稳定冻结为 `order_replaced`
21. same-day `modify -> replace` crossover 是否会稳定保留 `modify_acknowledged -> replace_acknowledged` 顺序，并让 replacement terminal facts 继承 modify 后状态
22. `replace -> modify(active leaf)` 之后，later fill / residual 是否仍继续按 lineage-total 口径推进，而不是把 modified leaf 当作全新 reopen quantity
23. same-day `modify -> replace -> cancel(new leaf)` 是否会稳定保留 `modify_acknowledged -> replace_acknowledged -> cancel_acknowledged` 顺序，并让 cancel target 始终落在 replacement leaf
24. `replace -> modify(active leaf) -> cancel` 之后，cancel terminal branch 是否仍继续按 lineage-total residual 口径推进，而不是退回 leaf-local reopen quantity
25. `replace -> cancel(new leaf)` 之后，更晚再来的 stale-root control request 是否会从 stale ignore 正确切换为 `invalid_control_target`
26. `replace -> modify(active leaf) -> cancel` 之后，更晚再来的 leaf-target control request 是否会稳定表现为 inactive-target rejection，而不是 silent no-op 或错误 ack
27. `replace -> cancel(new leaf)` 之后，更晚再来的 stale-root `replace` request 是否也会稳定表现为 inactive-target rejection，而不是又回退成 stale ignore
28. `replace -> modify(active leaf) -> cancel` 之后，更晚再来的 leaf-target `replace` request 是否也会稳定表现为 inactive-target rejection，而不是只在 `modify` action 上成立
29. `replace -> cancel(new leaf)` 之后，更晚再来的 stale-root wrong-side `replace` request 是否会优先表现为 `incompatible_target`，而不是被压扁成 `inactive_target`
30. post-cancel terminal branch 之后，更晚再来的 control request 如果指向一个更晚 sequence 才出现的 target order，是否会优先表现为 `future_target`，而不是被误归因成 `inactive_target`
31. post-cancel terminal branch 之后，更晚再来的 control request 如果指向根本不存在的 target order id，是否会稳定表现为 `missing_target`，而不是 silent no-op、`inactive_target` 或 bridge-specific 异常
32. post-cancel terminal branch 之后，更晚再来的 control request 如果指向一个真实存在但不支持 pending GTC control 的 order，是否会稳定表现为 `unsupported_target`，而不是被压成 `inactive_target` 或直接漏掉 target kind
33. post-cancel terminal branch 之后，更晚再来的 control request 如果指向一个既是 future order、又不支持 pending GTC control 的 target，是否会稳定优先表现为 `unsupported_target`
34. post-cancel terminal branch 之后，更晚再来的 control request 如果指向一个既是 future order、又与 action side 不兼容的 target，是否会稳定优先表现为 `future_target`
35. post-cancel terminal branch 之后，更晚再来的 `modify` request 如果指向一个既是 future order、又与 action side 不兼容的 target，是否也会稳定优先表现为 `future_target`
36. post-cancel terminal branch 之后，更晚再来的 `replace` request 如果指向一个同时满足 future / unsupported / incompatible 的 target，是否会稳定优先表现为 `unsupported_target`
37. post-cancel terminal branch 之后，更晚再来的 `replace` request 如果指向根本不存在的 target order id，是否也会稳定表现为 `missing_target`
38. post-cancel terminal branch 之后，更晚再来的 `modify` request 如果指向一个真实存在但不支持 pending GTC control 的 order，是否也会稳定表现为 `unsupported_target`
39. post-cancel terminal branch 之后，更晚再来的 `modify` request 如果指向根本不存在的 target order id，是否也会稳定表现为 `missing_target`
40. post-cancel terminal branch 之后，更晚再来的 `replace` request 如果指向一个真实存在但不支持 pending GTC control 的 order，是否也会稳定表现为 `unsupported_target`
41. post-cancel terminal branch 之后，更晚再来的 `replace` request 如果指向一个真实存在、同 side、且本次还未引入的 future pending GTC order，是否也会稳定表现为 `future_target`
42. post-cancel terminal branch 之后，更晚再来的 `modify` request 如果指向一个真实存在、同 side、且本次还未引入的 future pending GTC order，是否也会稳定表现为 `future_target`
43. post-cancel terminal branch 之后，更晚再来的 `cancel` request 如果指向一个同时满足 future / unsupported / incompatible 的 target，是否也会稳定优先表现为 `unsupported_target`
44. post-cancel terminal branch 之后，更晚再来的 `modify` request 如果指向一个同时满足 future / unsupported / incompatible 的 target，是否也会稳定优先表现为 `unsupported_target`
45. 一个 buy-side `LIMIT + IOC` 订单在 next-open ask 仍高于 limit 时，是否会稳定表现为 `ioc_expired`，并显式固定 `reference_price_source=ask_price` / `observed_price`，而不是沿 legacy open-price 路径错误成交
46. 一个 sell-side `LIMIT + IOC` 订单在 next-open bid 仍低于 limit 时，是否会稳定表现为 `ioc_expired`，并显式固定 `reference_price_source=bid_price` / `observed_price`，而不是沿 legacy open-price 路径错误成交
47. 一个 `FOK` 买单在 next-open ask depth 不足以整单成交时，是否会稳定表现为“整单不成交 + `fok_expired` rejection”，而不是退化成 legacy partial fill
48. 一个 `LIMIT + GTC` 买单在首个 execution bar 未触发时，是否会稳定保持 resting，直到后续 bar 真正 cross limit 才成交，并把 later-bar fill date / price / attempt count 固定到结构化 runtime evidence
49. 一个 buy-side `LIMIT + DAY` 订单在 next-open ask 仍高于 limit 时，是否会稳定表现为 `limit_not_reached`，并显式固定 `reference_price_source=ask_price` / `observed_price=10.5`，而不是沿 legacy open-price 路径错误成交
50. 一个 sell-side `LIMIT + DAY` 订单在 next-open bid 仍低于 limit 时，是否会稳定表现为 `limit_not_reached`，并显式固定 `reference_price_source=bid_price` / `observed_price=9.5`，而不是沿 legacy open-price 路径错误成交
51. 一个 run-end sell 在 final equity 仍与 V1 保持一致时，V2 是否会稳定把 proceeds 留在 `pending_proceeds`，同时把 `cash` / `available_cash` 保持为 `0`，而不是像 V1 一样直接表现为 settled cash
52. 一个 multi-symbol same-day proceeds rotation 在 `summary / orders / fills` 仍和 V1 保持 parity 时，V2 是否仍会在 run end 把最终卖出 proceeds 留在 `pending_proceeds`，从而让同一 portfolio slice 同时表现为 execution parity 与 cash-runtime divergence
53. 一个 two-day settlement lag round-trip 在 `summary / curve / orders / fills` 仍和 V1 保持 parity 时，V2 是否仍会在多个中间 ledger row 上把 proceeds 保留在 `pending_proceeds`，并在更晚 settlement 日重新并回 `cash`
54. 一个 multi-symbol same-day proceeds rotation 在 `summary / curve / orders / fills` 与 final cash 都重新和 V1 对齐时，V2 是否仍会在中间 ledger rows 上因 settlement lag 持续表现为 `cash=0 + pending_proceeds>0`，直到最后 settlement 日才重新 convergence
55. 一个 multi-symbol same-day proceeds partial-reuse rotation 在 `summary / curve / orders / fills` 与 final cash 都重新和 V1 对齐时，V2 是否仍会在中间 ledger row 上稳定表现为 `cash>0 + pending_proceeds>0` 的 mixed split，而 V1 仍把同一 row 视为 fully settled cash
56. 一个 multi-symbol same-day proceeds partial-reuse rotation 在 post-fill end-state 重新看起来与 V1 对齐时，V2 是否仍会在更晚的 re-entry 买单上显式暴露 `settled_cash_before > 0`、`pending_proceeds_before > 0` 与组合 `buying_power_before`，从而证明 mixed row 不只是静态快照，而是真实驱动后续 funding path
57. 一个 multi-symbol same-day proceeds partial-reuse rotation 在 stacked pending buckets 的总 buying power 看起来仍正确时，V2 是否仍会先消费更早 release 的 pending bucket，并把更晚 settlement 日才释放的剩余 bucket timing 稳定投影到后续 `ledger.cash / pending_proceeds` row
58. 一个 multi-symbol same-day proceeds partial-reuse rotation 在 later buy 只部分消费 mixed funding source 时，V2 是否仍会先消费 `settled_cash`、再保留 `pending_proceeds`，从而把 source precedence 投影到后续 funding shape 与 settlement path
59. 一个 same-day multi-order funding chain 在第一笔 later buy 已把 mixed funding source 改写成新中间态后，第二笔同日更晚 buy 是否仍会继承这条已改写的 funding state，而不是退化回 aggregate buying-power 视角
60. 一个真实 legacy `trade_function(df)` -> `LegacySignalAdapter` 输入驱动的 multi-symbol same-day proceeds partial-reuse rotation，如果 later CCC buy 面前堆叠了多个 pending buckets，V2 是否仍会按 release-date 正确先消费更早 bucket，并把后续 settlement-day `cash / pending_proceeds` timing 稳定投影到 ledger evidence
61. 一个真实 legacy `trade_function(df)` -> `LegacySignalAdapter` 输入驱动的 partial mixed-source buy，如果面前同时存在 `settled_cash + pending_proceeds`，V2 是否仍会先消费 `settled_cash`、再保留较新的 `pending_proceeds`，并把 source precedence 稳定投影到后续 ledger evidence
62. 一个真实 legacy `trade_function(df)` -> `LegacySignalAdapter` 输入驱动的 multi-symbol same-day proceeds rotation，如果 final BBB sell 已经发生且最终 equity 仍会和 V1 重新 convergence，V2 是否仍会在中间 ledger rows 上把 proceeds 保留在 `pending_proceeds`、把 `buying_power` 继续暴露出来，并只在更晚 settlement 日重新并回 `cash`
63. 一个真实 legacy `trade_function(df)` -> `LegacySignalAdapter` 输入驱动的 multi-symbol same-day proceeds partial-reuse rotation，如果 older bucket 已先 settle 成 `cash`、newer bucket 仍留在 `pending_proceeds`，V2 是否仍会在 intermediate ledger row 上稳定表现为 `cash>0 + pending_proceeds>0` 的 mixed settlement-mix runtime，而不是在 adapter-generated 输入下退化为看似 fully settled cash
64. 一个真实 legacy `trade_function(df)` -> `LegacySignalAdapter` 输入驱动的 multi-symbol same-day proceeds partial-reuse rotation，如果更晚 CCC buy 正好同时消费已 settle 的 `cash` 与仍未 settle 的 `pending_proceeds`，V2 是否仍会稳定暴露 `settled_cash_before + pending_proceeds_before + buying_power_before`，并在买后把 mixed source 一起消费为 `0 / 0`
65. 一个真实 legacy `trade_function(df)` -> `LegacySignalAdapter` 输入驱动的 single-symbol hold slice，如果 raw frame 已不再预写 `direction/score`，V2 是否仍会稳定暴露 `ask_price_1` reference-price drift、`ask_depth` liquidity pool、`4 / 1` cash-limit partial fill 与 `partial_fill_cash_limit` rejection，而 V1 是否也能在重建 effective signal 后恢复出 `buy 5 @ 1.0` 与 `end_equity = 6.0` 的旧单标的比较基线，而不是退化成 raw-frame no-op
66. 一个真实 legacy `trade_function(df)` -> `LegacySignalAdapter` 输入驱动的 single-symbol hold slice，如果 blind spot 不落在 ask-side depth/cash-limit，而落在 buy-side open-only volume-cap liquidity cap，V2 是否仍会稳定暴露 `open` reference-price、`volume` liquidity pool、`5 / 5` partial fill 与 `partial_fill_volume_cap` structured rejection，而 V1 是否仍保留旧单标的 `buy 10 @ 1.0` / `end_equity = 20.0` 基线
67. 一个真实 legacy `trade_function(df)` -> `LegacySignalAdapter` 输入驱动的 single-symbol hold slice，如果 blind spot 既不落在 ask-side depth/cash-limit，也不落在 volume-cap partial fill，而是落在 buy-side zero-volume hard rejection，V2 是否仍会稳定暴露 `no_volume`、`reference_price_source = open`、`next_bar_trade_date = 2024-01-03` 与 `lineage_remaining_quantity_before = 1.0`，而 V1 是否仍保留旧单标的 `buy 1 @ 1.0` 基线
68. 一个真实 legacy `trade_function(df)` -> `LegacySignalAdapter` 输入驱动的 single-symbol round-trip slice，如果 blind spot 落在 sell-side exit 而不是 buy-side entry，V2 是否仍会稳定暴露 `bid_price_1` reference-price drift、`bid_depth` liquidity pool、`depth_level_count_consumed >= 2` 与 `sell @ 1.88` 的 VWAP exit evidence，而 V1 是否仍保留旧单标的 `sell @ 1.5` / `end_equity = 15.0` 基线，而不是被 broker `next_open` 语义改写成 `sell @ 2.0`
69. 一个真实 legacy `trade_function(df)` -> `LegacySignalAdapter` 输入驱动的 single-symbol round-trip slice，如果 blind spot 不落在 bid-depth 价格行走，而落在 sell-side open-only liquidity cap，V2 是否仍会稳定暴露 `open` reference-price、`volume` liquidity pool、`5 / 5` partial exit 与 `partial_fill_volume_cap` structured rejection，而 V1 是否仍保留旧单标的 `sell @ 1.5` / `end_equity = 15.0` 基线
70. 一个真实 legacy `trade_function(df)` -> `LegacySignalAdapter` 输入驱动的 single-symbol round-trip slice，如果 blind spot 既不落在 bid-depth 价格行走，也不落在 volume-cap partial exit，而是落在 sell-side zero-volume no-fill rejection，V2 是否仍会稳定暴露 `no_volume`、`reference_price_source = open`、`next_bar_trade_date = 2024-01-05` 与 buy-leg retention evidence，而 V1 是否仍保留旧单标的 `sell @ 1.5` / `end_equity = 15.0` 基线
71. 一个真实 legacy `trade_function(df)` -> `LegacySignalAdapter` 输入驱动的 single-symbol hold parity slice，如果 raw frame 已不再预写 `direction/score`，V1 与 V2 是否仍都会稳定保持 `signal_input_mode = legacy_trade_function`、`raw_signal_count = 0`、`signal_count = 1`、`summary/curve/orders/fills/rejections/ledger = expected_parity + match`，而不是被 shared adapter path 制造新的伪 diff
72. 一个真实 legacy `trade_function(df)` -> `LegacySignalAdapter` 输入驱动的 single-symbol neutral bid/ask round-trip parity slice，如果 buy leg 仍走 `ask_price_1`、sell leg 仍走 `bid_price_1`，V1 与 V2 是否仍都会在 `signal_count = 2` 与 `end_equity = 6.0` 上继续保持 parity，而不是把 benign orderbook surface 误转成 divergence
73. 一个真实 legacy `trade_function(df)` -> `LegacySignalAdapter` 输入驱动的 multi-symbol same-day proceeds round-trip parity slice，如果 raw frame 已不再预写 `direction/score`，V1 与 V2 是否仍都会在 `signal_count = 4`、same-day proceeds reuse 路径与 `end_equity = 1200.0` 上继续保持 parity，而不是只在 blind-spot case 上看起来稳定
74. 一个真实 legacy `trade_function(df)` -> `LegacySignalAdapter` 输入驱动的 single-symbol open-only round-trip parity slice，如果 raw frame 已不再预写 `direction/score`，V1 与 V2 是否仍都会在 `signal_count = 2`、`directions = [buy, sell]` 与 `end_equity = 1.2` 上继续保持 parity，而不是把最基础 open-only round-trip benign surface 误伤成 divergence
75. 一个真实 legacy `trade_function(df)` -> `LegacySignalAdapter` 输入驱动的 multi-symbol rank-competition round-trip parity slice，如果两个 buy candidate 在同一 signal date 竞争同一 `top_n` slot，V1 与 V2 是否仍都会在 `signal_count = 3`、只让高分 AAA 成交与 `end_equity = 1200.0` 上继续保持 parity，而不是在 adapter-generated 输入下把 slot competition 稳定性打破
76. 一个真实 legacy `trade_function(df)` -> `LegacySignalAdapter` 输入驱动的 exact-order same-day proceeds round-trip parity slice，如果 raw frame 只通过 `requested_quantity / requested_order_sequence` hints 显式固定 legacy 侧 order stream，而不再依赖 `top_n` sizing，V1 与 V2 是否仍都会在 `signal_count = 4`、`requested_quantity_count = 4`、`requested_order_sequence_count = 4`、same-day proceeds reuse 路径与 `end_equity = 1200.0` 上继续保持 parity，而不是只在 exact-order blind-spot case 上看起来成立
77. 一个真实 legacy `trade_function(df)` -> `LegacySignalAdapter` 输入驱动的 exact-order rank-competition round-trip parity slice，如果 raw frame 仍保留同日 AAA/BBB 两个 buy candidate rows、但 policy-generated exact-order hints 只 materialize winner AAA stream，V1 与 V2 是否仍都会在 `signal_count = 2`、`requested_quantity_count = 2`、`requested_order_sequence_count = 2`、`fills = [AAA.SZ, AAA.SZ]` 与 `comparison_type = expected_parity` 上继续保持一致，而不会把 loser BBB candidate 泄漏回 runtime
78. 一个真实 legacy `trade_function(df)` -> `LegacySignalAdapter` 输入驱动的 exact-order FOK insufficient-depth divergence slice，如果 policy-generated exact-order stream 不只回灌 `requested_quantity / requested_order_sequence`，也继续回灌 `requested_order_type = market` 与 `requested_time_in_force = fok`，V1 与 V2 是否仍会分别稳定落到 legacy fill 与 `fok_expired` / `max_fillable_quantity = 4.0` 的 intentional divergence，而不是在 exact-order hint bridge 上退化回普通 `DAY` 路径
79. 一个真实 legacy `trade_function(df)` -> `LegacySignalAdapter` 输入驱动的 exact-order limit GTC later-bar cross divergence slice，如果 policy-generated exact-order stream 继续回灌 `requested_order_type = limit`、`requested_time_in_force = gtc` 与 `requested_limit_price = 10.0`，V1 与 V2 是否仍会分别稳定落到 legacy same-bar fill 与 V2 `trade_date = 2024-01-04` / `is_resting_order = True` / `execution_attempt_count = 2` 的 intentional divergence，而不是在 exact-order hint bridge 上把 resting limit intent 丢失掉
80. 一个真实 legacy `trade_function(df)` -> `LegacySignalAdapter` 输入驱动的 exact-order buy-side `limit + IOC` not-marketable divergence slice，如果 policy-generated exact-order stream 继续回灌 `requested_order_type = limit`、`requested_time_in_force = ioc` 与 `requested_limit_price = 10.0`，V1 与 V2 是否仍会分别稳定落到 legacy next-open fill 与 V2 `ioc_expired` / `reference_price_source = ask_price` / `observed_price = 10.5` 的 intentional divergence，而不是在 exact-order hint bridge 上把 ask-side marketability branch 丢失掉
81. 一个真实 legacy `trade_function(df)` -> `LegacySignalAdapter` 输入驱动的 exact-order sell-side `limit + DAY` not-marketable divergence slice，如果 policy-generated exact-order stream 继续回灌 `requested_order_type = limit`、`requested_time_in_force = day` 与 `requested_limit_price = 10.0`，V1 与 V2 是否仍会分别稳定落到 legacy same-bar exit 与 V2 `limit_not_reached` / `reference_price_source = bid_price` / `observed_price = 9.5` 的 intentional divergence，而不是在 exact-order hint bridge 上把 bid-side marketability branch 丢失掉
82. 一个真实 legacy `trade_function(df)` -> `LegacySignalAdapter` 输入驱动的 exact-order ask-spread cash-limit partial-fill hold divergence slice，如果 policy-generated exact-order stream 继续只回灌 `market + day` exact-order hints、而不再依赖 raw frame 预写 `direction/score`，V1 与 V2 是否仍会分别稳定落到 legacy `5 @ 1.0` fill 与 V2 `4 @ 1.1` / `reference_price_source = ask_price_1` / `liquidity_pool = ask_depth` / `partial_fill_cash_limit` 的 intentional divergence，而不是在 exact-order hint bridge 上退化回默认 open-price buy
83. 一个真实 legacy `trade_function(df)` -> `LegacySignalAdapter` 输入驱动的 exact-order sell-side bid-depth VWAP round-trip divergence slice，如果 policy-generated exact-order stream 继续只回灌两笔 `market + day` exact-order hints、而不再依赖 raw frame 预写 `direction/score`，V1 与 V2 是否仍会分别稳定落到 legacy `sell 10 @ 2.0` 与 V2 `sell 10 @ 1.88` / `reference_price_source = bid_price_1` / `liquidity_pool = bid_depth` / `depth_level_count_consumed = 2` 的 intentional divergence，而不是在 exact-order hint bridge 上把 bid-depth VWAP exit 压扁成浅盘口成交
84. 一个真实 legacy `trade_function(df)` -> `LegacySignalAdapter` 输入驱动的 exact-order buy-side zero-volume hold divergence slice，如果 policy-generated exact-order stream 继续只回灌一笔 `market + day` exact-order hint、而不再依赖 raw frame 预写 `direction/score`，V1 与 V2 是否仍会分别稳定落到 V1 fixed-order baseline 的 `partial_fill_volume_cap` 与 V2 `no_volume` / `reference_price_source = open` / `next_bar_trade_date = 2024-01-03` 的 intentional divergence，而不是在 exact-order hint bridge 上把 hard rejection surface 压回默认 open-only fill baseline
85. 一个真实 legacy `trade_function(df)` -> `LegacySignalAdapter` 输入驱动的 exact-order sell-side open-only volume-cap round-trip parity slice，如果 policy-generated exact-order stream 继续只回灌两笔 `market + day` exact-order hints、而不再依赖 raw frame 预写 `direction/score`，V1 与 V2 是否仍都会稳定落到 `buy 10 @ 1.0 -> sell 5 @ 2.0`、`partial_fill_volume_cap` 与 `end_equity = 20.0` 的 `expected_parity + match`，而不是在 exact-order hint bridge 上把 benign sell-side liquidity guardrail 误伤成新的伪 diff

### 3.2 还不能回答

当前 fixed shadow 还不能稳定回答：

1. 52 个 fixed expected-parity slices 仍主要是 fixed evidence，而不是更广的 runtime surface
2. 更完整的 cash/runtime matrix，而不只是当前这批 fixed evidence（single-symbol run-end `pending_proceeds` carry、multi-symbol same-day proceeds run-end cash split、legacy trade_function adapter-generated multi-symbol same-day proceeds run-end cash split、single-symbol settlement-lag two-day carry + later settlement convergence、multi-symbol same-day proceeds settlement-lag runtime divergence + final convergence、multi-symbol same-day proceeds partial-reuse settlement-mix divergence + final convergence、multi-symbol same-day proceeds partial-reuse mixed-source reentry divergence + final convergence、multi-symbol same-day proceeds partial-reuse settled-cash precedence divergence + final convergence、same-day multi-order funding-chain divergence + final convergence、legacy trade_function adapter-generated same-day multi-order funding-chain divergence + final convergence、multi-symbol top_n same-day funding-chain divergence + final convergence、legacy trade_function adapter-generated top_n same-day funding-chain divergence + final convergence、legacy trade_function exact-order top_n same-day funding-chain divergence + final convergence、multi-symbol same-day proceeds partial-reuse pending-bucket-order divergence + final convergence、legacy trade_function adapter-generated same-day proceeds pending-bucket-order divergence + final convergence、legacy trade_function adapter-generated same-day proceeds partial-reuse settled-cash-precedence divergence + final convergence、legacy trade_function exact-order same-day proceeds pending-bucket-order divergence + final convergence、legacy trade_function exact-order same-day proceeds partial-reuse settled-cash-precedence divergence + final convergence、legacy trade_function exact-order same-day proceeds partial-reuse settlement-mix divergence + final convergence、legacy trade_function exact-order same-day proceeds partial-reuse mixed-source reentry divergence + final convergence、legacy trade_function exact-order same-day proceeds run-end carry divergence、legacy trade_function exact-order same-day proceeds settlement-lag runtime divergence + final convergence、legacy trade_function adapter-generated same-day proceeds settlement-lag runtime divergence + final convergence、legacy trade_function adapter-generated same-day proceeds partial-reuse settlement-mix runtime divergence + final convergence、legacy trade_function adapter-generated same-day proceeds partial-reuse mixed-source reentry divergence + final convergence、legacy trade_function adapter-generated ask-spread cash-limit partial-fill hold divergence、legacy trade_function adapter-generated buy open-only volume-cap partial-fill hold divergence、legacy trade_function adapter-generated buy zero-volume hold divergence、legacy trade_function adapter-generated sell bid-depth VWAP round-trip divergence、legacy trade_function adapter-generated sell open-only volume-cap partial-exit divergence，以及 legacy trade_function adapter-generated sell zero-volume round-trip divergence）；尤其 suite-wide `ledger.cash` parity 目前仍不能直接提升为固定合同
3. margin / short / borrow / locate / house-rule 级替换风险
4. 更深的 terminal lineage target-resolution blind spot，尤其更复杂四段式或更高阶的 `future / incompatible / missing / unsupported` crossover，或超出当前 pure `future / missing / unsupported` 闭环之外的更一般 target-kind × action matrix 在 shadow 场景下的 replace gate
5. forced-closeout / maintenance / house-buffer 组合状态空间
6. corporate action / calendar edge / production IO 边界

所以当前 fixed shadow 的价值是“先把基础 replace risk 解释清楚”，而不是“已经足够代表全系统”。

---

## 4. 为什么现在仍不能替换 V1

原因很明确，而且不是一句“还不够成熟”这么简单。

### 4.1 coverage 边界仍然太窄

当前 fixed shadow 虽然已经补到 40 个高信号 parity blind-spot slices，但整体仍然主要是：

- legacy next-open long-only
- fixed deterministic slices
- repo-local diagnostics evidence

这和真实主项目运行时之间还有很大距离。

### 4.2 已覆盖的是高信号切片，不是全局行为

现在覆盖的是“替换最容易出问题、也最值得先固定”的部分，例如：

- spread/depth 价格差异
- volume / zero-volume tradability
- minimal structured broker facts
- multi-symbol same-day proceeds parity
- same-day multi-order cash-chain partial fill parity
- top_n rank competition parity
- shared bar liquidity queue parity
- sell-side position-limit partial fill parity
- GTC resting-priority queue parity
- GTC replacement-leaf priority-reset parity
- GTC cancel-acknowledged parity
- GTC modify-in-place parity
- GTC modify-replace-cancel-same-day parity
- GTC replace-modify-cancel-residual parity
- GTC replace-cancel-stale-root-rejected parity
- GTC replace-cancel-stale-root-replace-rejected parity
- GTC replace-cancel-incompatible-stale-root-replace-rejected parity
- GTC post-cancel-future-target-cancel-rejected parity
- GTC post-cancel-future-target-modify-rejected parity
- GTC post-cancel-future-target-replace-rejected parity
- GTC post-cancel-future-unsupported-target-cancel-rejected parity
- GTC post-cancel-future-incompatible-target-replace-rejected parity
- GTC post-cancel-future-incompatible-target-modify-rejected parity
- GTC post-cancel-future-unsupported-incompatible-target-cancel-rejected parity
- GTC post-cancel-future-unsupported-incompatible-target-modify-rejected parity
- GTC post-cancel-future-unsupported-incompatible-target-replace-rejected parity
- GTC post-cancel-missing-target-cancel-rejected parity
- GTC post-cancel-missing-target-modify-rejected parity
- GTC post-cancel-missing-target-replace-rejected parity
- GTC post-cancel-unsupported-target-cancel-rejected parity
- GTC post-cancel-unsupported-target-modify-rejected parity
- GTC post-cancel-unsupported-target-replace-rejected parity
- GTC replace-modify-cancel-inactive-leaf-rejected parity
- GTC replace-modify-cancel-inactive-leaf-replace-rejected parity
- GTC replace-then-cancel-new-leaf parity
- GTC multi-modify-then-cancel parity
- GTC stale-cancel-ignored parity
- GTC stale-competing-replace-ignored parity
- GTC stale-modify-ignored parity
- GTC multi-replace-chain parity
- GTC modify-then-replace-same-day parity
- GTC replace-modify-residual parity
- buy-side `IOC` immediate expiry runtime divergence
- sell-side `IOC` immediate expiry runtime divergence
- buy-side `DAY` immediate expiry runtime divergence
- sell-side `DAY` immediate expiry runtime divergence
- run-end `pending_proceeds` carry cash-runtime divergence
- multi-symbol same-day proceeds run-end cash-runtime divergence
- legacy trade_function adapter-generated multi-symbol same-day proceeds run-end cash-runtime divergence
- settlement-lag two-day carry + later settlement convergence
- multi-symbol same-day proceeds settlement-lag runtime divergence + final convergence
- multi-symbol same-day proceeds partial-reuse settlement-mix divergence + final convergence
- multi-symbol same-day proceeds partial-reuse mixed-source reentry divergence + final convergence
- multi-symbol same-day proceeds partial-reuse settled-cash precedence divergence + final convergence
- same-day multi-order funding-chain divergence + final convergence
- multi-symbol same-day proceeds partial-reuse pending-bucket-order divergence + final convergence
- legacy trade_function adapter-generated same-day proceeds pending-bucket-order divergence + final convergence
- legacy trade_function adapter-generated same-day proceeds partial-reuse settled-cash-precedence divergence + final convergence
- legacy trade_function adapter-generated same-day proceeds settlement-lag runtime divergence + final convergence
- legacy trade_function adapter-generated same-day proceeds partial-reuse settlement-mix runtime divergence + final convergence
- legacy trade_function adapter-generated same-day proceeds partial-reuse mixed-source reentry divergence + final convergence
- legacy trade_function adapter-generated ask-spread cash-limit partial-fill hold divergence
- `FOK` full-or-kill expiry runtime divergence
- later-bar `GTC` resting-limit cross runtime divergence

但这不代表 portfolio runtime、margin-level、house-rule-level 的替换风险已经被收口。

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

## 5.5 压缩版 gap checklist

### 已冻结

- mixed funding source 会不会被 later buy 真实消费
- multiple pending buckets 会不会按 `release_date` 顺序被消费
- partial mixed-source buy 会不会先消费 `settled_cash`，再保留 `pending_proceeds`
- 同一 execution day 上第二个更晚 order 会不会继承前序 order 已改写后的 funding state
- 真实 `TopNEqualWeightPortfolioPolicy` 生成的第二个同日 later buy 会不会继承前序 buy 已改写后的 funding state
- 真实 legacy `trade_function(df)` -> `LegacySignalAdapter` exact-order 输入下，policy-materialized 的第二个 top_n 同日 later buy 会不会仍继承前序 buy 已改写后的 funding state
- 真实 legacy `trade_function(df)` -> `LegacySignalAdapter` 输入下，stacked pending buckets 会不会仍按 `release_date` 顺序被 later buy 正确消费
- 真实 legacy `trade_function(df)` -> `LegacySignalAdapter` 输入下，partial mixed-source buy 会不会仍先消费 `settled_cash`、再保留较新的 `pending_proceeds`
- 真实 legacy `trade_function(df)` -> `LegacySignalAdapter` 输入下，multi-symbol same-day proceeds rotation 的 final run end 会不会仍稳定表现为 `cash=0 + pending_proceeds>0 + buying_power>0` 的 cash split
- 真实 legacy `trade_function(df)` -> `LegacySignalAdapter` 输入下，final sell proceeds 会不会仍跨中间 ledger rows 保留在 `pending_proceeds` 并在更晚 settlement 日重新 convergence
- 真实 legacy `trade_function(df)` -> `LegacySignalAdapter` 输入下，partial-reuse 后的 intermediate mixed row 会不会仍稳定表现为 `cash>0 + pending_proceeds>0`
- 真实 legacy `trade_function(df)` -> `LegacySignalAdapter` 输入下，更晚 reentry buy 会不会仍真实消费 `settled_cash + pending_proceeds` 并把 mixed-source funding path 稳定投影出来
- 真实 legacy `trade_function(df)` -> `LegacySignalAdapter` 输入下，single-symbol ask-spread cash-limit hold slice 会不会仍稳定暴露 `ask_price_1` / `ask_depth` / `partial_fill_cash_limit`，且 V1 不会因 raw frame 已清空 `direction/score` 而错误退化成 no-op
- 真实 legacy `trade_function(df)` -> `LegacySignalAdapter` 输入下，single-symbol buy open-only volume-cap hold slice 会不会仍稳定暴露 `open` / `volume` / `5 / 5` partial fill 与 `partial_fill_volume_cap`，且 V1 仍保留旧单标的 `buy 10 @ 1.0` 基线
- 真实 legacy `trade_function(df)` -> `LegacySignalAdapter` 输入下，single-symbol buy zero-volume hold slice 会不会仍稳定暴露 `no_volume` / `reference_price_source = open` / `next_bar_trade_date = 2024-01-03`，且 V1 仍保留旧单标的 `buy 1 @ 1.0` 基线
- 真实 legacy `trade_function(df)` -> `LegacySignalAdapter` 输入下，single-symbol sell bid-depth round-trip slice 会不会仍稳定暴露 `bid_price_1` / `bid_depth` / `depth_level_count_consumed >= 2`，且 V1 不会被错误改写成 broker `next_open` 卖出语义
- 真实 legacy `trade_function(df)` -> `LegacySignalAdapter` 输入下，single-symbol sell open-only volume-cap round-trip slice 会不会仍稳定暴露 `open` / `volume` / `5 / 5` partial exit 与 `partial_fill_volume_cap`，且 V1 仍保留旧单标的 `signal_close` 卖出基线
- 真实 legacy `trade_function(df)` -> `LegacySignalAdapter` 输入下，single-symbol sell zero-volume round-trip slice 会不会仍稳定暴露 `no_volume` / buy-leg retention / `reference_price_source = open`，且 V1 仍保留旧单标的 `signal_close` 卖出基线
- 真实 legacy `trade_function(df)` -> `LegacySignalAdapter` 输入下，single-symbol buy-side pure ask-depth VWAP hold slice 会不会仍稳定暴露 `ask_depth` / `depth_level_count_consumed >= 2`，且 V1 仍保留旧单标的 `buy 6.4 @ 1.0` 基线
- 真实 legacy `trade_function(df)` -> `LegacySignalAdapter` 输入下，single-symbol symmetric bid/ask round-trip slice 会不会仍稳定暴露 `ask_price_1 -> bid_price_1` reference split，且 V1 仍保留旧单标的 `buy 5.25 @ 1.0 -> sell 5.25 @ 1.2` 基线

### 仍未冻结

- suite-wide runtime parity matrix（尤其 `ledger.cash` 与更一般 intermediate ledger rows）
- margin / short / borrow / house-rule / production IO 边界

## 6. 当前建议的后续顺序

1. 继续保持 `Phase 4` deferred
2. fixed shadow 后续优先只补真正新增 blind spot 的 case，而不是继续机械扩 case 数量
3. 当前 fixed shadow 已扩到 117 个 case（52 expected-parity / 65 intentional-divergence）；除了既有 blind-spot divergence、部分 benign surface、non-fixed open-only parity closure、adapter-generated multi-order cash-chain partial-fill parity 与 same-day funding-chain divergence，以及 exact-order funding-source / settlement-runtime / mixed-source reentry / run-end carry、candidate-filter benign parity、broader exact-order cash-runtime bridge family、broader exact-order portfolio-runtime bridge family、broader exact-order execution-runtime bridge family、broader exact-order hint bridge family、exact-order generic multi-order contract closure、single-symbol cash-runtime base pair 与 real top_n same-day funding-chain evidence 之外，suite 现也已先把 `cash_runtime_contract` 与 `portfolio_runtime_contract` 收口成 `ledger_runtime_contract`，再把 `ledger_runtime_contract` / `execution_runtime_contract` / `control_runtime_contract` 这三个 non-overlapping runtime surface 继续向上收口成 `runtime_contract`，并进一步把这 `111` 条 broader runtime cases 与 `6` 条 baseline parity floor 一起收口成 `replace_gate_contract` machine-readable contract surface；因此 replace-gate 已不再只能跨 runtime selectors 或依赖 raw suite counters 人工拼接，而是也开始直接回答：当前 fixed shadow suite 本身是否已经构成独立的 top-level replace-gate boundary；后续如继续补 fixed shadow，应继续优先寻找新的 runtime / portfolio blind spot 或真实 shadow diff 暴露的新 contract gap。
4. 当前仍不要急着把 `ledger.cash` 提升为 suite-wide expected-parity 合同；supporting line 已先后按 `projects/engine_v2/docs/ENGINE_V2_SHADOW_CASH_RUNTIME_CONTRACT_CLOSURE_PLAN_2026-04-21.md`、`projects/engine_v2/docs/ENGINE_V2_SHADOW_PORTFOLIO_RUNTIME_CONTRACT_CLOSURE_PLAN_2026-04-21.md`、`projects/engine_v2/docs/ENGINE_V2_SHADOW_LEDGER_RUNTIME_CONTRACT_CLOSURE_PLAN_2026-04-22.md`、`projects/engine_v2/docs/ENGINE_V2_SHADOW_EXECUTION_RUNTIME_CONTRACT_CLOSURE_PLAN_2026-04-21.md`、`projects/engine_v2/docs/ENGINE_V2_SHADOW_CONTROL_RUNTIME_CONTRACT_CLOSURE_PLAN_2026-04-21.md`、`projects/engine_v2/docs/ENGINE_V2_SHADOW_RUNTIME_CONTRACT_CLOSURE_PLAN_2026-04-22.md`、`projects/engine_v2/docs/ENGINE_V2_SHADOW_REPLACE_GATE_CONTRACT_CLOSURE_PLAN_2026-04-22.md`、`projects/engine_v2/docs/ENGINE_V2_SHADOW_EXACT_ORDER_MULTI_ORDER_CONTRACT_CLOSURE_PLAN_2026-04-21.md`、`projects/engine_v2/docs/ENGINE_V2_SHADOW_EXACT_ORDER_CASH_RUNTIME_CONTRACT_CLOSURE_PLAN_2026-04-21.md`、`projects/engine_v2/docs/ENGINE_V2_SHADOW_EXACT_ORDER_PORTFOLIO_RUNTIME_CONTRACT_CLOSURE_PLAN_2026-04-21.md`、`projects/engine_v2/docs/ENGINE_V2_SHADOW_EXACT_ORDER_EXECUTION_RUNTIME_CONTRACT_CLOSURE_PLAN_2026-04-21.md` 与 `projects/engine_v2/docs/ENGINE_V2_SHADOW_EXACT_ORDER_BRIDGE_CONTRACT_CLOSURE_PLAN_2026-04-21.md` 把已有 cash-runtime family、更一般 portfolio-runtime family、broader ledger-runtime family、broader execution-runtime family、broader control-runtime family、broader runtime family、top-level replace-gate family、exact-order generic multi-order bridge family、broader exact-order cash-runtime bridge family、broader exact-order portfolio-runtime bridge family、broader exact-order execution-runtime bridge family，以及更高层的 broader exact-order hint bridge family 都收口成 machine-readable contract surface，并在 CLI / manifest 中显式区分它们的 parity / divergence / convergence 边界；但这也进一步说明 `replace_gate_contract` 顶层中仍包含 6 条独立 baseline parity floor，多条 round-trip parity slice 也仍会在 run-end proceeds carry、portfolio-level settlement-lag carry、same-day funding-chain continuity 与更一般 ledger rows 上分叉，而后续又可能重新收敛，因此下一步仍应继续沿真正新增的 runtime / portfolio blind spot 推进 contract 边界，而不是仓促把 cash 字段全局提升为 parity contract
5. 在 fixed shadow 边界足够清晰后，再决定是否写更正式的 adapter gate / rollout gate 文档 —— 该项现已按 `projects/engine_v2/docs/ENGINE_V2_SHADOW_ADAPTER_ROLLOUT_GATE_PLAN_2026-04-22.md` 落地，并在 full-suite `v2_shadow` 的 `shadow_suite_manifest.json` 中新增 machine-readable `gate_assessment`

---

## 7. 阶段判断

当前阶段判断可以压缩成一句话：

**V2 当前已经足够成熟，作为 fixed-slice shadow replace-gate diagnostics 使用；但还远不够成熟，直接替换 V1 主链。**

这是一个“诊断器已成熟、替代品未成熟”的阶段。

补充为 machine-readable 的说法就是：full-suite `v2_shadow` 当前已冻结 `replace_gate = ready`，但 `adapter_gate = not_ready`、`rollout_gate = not_ready`；因此 `replace_gate_contract` 顶层闭环不再会被误读成已可接主项目或可直接替换 V1 默认主链。

再往前推进一层，当前 `gate_assessment` 也已不再只给出 blocker 文案：`adapter_gate.readiness_items` / `rollout_gate.readiness_items` 现在会把“已完成 prerequisite”“仍 blocked 的 gap”“明确 deferred 的项”拆开，因此后续 gate-focused 主线也可以直接围绕 checklist item 收口，而不再只能读长文判断该先做什么。

最新一轮又进一步把原先过粗的 `non_cli_adapter_contract_frozen` 拆成 `adapter_input_contract_frozen` / `adapter_output_contract_frozen` / `adapter_consumer_boundary_frozen` / `adapter_invocation_ownership_frozen` 四个 machine-readable item。这样 current state 依然明确是 `adapter_gate = not_ready`，但“不 ready 的原因”已经不再被压成一个不可分辨的大 blocker，而是被拆回输入、输出、消费边界与调用 ownership 四层 contract gap。

在这四层 gap 中，当前又优先把 `adapter_consumer_boundary_frozen` 继续推进成 machine-readable boundary evidence：manifest 现在会显式冻结当前唯一允许的 consumer surface 仍是 `repo_local_cli_v2_shadow`，而 `main_project_cli_entrypoint`、`main_project_runtime_chain`、`default_engine_entrypoint`、`web_surface`、`ai_surface` 与 `non_cli_adapter_callers` 仍全部 blocked。这样“CLI-only” 已不再只是口头描述，而是可被直接消费的 boundary contract。

再往前一层，当前又把 `adapter_input_contract_frozen` 继续推进成 machine-readable input evidence：manifest 现在会显式冻结当前输入面仍是 `argparse_cli`，并列出 `--case`、`--engine`、`--output-dir`、`--list-cases` 这组 CLI 参数、`supported_selectors` / `supported_engine_modes` 清单、`full_suite_selector = all` 与 `partial_selector_support = enabled`，以及 `non_cli_request_object = not_frozen`。这样“当前输入面还只是 repo-local CLI convenience，而不是更一般 adapter request contract”也不再只是长文解释。

同一层继续往前推进后，当前又把 `adapter_output_contract_frozen` 也推进成 machine-readable output evidence：manifest 现在会显式冻结当前输出面仍是 `cli_shadow_json_artifacts`，并列出 suite-level `shadow_suite_manifest.json`、case-level `case_manifest.json / v1_result.json / v2_result.json / shadow_diff.json`、`shadow_suite_manifest.cases[].artifacts` 这条 artifact index surface，以及 `v1 / v2_shadow / v2` 三种 mode 下各自有哪些 artifact presence。这样“当前输出面还只是 repo-local CLI diagnostics surface，而不是更一般 adapter output contract”也不再只是长文解释。

在 input/output/consumer 三层都已冻结之后，当前又把 `adapter_invocation_ownership_frozen` 推进成 machine-readable ownership evidence：manifest 现在会显式冻结当前由 `run_shadow_suite` 负责 output root 与 suite manifest、由 `run_shadow_case` 负责 case dir 与 case manifest、由 `_write_json` 负责 JSON artifact persistence、由 `main` 负责 stdout progress / `list-cases` / unexpected-diff exit code 判定，以及 `non_cli_orchestrator = not_frozen`。这样“当前 orchestration 仍是 repo-local CLI-owned，而不是更一般 adapter orchestrator contract”也不再只是长文解释。

在 invocation ownership 也已冻结之后，当前又把 `fixed_shadow_only_boundary_lifted` 推进成 machine-readable boundary evidence：manifest 现在会显式冻结当前 gate evidence 仍只覆盖 `full_suite_v2_shadow` 下的 `repo_local_fixed_shadow_suite`、`replace_gate_contract = 117` 与 `runtime_contract = 111 + baseline parity floor = 6` 这条 fixed-boundary composition，以及 `non_fixed_input_space`、`production_runtime_surface` 与 `default_entrypoint_surface` 仍都 `not_frozen`。这样“当前 adapter gate 仍只是 fixed diagnostics boundary，而不是更一般 adapter-facing runtime boundary”也不再只是长文解释。

在 fixed-boundary evidence 也已冻结之后，当前又把 `suite_wide_ledger_cash_policy_decided` 推进成 machine-readable policy evidence：manifest 现在会显式冻结当前 suite-wide `ledger.cash` parity 仍是 `intentionally_deferred`、当前只允许按 `cash_runtime_contract / portfolio_runtime_contract / ledger_runtime_contract` 这组 contract-scoped selector 解读 intermediate ledger rows，以及当前 intermediate ledger rows 仍包含 intentional divergence 与 later convergence path。这样“当前不能把 `ledger.cash` 直接提升成全局 parity contract”也不再只是长文解释。

在 ledger-cash policy evidence 也已冻结之后，当前又新增 V2 内部 Python shadow adapter API：`ShadowAdapterRequest` / `ShadowAdapterResult` / `run_shadow_adapter`。manifest 现在会把 `adapter_input_contract_frozen`、`adapter_output_contract_frozen`、`adapter_consumer_boundary_frozen` 与 `adapter_invocation_ownership_frozen` 标为 `ready`，并显式冻结当前允许的 non-CLI consumer surface 是 `repo_local_python_shadow_adapter`；因此“当前只有 CLI 能调用 shadow adapter”已不再成立，但 `adapter_gate` 仍保持 `not_ready`，因为 fixed-shadow-only boundary 与 ledger-cash deferred policy 仍未消除。

在 non-CLI adapter API 已落地之后，当前又修正了 `fixed_shadow_only_boundary_lifted` 的 boundary model：manifest 不再把 fixed-boundary evidence 写成 stale 的 `shadow_entry_boundary = repo_local_cli_only`，而是显式冻结当前 shadow entry 已是 `repo_local_cli_and_python_adapter`，同时把 `runtime_boundary_status = fixed_diagnostics_only`、`covered_surfaces = [repo_local_fixed_shadow_suite, repo_local_cli_v2_shadow, repo_local_python_shadow_adapter]`、`uncovered_surfaces = [non_fixed_input_space, production_runtime_surface, default_entrypoint_surface]` 与 `required_next_surface = non_fixed_runtime_surface_contract` 写入 evidence。这样当前 blocker 已不再混淆“是否能非 CLI 调用”和“是否已覆盖 fixed suite 之外的 runtime surface”：前者已在 V2 内部闭环，后者仍是 adapter gate 继续关闭的核心原因。

在 non-fixed runtime surface contract 落地之后，当前又新增 V2 内部 `RuntimeAdapterRequest` / `RuntimeAdapterResult` / `run_runtime_adapter`。manifest 现在会把 `fixed_shadow_only_boundary_lifted` 标为 `ready`，并新增 `non_fixed_runtime_surface_contract_frozen = ready`，显式冻结 `non_fixed_input_space = v2_internal_runtime_adapter_frozen`、`runtime_entry_boundary = v2_internal_non_fixed_runtime_adapter` 与 `RuntimeAdapterRequest_to_RuntimeAdapterResult`。因此 fixed-shadow-only blocker 已完成 runtime-surface lifting；`adapter_gate` 仍保持 `not_ready` 的唯一 blocker 是 suite-wide `ledger.cash` parity deferred，production/runtime IO 与 default-entrypoint cutover 仍留在 rollout gate。

在 adapter-gate ledger-cash acceptance 落地之后，当前又把 suite-wide `ledger.cash` deferred-by-design 重新归类为 adapter-facing consumer policy：manifest 现在会把 `suite_wide_ledger_cash_policy_decided` 标为 `ready`，显式冻结 `adapter_gate_policy = ready_with_ledger_cash_caveat` 与 `consumer_required_behavior = do_not_assert_global_ledger_cash_parity`，同时继续保留 `global_expected_parity_contract = not_frozen`。因此 `adapter_gate` 现已为 `ready` 且 `blocking_reasons = []`；这不代表 rollout 已打开，`rollout_gate` 仍因 `production_runtime_surfaces_unclosed` 与 `default_entrypoint_not_open` 保持 `not_ready`。
