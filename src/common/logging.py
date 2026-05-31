from __future__ import annotations

import logging
import sys
from contextvars import ContextVar
from typing import Any, cast

import structlog

# Context variable holding the current run_id. Set once per pipeline invocation.
_run_id_var: ContextVar[str] = ContextVar("run_id", default="")
_pipeline_var: ContextVar[str] = ContextVar("pipeline_name", default="")
_environment_var: ContextVar[str] = ContextVar("environment", default="")


def set_run_context(run_id: str, pipeline_name: str = "", environment: str = "") -> None:
    """Bind the universal correlation IDs for the current execution context."""
    _run_id_var.set(run_id)
    _pipeline_var.set(pipeline_name)
    _environment_var.set(environment)


def _add_run_context(logger: Any, method_name: str, event_dict: dict[str, Any]) -> dict[str, Any]:
    run_id = _run_id_var.get()
    if run_id:
        event_dict["run_id"] = run_id
    pipeline = _pipeline_var.get()
    if pipeline:
        event_dict["pipeline_name"] = pipeline
    env = _environment_var.get()
    if env:
        event_dict["environment"] = env
    return event_dict


def configure_logging(level: int = logging.INFO) -> None:
    """Configure structlog with JSON output. Call once at application startup."""
    shared_processors: list[Any] = [
        structlog.contextvars.merge_contextvars,
        structlog.stdlib.add_logger_name,
        structlog.stdlib.add_log_level,
        structlog.processors.TimeStamper(fmt="iso"),
        _add_run_context,
        structlog.stdlib.PositionalArgumentsFormatter(),
        structlog.processors.StackInfoRenderer(),
        structlog.processors.format_exc_info,
    ]

    structlog.configure(
        processors=[
            *shared_processors,
            structlog.stdlib.ProcessorFormatter.wrap_for_formatter,
        ],
        logger_factory=structlog.stdlib.LoggerFactory(),
        wrapper_class=structlog.stdlib.BoundLogger,
        cache_logger_on_first_use=True,
    )

    formatter = structlog.stdlib.ProcessorFormatter(
        processor=structlog.processors.JSONRenderer(),
        foreign_pre_chain=shared_processors,
    )

    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(formatter)

    root_logger = logging.getLogger()
    root_logger.handlers.clear()
    root_logger.addHandler(handler)
    root_logger.setLevel(level)


def get_logger(name: str) -> structlog.stdlib.BoundLogger:
    """Return a structlog logger. Use this instead of logging.getLogger() directly."""
    return cast("structlog.stdlib.BoundLogger", structlog.get_logger(name))
