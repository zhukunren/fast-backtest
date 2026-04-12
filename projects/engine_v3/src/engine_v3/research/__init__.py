"""Research execution surface for Engine V3."""
from .batch import BatchResearchFailure, BatchResearchItem, BatchResearchReport, BatchTemplateInput, run_fixture_batch
from .engine import FixtureResearchEngine
from .expression import UnsafeExpressionError, evaluate_expression
from .ranking import RankingDay, RankingTrace, run_fixture_ranking
from .reporting import BatchArtifactPaths, write_batch_report_artifacts
from .run_record import BatchRunRecord, build_default_run_id, write_batch_run_record

__all__ = [
    "BatchArtifactPaths",
    "BatchRunRecord",
    "BatchResearchFailure",
    "BatchResearchItem",
    "BatchResearchReport",
    "BatchTemplateInput",
    "FixtureResearchEngine",
    "RankingDay",
    "RankingTrace",
    "UnsafeExpressionError",
    "build_default_run_id",
    "evaluate_expression",
    "run_fixture_batch",
    "run_fixture_ranking",
    "write_batch_report_artifacts",
    "write_batch_run_record",
]
