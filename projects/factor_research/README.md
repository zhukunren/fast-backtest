# Factor Research Project

独立因子研究项目，包含因子定义、因子评估运行器、注册表、策略桥接接口、工具入口、文档与项目内测试。

## Layout

- `factors/` - 因子定义域：模板、内置因子、生成因子和 loader。
- `factorlab/` - 因子研究域：安全校验、结构校验、标签、评估、中性化、注册表、策略桥接和运行器。
- `tools/` - 因子项目工具入口。
- `tests/` - 因子项目测试。
- `output/` - 默认因子研究产物目录，已在根 `.gitignore` 忽略。

## Commands

```powershell
python projects/factor_research/main.py
python projects/factor_research/main.py projects.factor_research.factors.builtin.price_volume_trend --start 20240102 --end 20240628 --horizons 1,5,10 --summary-only
python projects/factor_research/main.py projects.factor_research.factors.builtin.price_volume_trend --n-jobs 8 --preload-prices --progress --summary-only
python -m projects.factor_research.main projects.factor_research.factors.builtin.price_volume_trend
python -m projects.factor_research.factorlab.tools.evaluate_factor projects.factor_research.factors.builtin.price_volume_trend
python -m projects.factor_research.tools.evaluate_factor projects.factor_research.factors.builtin.price_volume_trend
python -m pytest projects/factor_research/tests -q
```

`--n-jobs 0` 时默认复用根项目 `[joblib] n_jobs`；`--preload-prices` 会先将本次股票池行情加载到共享缓存，再并行逐票计算因子，适合全市场评估。`--progress` 在 stderr 显示行情预加载和因子面板构建进度条，不影响 stdout JSON。

旧注册表或历史配置中的 `factors.*` 因子引用会在 loader 内映射到 `projects.factor_research.factors.*`，但新增代码和文档应使用新的项目命名空间。
