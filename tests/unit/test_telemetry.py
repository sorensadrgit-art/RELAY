"""Telemetry (spec M16, Plan 5 Task 4): allowlisted span attributes, exporter by setting,
trace id on every log record, idempotent setup, route templating."""

import logging

from opentelemetry.sdk.trace.export import ConsoleSpanExporter, SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

from relay_api import telemetry
from relay_api.settings import Settings
from relay_api.telemetry import TraceIdFilter, annotate, configure, exporter_for, span


def _exporter() -> InMemorySpanExporter:
    exporter = InMemorySpanExporter()
    configure(Settings(environment="test"), "test").add_span_processor(
        SimpleSpanProcessor(exporter)
    )
    return exporter


def test_disallowed_attributes_are_dropped() -> None:
    exporter = _exporter()
    with span("t", objective="find camp", **{"task.id": "x", "url.host": "a.example"}):
        pass
    assert dict(exporter.get_finished_spans()[-1].attributes or {}) == {
        "task.id": "x",
        "url.host": "a.example",
    }


def test_annotate_filters_too() -> None:
    exporter = _exporter()
    with span("t"):
        annotate(**{"policy.code": "POLICY_BUDGET", "page_text": "secret"})
    assert dict(exporter.get_finished_spans()[-1].attributes or {}) == {
        "policy.code": "POLICY_BUDGET"
    }


def test_exporter_selected_by_setting() -> None:
    assert exporter_for(Settings(environment="test")) is None
    assert isinstance(
        exporter_for(Settings(environment="test", otel_exporter="console")), ConsoleSpanExporter
    )
    otlp = exporter_for(
        Settings(environment="test", otel_exporter="otlp", otel_endpoint="http://c:4318/v1/traces")
    )
    assert type(otlp).__name__ == "OTLPSpanExporter"


def test_log_record_carries_trace_id_inside_span_and_dash_outside() -> None:
    _exporter()
    f = TraceIdFilter()

    def record() -> logging.LogRecord:
        r = logging.LogRecord("x", logging.INFO, __file__, 1, "m", None, None)
        f.filter(r)
        return r

    assert record().trace_id == "-"  # type: ignore[attr-defined]
    with span("t"):
        tid = record().trace_id  # type: ignore[attr-defined]
    assert len(tid) == 32 and tid != "0" * 32


def test_configure_is_idempotent() -> None:
    s = Settings(environment="test")
    first = configure(s, "a")
    handlers = len(logging.getLogger().handlers)
    assert configure(s, "b") is first
    assert len(logging.getLogger().handlers) == handlers


def test_route_template_replaces_uuids() -> None:
    assert (
        telemetry.route("/v1/tasks/9f3c2a10-1234-4abc-8def-0123456789ab/events")
        == "/v1/tasks/{id}/events"
    )
    assert telemetry.route("/v1/health") == "/v1/health"


def test_httpx_request_log_is_silenced() -> None:
    configure(Settings(environment="test"), "t")
    assert not logging.getLogger("httpx").isEnabledFor(logging.INFO)
    assert not logging.getLogger("httpcore").isEnabledFor(logging.INFO)


def test_exception_inside_span_records_no_event() -> None:
    exporter = _exporter()
    try:
        with span("t"):
            raise ValueError("objective text must not be exported")
    except ValueError:
        pass
    finished = exporter.get_finished_spans()[-1]
    assert finished.events == ()
    assert not finished.status.is_ok
