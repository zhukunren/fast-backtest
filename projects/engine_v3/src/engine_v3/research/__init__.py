"""Research execution surface for Engine V3."""
from .batch import BatchResearchFailure, BatchResearchItem, BatchResearchReport, BatchTemplateInput, run_fixture_batch
from .engine import FixtureResearchEngine
from .expression import UnsafeExpressionError, evaluate_expression
from .ranking import RankingDay, RankingTrace, run_fixture_ranking
from .reporting import BatchArtifactPaths, write_batch_report_artifacts

__all__ = [
    "BatchArtifactPaths",
    "BatchResearchFailure",
    "BatchResearchItem",
    "BatchResearchReport",
    "BatchTemplateInput",
    "FixtureResearchEngine",
    "RankingDay",
    "RankingTrace",
    "UnsafeExpressionError",
    "evaluate_expression",
    "run_fixture_batch",
    "run_fixture_ranking",
    "write_batch_report_artifacts",
]
