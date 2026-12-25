"""Unit and failure-mode tests for apex.observability."""

from __future__ import annotations

import json
import logging

import pytest

from apex.observability import (
    REDACTED,
    AlertDispatcher,
    AlertEvent,
    AlertSeverity,
    JsonFormatter,
    LoggingAlertHook,
    MetricsRegistry,
    configure_logging,
    correlation_context,
    get_correlation_id,
    get_logger,
    redact_mapping,
    set_correlation_id,
)


@pytest.mark.unit
def test_correlation_context_restores_previous_id() -> None:
    set_correlation_id("")
    assert get_correlation_id() == ""
    with correlation_context("req-123") as cid:
        assert cid == "req-123"
        assert get_correlation_id() == "req-123"
        with correlation_context() as nested:
            assert nested != "req-123"
            assert get_correlation_id() == nested
        assert get_correlation_id() == "req-123"
    assert get_correlation_id() == ""


@pytest.mark.unit
def test_json_formatter_redacts_secrets_and_includes_correlation_id() -> None:
    formatter = JsonFormatter(service_name="apex-test")
    record = logging.LogRecord(
        name="apex.test",
        level=logging.INFO,
        pathname=__file__,
        lineno=1,
        msg="hello %s",
        args=("world",),
        exc_info=None,
    )
    record.extra_fields = {
        "symbol": "XAUUSD",
        "mt5_password": "secret",
        "nested": {"api_key": "abc", "safe": 42},
    }
    with correlation_context("cid-42"):
        rendered = formatter.format(record)
    parsed = json.loads(rendered)
    assert parsed["service"] == "apex-test"
    assert parsed["message"] == "hello world"
    assert parsed["correlation_id"] == "cid-42"
    assert parsed["fields"]["mt5_password"] == REDACTED
    assert parsed["fields"]["nested"]["api_key"] == REDACTED
    assert parsed["fields"]["nested"]["safe"] == 42


@pytest.mark.unit
def test_configure_logging_and_get_logger() -> None:
    logger_json = configure_logging("DEBUG", json_logs=True)
    assert logger_json.level == logging.DEBUG
    logger_plain = configure_logging("INFO", json_logs=False)
    assert logger_plain.level == logging.INFO
    assert get_logger("apex").name == "apex"
    assert get_logger("apex.risk").name == "apex.risk"
    assert get_logger("custom").name == "apex.custom"
    assert redact_mapping({"authorization": "Bearer x"})["authorization"] == REDACTED


@pytest.mark.unit
def test_metrics_registry_and_negative_counter_failure() -> None:
    reg = MetricsRegistry()
    assert reg.inc("bars.ingested") == 1.0
    assert reg.inc("bars.ingested", 2.5) == 3.5
    reg.set_gauge("equity.usd", 500.0)
    reg.observe("latency.ms", 12.4)
    snap = reg.snapshot()
    assert snap["counters"] == {"bars.ingested": 3.5}
    assert snap["gauges"] == {"equity.usd": 500.0}
    assert snap["histograms"] == {"latency.ms": [12.4]}

    with pytest.raises(ValueError, match="non-negative"):
        reg.inc("bars.ingested", -1.0)


@pytest.mark.unit
def test_alert_dispatcher_delivers_to_hooks() -> None:
    received: list[AlertEvent] = []

    class _CaptureHook:
        def send(self, event: AlertEvent) -> None:
            received.append(event)

    dispatcher = AlertDispatcher(hooks=[LoggingAlertHook()])
    dispatcher.register(_CaptureHook())
    event = AlertEvent(
        code="DATA_STALE",
        severity=AlertSeverity.CRITICAL,
        message="Bar feed exceeded freshness threshold",
        source="apex.data",
    )
    count = dispatcher.emit(event)
    assert count == 2
    assert len(received) == 1
    assert received[0].code == "DATA_STALE"
