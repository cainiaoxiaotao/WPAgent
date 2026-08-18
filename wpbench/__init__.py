"""WPBench: an Agent-independent benchmark for WRF and PALM workflows."""

from wpbench.models import (
    CaseRun,
    CaseSpec,
    EvaluationSpec,
    JudgeSubmission,
    SuiteEvaluationResult,
    SuiteRun,
    SuiteSpec,
)

__version__ = "0.2.0"

__all__ = [
    "CaseRun",
    "CaseSpec",
    "EvaluationSpec",
    "JudgeSubmission",
    "SuiteEvaluationResult",
    "SuiteRun",
    "SuiteSpec",
]
