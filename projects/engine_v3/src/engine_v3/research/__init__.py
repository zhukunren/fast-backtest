"""Research execution surface for Engine V3."""
from .batch import BatchResearchFailure, BatchResearchItem, BatchResearchReport, BatchTemplateInput, run_fixture_batch
from .engine import FixtureResearchEngine
from .expression import UnsafeExpressionError, evaluate_expression
from .ranking import RankingDay, RankingTrace, run_fixture_ranking
from .reporting import BatchArtifactPaths, write_batch_report_artifacts
from .run_record import LocalRunRecord, generate_local_run_id, normalize_run_id, write_fixture_batch_run_record

__all__ = [
    "BatchArtifactPaths",
    "BatchResearchFailure",
    "BatchResearchItem",
    "BatchResearchReport",
    "BatchTemplateInput",
    "FixtureResearchEngine",
    "LocalRunRecord",
    "RankingDay",
    "RankingTrace",
    "UnsafeExpressionError",
    "evaluate_expression",
    "generate_local_run_id",
    "normalize_run_id",
    "run_fixture_batch",
    "run_fixture_ranking",
    "write_batch_report_artifacts",
    "write_fixture_batch_run_record",
]
