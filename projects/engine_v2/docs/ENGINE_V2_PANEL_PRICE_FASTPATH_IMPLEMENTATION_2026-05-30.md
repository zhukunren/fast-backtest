# Engine V2 Panel Price Fast Path Implementation

日期：2026-05-30

**文档状态**: completed

## 背景

V1 已经完成 panel / Parquet 行情快路径：

```text
[panel] source=auto
-> 优先读取 data/panel_cache/stock_daily Parquet dataset
-> 回退 MySQL stock_daily_all
-> 再由批量引擎按需回退旧单股读取
```

V2 当前 live 入口已经是 `app/engine_v2_session_runner.py`，不再经过历史 root mapper。真实 V2-only 基线显示 2025-04 窗口总耗时 129.6954s，其中：

- `v2_native_load_price_frames_sec`: 58.3255s
- `v2_native_run_engine_sec`: 70.2277s
- `v2_native_price_frame_loaded_count`: 1444
- `v2_native_price_frame_requested_count`: 1945
- `v2_native_price_frame_skipped_count`: 501

Synthetic V2 interleaved probe 显示 engine 内核在 20-160 只股票上只有毫秒级，interleaved/batch ratio 约 0.9-1.2x。因此本轮优先优化根项目 native runner 的行情入口，而不是改 V2 内核语义。

## 目标

1. `load_engine_v2_price_frames()` 复用 `data.market_panel.read_price_panel()`。
2. `[panel] source=parquet|summary_table|auto` 时，V2 native runner 优先一次性读取 panel，再按 `stock_code` 拆分成 Engine V2 `PricePanel.frames`。
3. `[panel] source=off` 保持旧逐股 MySQL 读取。
4. `source=auto` panel 读取失败或空结果时，回退旧逐股读取。
5. 继续保留 V2 价格帧诊断：requested / loaded / skipped。
6. 真实 V2 回测结果保持一致，阶段耗时可对比。

## 非目标 / 不做项

- 不改 Engine V2 `run_backtest_v2_interleaved()`、portfolio policy、execution policy、accounting policy。
- 不改 legacy `trade_function(df)` 的单股输入契约。
- 不在本轮启用 V2 `build_panel_signals(panel)` 快路径。
- 不继续优化 MySQL 表结构、索引或 summary table 维护流程。
- 不声明 V2/V1 全量 parity；本轮只验证同一 V2 策略在优化前后关键结果一致。

## 涉及文件

- `app/engine_v2_session_runner.py`
- `tests/test_engine_v2_session_runner.py`
- `projects/engine_v2/docs/ENGINE_V2_PANEL_PRICE_FASTPATH_IMPLEMENTATION_2026-05-30.md`
- `projects/engine_v2/docs/README.md`
- `projects/engine_v2/README.md`
- `docs/README.md`

## 设计

### 1. 读取决策

```text
load_engine_v2_price_frames(cfg, universe, spec, rule_profile)
-> 解析 read_start/read_end
-> 合并 V2 必要行情字段
-> panel_source_from_env(cfg)
   - off: 旧逐股 read_ohlcv_from_mysql
   - parquet/summary_table: panel 失败即报错
   - auto: panel 失败或空结果则回退旧逐股读取
```

### 2. Panel 读取与拆分

```text
read_price_panel(
    sorted(universe),
    source=panel_source,
    start_date=read_start,
    end_date=read_end,
    columns=required_columns,
    table_name=summary_table_from_env(cfg),
    path=panel_path_from_env(cfg),
    batch_codes=panel_batch_codes_from_env(cfg),
    cfg=read_cfg,
)
-> groupby stock_code
-> prepare_engine_v2_price_frame(symbol, frame)
```

`prepare_engine_v2_price_frame()` 仍是唯一的 Engine V2 价格帧规范化入口，负责：

- `trade_date` 转 datetime 并稳定排序；
- 补齐 `stock_code` / `direction`；
- 生成 `ask_price` / `bid_price` / `ask_volume` / `bid_volume`；
- 补齐 `is_suspended` / `is_limit_up` / `is_limit_down`。

### 3. 缺失股票诊断

旧路径逐股读取时，缺行情股票通过 `skipped` 记录。

Panel 路径一次读取后，若 universe 中某些股票没有任何 panel 行，也记录：

```json
{"symbol": "xxxxxx", "reason": "missing_price"}
```

这样真实回测报告里的 requested / loaded / skipped 仍可解释。

## 分步计划

- [x] 建立 V2-only 真实基线。
- [x] 落地 V2 panel price fast path 文档与索引。
- [x] 修改 `load_engine_v2_price_frames()`，增加 panel 优先读取与 auto 回退。
- [x] 增加测试覆盖：
  - `source=parquet|summary_table|auto` 调用 panel reader；
  - panel 缺失股票进入 skipped；
  - `source=auto` panel 异常回退旧逐股读取；
  - `source=off` 不调用 panel reader。
- [x] 跑单元 / 集成测试。
- [x] 跑真实 V2-only 2025-04 对比，记录耗时和关键结果。
- [x] 完成文档状态；提交保存由本轮最终 git commit 完成。

## 验证记录

### 基线：优化前

命令：

```powershell
python tools\v2_real_acceptance_matrix.py --engines v2 --window 20250401:20250430 --output-dir output\tools\v2_panel_fastpath_baseline_20260530 --json-out output\tools\v2_panel_fastpath_baseline_20260530\matrix.json
```

结果：

- V2 status: completed
- 工具 exit code: 1，因为只跑 V2，矩阵分类为 `incomplete_matrix`
- `duration_sec`: 129.6954
- `v2_native_load_price_frames_sec`: 58.3255
- `v2_native_run_engine_sec`: 70.2277
- `v2_native_price_frame_loaded_count`: 1444
- `v2_native_price_frame_requested_count`: 1945
- `v2_native_price_frame_skipped_count`: 501

### Synthetic V2 interleaved probe

命令：

```powershell
python tests_support\perf_probe_v2_interleaved.py
```

结果：

```text
n=20  batch_best=0.0054s interleaved_best=0.0050s ratio=0.9
n=40  batch_best=0.0074s interleaved_best=0.0078s ratio=1.1
n=80  batch_best=0.0127s interleaved_best=0.0157s ratio=1.2
n=160 batch_best=0.0237s interleaved_best=0.0287s ratio=1.2
```

### 实现后：V2 panel / Parquet 命中

命令：

```powershell
python tools\v2_real_acceptance_matrix.py --engines v2 --window 20250401:20250430 --output-dir output\tools\v2_panel_fastpath_after_20260530 --json-out output\tools\v2_panel_fastpath_after_20260530\matrix.json
```

结果：

- V2 status: completed
- 工具 exit code: 1，因为只跑 V2，矩阵分类为 `incomplete_matrix`
- `v2_native_price_frame_source`: `panel:auto`
- `v2_native_price_frame_panel_rows`: 382946
- `duration_sec`: 90.3535
- `v2_native_load_price_frames_sec`: 3.9421
- `v2_native_run_engine_sec`: 85.0740
- `v2_native_price_frame_loaded_count`: 1444
- `v2_native_price_frame_requested_count`: 1945
- `v2_native_price_frame_skipped_count`: 501
- `final_net_value`: 1.0175216553841502
- `max_drawdown`: -0.014381992924667908
- `diagnostic_trade_count`: 4
- `diagnostic_fill_count`: 4

对比基线：

| 指标 | 优化前 | 优化后 | 变化 |
| --- | ---: | ---: | ---: |
| total duration | 129.6954s | 90.3535s | 1.44x faster |
| load price frames | 58.3255s | 3.9421s | 14.80x faster |
| run engine | 70.2277s | 85.0740s | slower in this run |
| final net value | 1.0175216553841502 | 1.0175216553841502 | same |
| max drawdown | -0.014381992924667908 | -0.014381992924667908 | same |
| trade / fill count | 4 / 4 | 4 / 4 | same |

本轮证明 V2 native runner 的行情 IO 已从主要瓶颈降为次要项。优化后最大热点转移到 `v2_native_run_engine_sec`，需要单独 profile legacy intent 生成、portfolio policy 与 execution loop。

### 自动化验证

```powershell
python -m py_compile app\engine_v2_session_runner.py tests\test_engine_v2_session_runner.py
python -m pytest tests\test_engine_v2_session_runner.py -q
python -m pytest tests\test_market_panel.py tests\test_config_sections.py tests\test_v2_real_acceptance_matrix_tool.py -q
python tests\test_offline_smoke.py
python tests_support\perf_probe_v2_interleaved.py
```

结果：

- `py_compile`: passed
- `tests/test_engine_v2_session_runner.py`: 9 passed
- `test_market_panel + test_config_sections + test_v2_real_acceptance_matrix_tool`: 54 passed
- `tests/test_offline_smoke.py`: passed
- `perf_probe_v2_interleaved`: passed，20-160 只股票 synthetic probe 仍为毫秒级

## 风险与遗留项

- Panel path 使用 `read_price_panel()`，其 manifest 校验和日期过滤逻辑已经在 V1 快路径覆盖；V2 本轮只验证接线。
- 若 Parquet dataset 缺少策略所需额外列，`source=parquet` 应直接失败；`source=auto` 才允许回退旧路径。
- 策略需要的行情字段必须通过 `STRATEGY_META["price_columns"]` 或 V2 rule profile compatibility 明确声明；本轮不把全局 `mysql.daily_fields` 当作 panel 必读契约。
- 本轮不解决 `v2_native_run_engine_sec` 中 legacy strategy adapter / intent 转换可能存在的耗时，待行情读取优化后重新 profile。

## 完成状态

已完成：

- V2 native runner 支持 panel / Parquet 行情快路径。
- `source=auto` 支持失败回退旧逐股读取。
- 真实 V2 2025-04 窗口关键结果与基线一致。
- 性能瓶颈已从行情加载转移到 engine run 阶段。
