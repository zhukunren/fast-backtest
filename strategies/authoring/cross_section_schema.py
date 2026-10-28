"""Data-only authoring schema for the single cross-section entry point."""

from strategies.cross_section_contract import METHODS
from strategies.cross_section_policy import CrossSectionSampleSpec


def public_cross_section_schema() -> dict:
    return {
        "metadata_key": "cross_section_specs",
        "methods": sorted(METHODS, key=str.casefold),
        "common_fields": ["method", "source_col", "output_col", "group_by", "sample", "min_samples"],
        "sample_defaults": CrossSectionSampleSpec().to_dict(),
        "sample_choices": {
            "population": ["eligible", "panel"],
            "missing": ["drop", "error"],
            "group_missing": ["drop", "keep", "error"],
        },
        "rank": {
            "outputs": ["output_col", "pct_col", "count_col"],
            "rank_method": ["average", "ordinal", "min", "max", "dense"],
            "default_rank_method": "average",
            "ascending": "bool",
            "denominator": ["valid", "population"],
            "default_denominator": "valid",
            "note": "一次计算按需返回名次、百分位和有效样本数；至少声明一个输出。",
        },
        "aggregate": {
            "mean_denominator": ["valid", "population", "weight_sum"],
            "weight_col": "mean/sum 可选；加权 mean 必须同时选择 weight_sum 分母。",
            "std_ddof_default": 0,
        },
        "normalization": {"fields": ["lower_quantile", "upper_quantile", "ddof"], "ddof_default": 0},
        "neutralize": {
            "fields": [
                "exposure_cols",
                "categorical_exposure_cols",
                "weight_col",
                "fit_intercept",
                "min_samples",
                "rank_deficiency",
            ],
            "fit_intercept_default": True,
            "rank_deficiency_default": "nan",
            "rank_deficiency": ["nan", "allow", "error"],
            "note": "描述性 OLS/WLS 暴露残差；权重须为有限正值，类别按当日有效样本编码，样本不足保留缺失。",
        },
        "execution": "所有操作编译为同一 FeatureGraph 日期阶段；串行与并行调用同一内核，分块保留完整日期和资格掩码。",
        "custom_sampling_api": "cross_section_sample_mask(panel, columns=..., sample=CrossSectionSampleSpec(...), group_by=..., categorical_columns=..., positive_columns=...)",
        "selection_policy": "方法按策略假设和实际输入选择；目录与默认数值口径不推荐指标族、风格或择时组合。",
    }
