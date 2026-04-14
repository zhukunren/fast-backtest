# V1 CLI Exit Code 实施方案（2026-04-08）

本文件用于收口 V1 CLI 的一个明确缺口：

- `python main.py` 当前即使遇到配置校验失败、策略加载失败这类“软失败”，进程仍可能退出 `0`；
- 失败信息虽然已经写进 session metadata，但 CLI 入口没有把这些状态映射成稳定退出码；
- 替换窗口文档已经明确：V2 CLI 应继续在 `projects/engine_v2/` 内单独孵化，不应现在混入 V1 主入口。

本方案只处理 V1 CLI 的最小硬化，不引入新的引擎选择复杂度。

---

## 1. 背景

当前 V1 CLI 调用链为：

```text
main.py
-> app.run_application()
-> app.backtest_session_service.run_backtest_session()
```

其中：

- `run_backtest_session()` 已经会在 config validation failure / strategy load failure 时写入 failed metadata；
- `app/session_metadata.py` 也已经提供 `read_session_meta_status()` / `read_session_meta_reason()`；
- 但 `app.run_application()` 目前只调用 session，不消费 outcome，因此 CLI 对软失败仍缺少可脚本化的退出语义。

这会直接影响：

1. shell/batch/CI 无法稳定判断主程序是否成功；
2. 替换窗口前的 V1 baseline 入口不够可观测；
3. 后续即便要做 V2 CLI shadow，也缺少一个稳定的 V1 CLI 对照出口。

---

## 2. 目标

本批次只达成以下目标：

1. `python main.py` 在 V1 主入口上具备稳定退出码；
2. 对已存在的 soft-failure metadata 做最小映射，不重做 session 层状态机；
3. 保持 `main.py` / `app.__init__` 继续是薄入口；
4. 不吞异常：硬异常仍维持 traceback + Python 默认非零退出。

---

## 3. 非目标

本批次明确不做：

1. 不引入 `BACKTEST_ENGINE` / `v2_shadow` / 默认引擎选择器；
2. 不把 V2 CLI 接到 `main.py`；
3. 不改 Web / AI / tool 入口的退出语义；
4. 不重构 `run_backtest_session()` 的返回对象；
5. 不为了退出码再增加新的 service/facade 层。

V2 CLI 继续按独立孵化原则处理，相关计划仍以 `projects/engine_v2/docs/ENGINE_V2_CLI_SHADOW_PLAN_2026-04-08.md` 为准。

---

## 4. 退出码契约

V1 CLI 采用最小、稳定、可脚本化的映射：

| Exit code | 含义 |
| --- | --- |
| `0` | session 成功完成 |
| `2` | 配置校验软失败（`config_validation...`） |
| `3` | 策略加载软失败（`load_strategy...`） |
| `4` | 其他 failed / 空 outcome / 未识别软失败 |

补充约束：

- 未捕获异常不做包装，仍保持 traceback，并由 Python 返回默认非零退出码；
- 退出码读取来源优先使用 session metadata，而不是重新推断 bootstrap 细节；
- `result is not None` 或 metadata status=`completed` 都视为成功完成。

---

## 5. 实施边界

涉及文件：

- `main.py`
- `app/__init__.py`
- `tests/test_app_entrypoint.py`
- `tests/test_cli_entrypoints.py`
- `docs/handbook.md`
- `docs/architecture/CURRENT_ARCHITECTURE.md`
- `docs/README.md`
- `docs/architecture/README.md`
- `README.md`

---

## 6. 实施步骤

### Step 1. CLI 入口只补返回码，不扩展职责

- `app.run_application()` 改为返回 `int`
- 继续通过 lazy loader 获取依赖
- session outcome 成功时返回 `0`
- 失败时通过 `read_session_meta_status()` / `read_session_meta_reason()` 映射稳定退出码

### Step 2. `main.py` 显式把返回码交给进程

- `main.main()` 改为返回 `int`
- `if __name__ == "__main__": raise SystemExit(main())`

这样可以保持：

- 纯 `import main` 仍然轻量；
- 真正脚本执行时退出码进入进程；
- 未捕获异常不被 CLI 包装吞掉。

### Step 3. 补最小测试

最少覆盖：

1. `run_application()` 成功返回 `0`
2. `run_application()` 能把 `config_validation...` 映射为 `2`
3. `run_application()` 能把 `load_strategy...` 映射为 `3`
4. `main.main()` 返回 `run_application()` 的结果

### Step 4. 更新文档

同步更新：

- `docs/handbook.md`
- `docs/architecture/CURRENT_ARCHITECTURE.md`
- `docs/README.md`
- `docs/architecture/README.md`
- `README.md`

并明确：

- V1 CLI 现有稳定 exit code；
- V2 CLI 仍在 `projects/engine_v2/` 独立孵化，不混入 V1 主入口。

---

## 7. 验证

本批次最少回归：

```powershell
python -m pytest tests/test_app_entrypoint.py tests/test_cli_entrypoints.py -q
python -m pytest tests/test_documentation_contracts.py -q
```

如需再做一层离线确认，可补：

```powershell
python tests/test_offline_smoke.py
```

---

## 8. 完成判定

满足以下条件即可视为完成：

1. `main.py` 成功链返回 `0`
2. config validation / strategy load 的 soft failure 不再退出 `0`
3. Web / AI / V2 CLI 路径未被连带改动
4. 文档已明确 V1 / V2 CLI 的边界

达到这里就停，不继续扩展为引擎选择器或跨入口统一退出码系统，避免把一次低风险硬化继续做成新的结构债。
