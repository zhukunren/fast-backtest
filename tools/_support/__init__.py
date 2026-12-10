"""Private implementations used by the tool command entrypoints."""

from core import _register_moved_modules


def _previous_names() -> dict[str, str]:
    return {
        "authoring_autonomous_eval": "tools._support.strategies.authoring_autonomous_eval",
        "authoring_model_probe": "tools._support.strategies.authoring_model_probe",
        "build_web27_protocol_support": "tools._support.performance.build_web27_protocol_support",
        "coverage_grouping": "tools._support.validation.coverage_grouping",
        "hotpath_protocol": "tools._support.performance.hotpath_protocol",
        "maintainability_scope": "tools._support.validation.maintainability_scope",
        "output_gc_artifacts": "tools._support.storage.output_gc_artifacts",
        "output_gc_logs": "tools._support.storage.output_gc_logs",
        "output_gc_pruning": "tools._support.storage.output_gc_pruning",
        "output_gc_safety": "tools._support.storage.output_gc_safety",
        "panel_build_outputs": "tools._support.data.panel_build_outputs",
        "panel_build_sources": "tools._support.data.panel_build_sources",
        "panel_build_stats": "tools._support.data.panel_build_stats",
        "panel_daily_catalog": "tools._support.data.panel_daily_catalog",
        "panel_daily_checkpoint": "tools._support.data.panel_daily_checkpoint",
        "panel_daily_sink": "tools._support.data.panel_daily_sink",
        "panel_daily_sources": "tools._support.data.panel_daily_sources",
        "panel_name_history": "tools._support.data.panel_name_history",
        "panel_online_io": "tools._support.data.panel_online_io",
        "panel_online_stream": "tools._support.data.panel_online_stream",
        "public_surface_metrics": "tools._support.validation.public_surface_metrics",
        "quality_gate_output": "tools._support.validation.quality_gate_output",
        "quality_gate_plan": "tools._support.validation.quality_gate_plan",
        "quality_gate_process": "tools._support.validation.quality_gate_process",
        "quality_gate_runtime": "tools._support.validation.quality_gate_runtime",
        "rewrite_acceptance_capture_common": "tools._support.performance.rewrite_acceptance_capture_common",
        "rewrite_acceptance_capture_offline": "tools._support.performance.rewrite_acceptance_capture_offline",
        "rewrite_acceptance_capture_web_protocol": "tools._support.performance.rewrite_acceptance_capture_web_protocol",
        "rewrite_acceptance_capture_web_report": "tools._support.performance.rewrite_acceptance_capture_web_report",
        "rewrite_acceptance_capture_web_runner": "tools._support.performance.rewrite_acceptance_capture_web_runner",
        "rewrite_acceptance_capture_web_worker": "tools._support.performance.rewrite_acceptance_capture_web_worker",
        "rewrite_acceptance_compare": "tools._support.performance.rewrite_acceptance_compare",
        "rewrite_acceptance_final_returns": "tools._support.performance.rewrite_acceptance_final_returns",
        "rewrite_acceptance_freeze": "tools._support.performance.rewrite_acceptance_freeze",
        "rewrite_acceptance_projection": "tools._support.performance.rewrite_acceptance_projection",
        "strategy_batch_ledger": "tools._support.strategies.strategy_batch_ledger",
        "strategy_batch_runner": "tools._support.strategies.strategy_batch_runner",
        "strategy_batch_worker": "tools._support.strategies.strategy_batch_worker",
        "strategy_publish_client": "tools._support.strategies.strategy_publish_client",
        "strategy_publish_package": "tools._support.strategies.strategy_publish_package",
    }


_register_moved_modules(__path__, _previous_names)
