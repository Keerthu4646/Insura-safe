"""Service app factory: lifespan (DB, Redis, bus, outbox relay, consumers, seed hooks), middleware, health, errors."""
from __future__ import annotations

import asyncio
import json
import logging
import sys
import time
import uuid
from collections.abc import Awaitable, Callable
from contextlib import asynccontextmanager
from typing import Any

import redis.asyncio as aioredis
from fastapi import APIRouter, FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text

from .db import get_database, init_db
from .errors import install_error_handlers
from .events import EventBus, Handler, KafkaBus, RedisStreamsBus, ServiceBusBus, configure_events, correlation_id_var, outbox_relay, run_consumers
from .observability import instrument, observe_request
from .pii import redact
from .security import JwtVerifier, configure_security
from .settings import ServiceSettings
from .web import configure_web


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload = {"ts": round(record.created, 3), "level": record.levelname, "logger": record.name,
                   "msg": redact(record.getMessage()), "correlation_id": correlation_id_var.get()}
        if record.exc_info:
            payload["exc"] = redact(self.formatException(record.exc_info))[-2000:]
        for k in ("path", "status", "duration_ms", "method"):
            if hasattr(record, k):
                payload[k] = getattr(record, k)
        return json.dumps(payload)


def setup_logging(level: str) -> None:
    h = logging.StreamHandler(sys.stdout)
    h.setFormatter(JsonFormatter())
    root = logging.getLogger()
    root.handlers = [h]
    root.setLevel(level)
    logging.getLogger("uvicorn.access").disabled = True


class Runtime:
    """Holds shared clients for a service (available as app.state.rt)."""

    settings: ServiceSettings
    redis: Any
    bus: EventBus | None
    extras: dict[str, Any]


StartupHook = Callable[[Runtime], Awaitable[None]]


def create_service_app(
    settings: ServiceSettings,
    *,
    title: str,
    routers: list[APIRouter],
    handlers: dict[str, Handler] | None = None,
    startup: list[StartupHook] | None = None,
    use_db: bool = True,
    verifier: JwtVerifier | None = None,
    background: list[Callable[[Runtime, asyncio.Event], Awaitable[None]]] | None = None,
    pre_schema: list[str] | None = None,
) -> FastAPI:
    setup_logging(settings.LOG_LEVEL)
    log = logging.getLogger(settings.APP_NAME)
    rt = Runtime()
    rt.settings, rt.extras, rt.bus = settings, {}, None

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        stop = asyncio.Event()
        tasks: list[asyncio.Task] = []
        rt.redis = aioredis.from_url(settings.REDIS_URL)
        configure_events(settings.APP_NAME, settings.TENANT_ID)
        configure_web(rt.redis, settings.APP_NAME)
        configure_security(verifier or JwtVerifier(settings.JWKS_URL, settings.JWT_ISSUER, settings.JWT_AUDIENCE),
                           settings.ENFORCE_STAFF_MFA, rt.redis)
        if settings.EVENT_BUS_DRIVER == "servicebus":
            rt.bus = ServiceBusBus(settings.SERVICEBUS_CONNECTION, settings.SERVICEBUS_FQDN)
        elif settings.EVENT_BUS_DRIVER == "kafka":
            rt.bus = KafkaBus(settings.KAFKA_BOOTSTRAP, settings.KAFKA_SASL_CONNECTION_STRING)
        else:
            rt.bus = RedisStreamsBus(rt.redis)
        if use_db:
            db = init_db(settings.DATABASE_URL)
            for attempt in range(30):
                try:
                    if settings.AUTO_CREATE_SCHEMA:
                        if pre_schema:
                            async with db.engine.begin() as c:
                                for stmt in pre_schema:
                                    await c.execute(text(stmt))
                        await db.create_all()
                    else:
                        async with db.engine.connect() as c:
                            await c.execute(text("select 1"))
                    break
                except Exception as exc:
                    log.warning("database not ready (%s), retrying: %s", attempt, exc)
                    await asyncio.sleep(2)
            for hook in startup or []:
                await hook(rt)
            tasks.append(asyncio.create_task(outbox_relay(db.sessionmaker, rt.bus, stop)))
            if handlers:
                tasks.append(asyncio.create_task(run_consumers(db.sessionmaker, rt.bus, settings.APP_NAME, handlers, stop)))
        else:
            for hook in startup or []:
                await hook(rt)
        for bg in background or []:
            tasks.append(asyncio.create_task(bg(rt, stop)))
        log.info("%s started", settings.APP_NAME)
        try:
            yield
        finally:
            stop.set()
            for t in tasks:
                t.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
            if use_db:
                await get_database().dispose()
            await rt.bus.close()
            await rt.redis.aclose()

    app = FastAPI(title=f"InsuraSafe {title}", version="1.0.0", lifespan=lifespan,
                  docs_url="/docs", openapi_url="/openapi.json")
    app.state.rt = rt
    install_error_handlers(app)
    instrument(app, settings)
    app.add_middleware(CORSMiddleware, allow_origins=settings.cors_origins, allow_credentials=True,
                       allow_methods=["*"], allow_headers=["*"], expose_headers=["ETag", "X-Correlation-Id", "Location"])

    @app.middleware("http")
    async def correlation_and_headers(request: Request, call_next):
        cid = request.headers.get("x-correlation-id") or str(uuid.uuid4())
        request.state.correlation_id = cid
        token = correlation_id_var.set(cid)
        start = time.perf_counter()
        try:
            response = await call_next(request)
        finally:
            correlation_id_var.reset(token)
        response.headers["X-Correlation-Id"] = cid
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Cache-Control"] = response.headers.get("Cache-Control", "no-store")
        route = request.scope.get("route")
        observe_request(settings.APP_NAME, request.method, getattr(route, "path", "unmatched"), response.status_code, time.perf_counter() - start)
        if not request.url.path.startswith("/health") and request.url.path != "/metrics":
            log.info("request", extra={"method": request.method, "path": request.url.path, "status": response.status_code,
                                       "duration_ms": round((time.perf_counter() - start) * 1000, 1)})
        return response

    @app.get("/health/live", tags=["Health"])
    async def live() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/health/ready", tags=["Health"])
    async def ready() -> Any:
        checks: dict[str, str] = {}
        try:
            await rt.redis.ping()
            checks["redis"] = "ok"
        except Exception:
            checks["redis"] = "down"
        if use_db:
            try:
                async with get_database().engine.connect() as c:
                    await c.execute(text("select 1"))
                checks["database"] = "ok"
            except Exception:
                checks["database"] = "down"
        status = "ok" if all(v == "ok" for v in checks.values()) else "down"
        from fastapi.responses import JSONResponse

        return JSONResponse({"status": status, "checks": checks}, status_code=200 if status == "ok" else 503)

    for r in routers:
        app.include_router(r)
    return app
