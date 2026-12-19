"""pytest-sla: latency and error-rate SLA gates for pytest."""

from importlib.metadata import PackageNotFoundError, version

from .core import *  # noqa: F403
from .core import __all__ as _core_all

try:
    __version__ = version("pytest-sla")
except PackageNotFoundError:  # pragma: no cover
    __version__ = "0.0.0"

__all__ = [*_core_all, "__version__"]
