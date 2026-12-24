"""Tracing and logging shared by the API and the worker (spec M16). Span attributes
pass an allowlist at creation, so no objective, page text, URL path or token can
reach an exporter; every log record carries the current trace id or "-"."""

import logging
import re
from collections.abc import Iterator
from contextlib import contextmanager

from opentelemetry import trace
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import (
    BatchSpanProcessor,
    ConsoleSpanExporter,
    SimpleSpanProcessor,
    SpanExporter,
)

from relay_api.settings import Settings

ALLOWED_ATTRIBUTES: frozenset[str] = frozenset(
    {
        "task.id",
        "task.type",
        "task.state",
        "tool.name",
        "tool.seq",
        "policy.code",
        "http.route",
        "http.status_code",
        "url.host",
        "worker.id",
    }
)
LOG_FORMAT = "%(asctime)s %(levelname)s %(name)s trace=%(trace_id)s %(message)s"
_UUID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", re.I)
_provider: TracerProvider | None = None


class TraceIdFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        ctx = trace.get_current_span().get_span_context()
        record.trace_id = trace.format_trace_id(ctx.trace_id) if ctx.is_valid else "-"
        return True


def exporter_for(settings: Settings) -> SpanExporter | None:
    if settings.otel_exporter == "console":
        return ConsoleSpanExporter()
    if settings.otel_exporter == "otlp":
        from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter

        return OTLPSpanExporter(endpoint=settings.otel_endpoint)
    return None


def configure(settings: Settings, service: str) -> TracerProvider:
    """One provider per process; the first call wins and later calls return it."""
    global _provider  # noqa: PLW0603 - process-wide singleton by design
    if _provider is not None:
        return _provider
    _provider = TracerProvider(resource=Resource.create({"service.name": service}))
    exporter = exporter_for(settings)
    if isinstance(exporter, ConsoleSpanExporter):
        _provider.add_span_processor(SimpleSpanProcessor(exporter))
    elif exporter is not None:
        _provider.add_span_processor(BatchSpanProcessor(exporter))
    trace.set_tracer_provider(_provider)
    handler = logging.StreamHandler()
    handler.setFormatter(logging.Formatter(LOG_FORMAT))
    handler.addFilter(TraceIdFilter())
    root = logging.getLogger()
    root.addHandler(handler)
    root.setLevel(settings.log_level.upper())
    for noisy in ("httpx", "httpcore"):  # their INFO lines carry full URLs with paths
        logging.getLogger(noisy).setLevel(logging.WARNING)
    return _provider


def _allowed(attrs: dict[str, object]) -> dict[str, str | int]:
    return {
        k: v if isinstance(v, int) else str(v)
        for k, v in attrs.items()
        if k in ALLOWED_ATTRIBUTES and v is not None
    }


@contextmanager
def span(name: str, **attrs: object) -> Iterator[trace.Span]:
    tracer = (_provider or trace.get_tracer_provider()).get_tracer("relay")
    with tracer.start_as_current_span(
        name,
        attributes=_allowed(attrs),
        record_exception=False,  # exception messages can echo request bodies
        set_status_on_exception=True,
    ) as s:
        yield s


def annotate(**attrs: object) -> None:
    trace.get_current_span().set_attributes(_allowed(attrs))


def route(path: str) -> str:
    """Path with ids templated, so a route attribute never carries an identifier."""
    return _UUID.sub("{id}", path)
