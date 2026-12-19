"""Exception types raised by pytest-sla."""

from __future__ import annotations


class SLAError(Exception):
    """Base class for all errors raised by pytest-sla."""


class SLAConfigError(SLAError, ValueError):
    """Invalid budget, option or reporter/evaluator name."""


class SLAMissingDependencyError(SLAError, ImportError):
    """An optional instrumentation helper needs a library that is not installed."""
