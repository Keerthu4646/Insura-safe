"""Prometheus metrics (/metrics) and OpenTelemetry tracing (Azure Monitor / OTLP) for every service."""
from __future__ import annotations

import logging
from typing import Any

from fastapi import FastAPI, Response

log = logging.getLogger("insurasafe.observability")

try:
    from prometheus_client import CONTENT_TYPE_LATEST, Counter, Gauge, Histogram, generate_latest

    REQUESTS = Counter("insurasafe_http_requests_total", "HTTP requests", ["service", "method", "route", "status"])
    LATENCY = Histogram("insurasafe_http_request_duration_seconds", "HTTP request latency", ["service", "method", "route"],
                        buckets=(0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5, 10))
    EVENTS = Counter("insurasafe_events_total", "Domain events", ["service", "direction", "type", "outcome"])
    OUTBOX_PENDING = Gauge("insurasafe_outbox_pending", "Unpublished outbox rows", ["service"])
    _PROM = True
except ImportError:  # metrics are optional
    _PROM = False


def observe_request(service: str, method: str, route: str, status: int, seconds: float) -> None:
    if _PROM and route not in ("/metrics", "/health/live", "/health/ready"):
        REQUESTS.labels(service, method, route, str(status)).inc()
        LATENCY.labels(service, method, route).observe(seconds)


def observe_event(service: str, direction: str, type_: str, outcome: str) -> None:
    if _PROM:
        EVENTS.labels(service, direction, type_, outcome).inc()


def instrument(app: FastAPI, settings: Any) -> None:
    if _PROM and settings.METRICS_ENABLED:
        @app.get("/metrics", include_in_schema=False)
        async def metrics() -> Response:
            return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)

    if settings.APPLICATIONINSIGHTS_CONNECTION_STRING:
        try:
            from azure.monitor.opentelemetry import configure_azure_monitor

            configure_azure_monitor(connection_string=settings.APPLICATIONINSIGHTS_CONNECTION_STRING, logger_name="insurasafe")
            from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor

            FastAPIInstrumentor.instrument_app(app, excluded_urls="health/.*,metrics")
            log.info("Azure Monitor OpenTelemetry enabled")
        except ImportError:
            log.warning("azure-monitor-opentelemetry not installed; tracing disabled")
    elif settings.OTEL_EXPORTER_OTLP_ENDPOINT:
        try:
            from opentelemetry import trace
            from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
            from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
            from opentelemetry.instrumentation.httpx import HTTPXClientInstrumentor
            from opentelemetry.sdk.resources import Resource
            from opentelemetry.sdk.trace import TracerProvider
            from opentelemetry.sdk.trace.export import BatchSpanProcessor

            provider = TracerProvider(resource=Resource.create({"service.name": settings.APP_NAME, "deployment.environment": settings.APP_ENV}))
            provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter()))
            trace.set_tracer_provider(provider)
            FastAPIInstrumentor.instrument_app(app, excluded_urls="health/.*,metrics")
            HTTPXClientInstrumentor().instrument()
            log.info("OTLP tracing enabled -> %s", settings.OTEL_EXPORTER_OTLP_ENDPOINT)
        except ImportError:
            log.warning("opentelemetry packages not installed; tracing disabled")
