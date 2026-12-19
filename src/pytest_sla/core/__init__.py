"""Framework-independent core: models, statistics, evaluators, reporters, HTTP helpers."""

from .collector import Measurement, SLACollector
from .engine import check_stats, evaluate, format_breaches, format_table
from .errors import SLAConfigError, SLAError, SLAMissingDependencyError
from .evaluators import Evaluator, evaluators, register_evaluator
from .http import HttpResult, instrument_httpx, instrument_requests, probe, request
from .models import Breach, EvaluationResult, Sample, SLABudget, Stats
from .registry import Registry, RegistryError
from .reporters import Reporter, register_reporter, reporters, write_report
from .stats import compute_stats, percentile

__all__ = [
    "Breach",
    "EvaluationResult",
    "Evaluator",
    "HttpResult",
    "Measurement",
    "Registry",
    "RegistryError",
    "Reporter",
    "SLABudget",
    "SLACollector",
    "SLAConfigError",
    "SLAError",
    "SLAMissingDependencyError",
    "Sample",
    "Stats",
    "check_stats",
    "compute_stats",
    "evaluate",
    "evaluators",
    "format_breaches",
    "format_table",
    "instrument_httpx",
    "instrument_requests",
    "percentile",
    "probe",
    "register_evaluator",
    "register_reporter",
    "reporters",
    "request",
    "write_report",
]
