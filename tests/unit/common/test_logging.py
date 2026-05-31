from __future__ import annotations

import logging

from src.common.logging import (
    _add_run_context,
    configure_logging,
    get_logger,
    set_run_context,
)


def test_set_run_context_populates_event_dict() -> None:
    set_run_context("run-123", pipeline_name="drift_check", environment="dev")
    event = _add_run_context(None, "info", {"event": "x"})
    assert event["run_id"] == "run-123"
    assert event["pipeline_name"] == "drift_check"
    assert event["environment"] == "dev"


def test_add_run_context_omits_empty_values() -> None:
    set_run_context("", pipeline_name="", environment="")
    event = _add_run_context(None, "info", {"event": "x"})
    assert "run_id" not in event
    assert "pipeline_name" not in event
    assert "environment" not in event


def test_configure_logging_installs_single_handler() -> None:
    configure_logging(level=logging.WARNING)
    root = logging.getLogger()
    assert len(root.handlers) == 1
    assert root.level == logging.WARNING


def test_get_logger_returns_usable_logger() -> None:
    configure_logging()
    logger = get_logger("test.module")
    # Should not raise — exercises the bound-logger path.
    logger.info("hello", key="value")
