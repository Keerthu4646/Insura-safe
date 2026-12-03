"""Domain events: CloudEvents envelope, transactional outbox, idempotent inbox, Redis Streams / Service Bus drivers.

Producers call `emit(session, type, data, ...)` inside their DB transaction; the outbox relay publishes asynchronously.
Consumers register handlers `{event_type_or_pattern: async fn(session, event)}`; each event is processed once per service
(inbox dedupe) in the same transaction as the handler's writes.
"""
from __future__ import annotations

import asyncio
import contextvars
import json
import logging
from collections.abc import Awaitable, Callable
from datetime import datetime
from typing import Any

from sqlalchemy import DateTime, Integer, String, Text, func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from sqlalchemy.orm import Mapped, mapped_column

from .db import Base, JSONType
from .ids import ulid, utcnow
from .observability import observe_event

log = logging.getLogger("insurasafe.events")

TOPICS = ["identity", "customer", "quote", "premium", "policy", "payment", "claims", "document", "rag",
          "notification", "admin", "audit", "analytics", "ai"]

correlation_id_var: contextvars.ContextVar[str] = contextvars.ContextVar("correlation_id", default="")

Event = dict[str, Any]
Handler = Callable[[AsyncSession, Event], Awaitable[None]]


class OutboxEvent(Base):
    __tablename__ = "outbox"
    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    topic: Mapped[str] = mapped_column(String(40))
    type: Mapped[str] = mapped_column(String(120))
    payload: Mapped[dict[str, Any]] = mapped_column(JSONType)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True, index=True)
    attempts: Mapped[int] = mapped_column(Integer, default=0)


class InboxEvent(Base):
    __tablename__ = "inbox"
    event_id: Mapped[str] = mapped_column(String(40), primary_key=True)
    type: Mapped[str] = mapped_column(String(120))
    processed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    error: Mapped[str | None] = mapped_column(Text, nullable=True)


_service_name = "service"
_tenant = "default"


def configure_events(service_name: str, tenant: str) -> None:
    global _service_name, _tenant
    _service_name, _tenant = service_name, tenant


def emit(session: AsyncSession, type_: str, data: dict[str, Any], *, aggregate_id: str = "", actor_id: str = "",
         subject: str = "", causation_id: str = "") -> Event:
    """Add an event to the outbox (same transaction as the state change). `type_` without prefix, e.g. policy.policy.issued.v1."""
    eid = ulid()
    envelope: Event = {
        "specversion": "1.0", "id": eid, "type": f"insurasafe.{type_}", "source": f"/services/{_service_name}",
        "subject": subject or aggregate_id, "time": utcnow().isoformat(), "datacontenttype": "application/json",
        "tenantid": _tenant, "correlationid": correlation_id_var.get() or eid, "causationid": causation_id,
        "actorid": actor_id or f"svc:{_service_name}", "aggregateid": aggregate_id, "data": data,
    }
    session.add(OutboxEvent(id=eid, topic=type_.split(".")[0], type=envelope["type"], payload=envelope))
    return envelope


def short_type(event: Event) -> str:
    return event["type"].removeprefix("insurasafe.")


# ------------------------------------------------------------------ bus drivers
class EventBus:
    async def publish(self, topic: str, event: Event) -> None: ...
    async def run_consumer(self, group: str, topics: list[str], process: Callable[[Event], Awaitable[None]],
                           stop: asyncio.Event) -> None: ...
    async def close(self) -> None: ...


class RedisStreamsBus(EventBus):
    """Local/dev driver: one Redis stream per topic (`evt:<topic>`), one consumer group per service."""

    def __init__(self, redis: Any) -> None:
        self.r = redis

    async def publish(self, topic: str, event: Event) -> None:
        await self.r.xadd(f"evt:{topic}", {"e": json.dumps(event)}, maxlen=100_000, approximate=True)

    async def run_consumer(self, group, topics, process, stop):
        streams = [f"evt:{t}" for t in topics]
        for s in streams:
            try:
                await self.r.xgroup_create(s, group, id="0", mkstream=True)
            except Exception as exc:  # BUSYGROUP = already exists
                if "BUSYGROUP" not in str(exc):
                    raise
        consumer = f"{group}-1"
        last_reclaim = 0.0
        while not stop.is_set():
            try:
                loop_t = asyncio.get_running_loop().time()
                batches = []
                if loop_t - last_reclaim > 10:  # retry messages left pending (failed handlers)
                    last_reclaim = loop_t
                    for s in streams:
                        res = await self.r.xautoclaim(s, group, consumer, min_idle_time=5000, start_id="0-0", count=20)
                        if res and res[1]:
                            batches.append([s, res[1]])
                resp = await self.r.xreadgroup(group, consumer, {s: ">" for s in streams}, count=50, block=1000)
                batches.extend(resp or [])
                for stream, messages in batches:
                    stream = stream.decode() if isinstance(stream, bytes) else stream
                    for msg_id, fields in messages:
                        raw = fields.get(b"e") or fields.get("e")
                        event = json.loads(raw)
                        try:
                            await process(event)
                            await self.r.xack(stream, group, msg_id)
                        except Exception:
                            key = f"retry:{group}:{event['id']}"
                            n = await self.r.incr(key)
                            await self.r.expire(key, 86400)
                            log.exception("handler failed (attempt %s) for %s", n, event.get("type"))
                            if n >= 5:  # dead-letter
                                await self.r.xadd(f"dlq:{stream}", {"e": raw, "group": group})
                                await self.r.xack(stream, group, msg_id)
            except asyncio.CancelledError:
                raise
            except Exception:
                log.exception("consumer loop error")
                await asyncio.sleep(2)

    async def close(self) -> None:
        return None


class ServiceBusBus(EventBus):
    """Azure driver: topic per domain, subscription per service (created by Terraform with SQL filters)."""

    def __init__(self, connection: str = "", fqdn: str = "") -> None:
        from azure.servicebus.aio import ServiceBusClient

        if connection:
            self.client = ServiceBusClient.from_connection_string(connection)
        else:
            from azure.identity.aio import DefaultAzureCredential

            self.client = ServiceBusClient(fqdn, DefaultAzureCredential())

    async def publish(self, topic: str, event: Event) -> None:
        from azure.servicebus import ServiceBusMessage

        async with self.client.get_topic_sender(topic) as sender:
            await sender.send_messages(ServiceBusMessage(
                json.dumps(event), content_type="application/cloudevents+json", message_id=event["id"],
                application_properties={"type": event["type"]}, session_id=event.get("aggregateid") or None))

    async def run_consumer(self, group, topics, process, stop):
        async def one(topic: str) -> None:
            while not stop.is_set():
                try:
                    async with self.client.get_subscription_receiver(topic, group, max_wait_time=5) as rcv:
                        async for msg in rcv:
                            event = json.loads(str(msg))
                            try:
                                await process(event)
                                await rcv.complete_message(msg)
                            except Exception:
                                log.exception("handler failed for %s", event.get("type"))
                                await rcv.abandon_message(msg)  # broker redelivers; DLQ after max delivery count
                            if stop.is_set():
                                break
                except Exception:
                    log.exception("service bus receiver error on %s", topic)
                    await asyncio.sleep(5)

        await asyncio.gather(*(one(t) for t in topics))

    async def close(self) -> None:
        await self.client.close()


class KafkaBus(EventBus):
    """Kafka / Azure Event Hubs (Kafka endpoint) driver. Topic = domain, consumer group = service, manual commits after
    successful processing, poison messages to `<topic>.dlq` after 5 attempts. Partition key = aggregate id (ordering)."""

    def __init__(self, bootstrap: str, sasl_connection_string: str = "") -> None:
        self.bootstrap = bootstrap
        self.security: dict[str, Any] = {}
        if sasl_connection_string:  # Event Hubs: SASL PLAIN with the namespace connection string
            import ssl

            self.security = {"security_protocol": "SASL_SSL", "sasl_mechanism": "PLAIN", "sasl_plain_username": "$ConnectionString",
                             "sasl_plain_password": sasl_connection_string, "ssl_context": ssl.create_default_context()}
        self._producer: Any = None

    async def _prod(self) -> Any:
        if self._producer is None:
            from aiokafka import AIOKafkaProducer

            self._producer = AIOKafkaProducer(bootstrap_servers=self.bootstrap, acks="all", enable_idempotence=True, **self.security)
            await self._producer.start()
        return self._producer

    async def publish(self, topic: str, event: Event) -> None:
        p = await self._prod()
        await p.send_and_wait(topic, json.dumps(event).encode(), key=(event.get("aggregateid") or event["id"]).encode(),
                              headers=[("type", event["type"].encode())])

    async def run_consumer(self, group, topics, process, stop):
        from aiokafka import AIOKafkaConsumer

        consumer = AIOKafkaConsumer(*topics, bootstrap_servers=self.bootstrap, group_id=group, enable_auto_commit=False,
                                    auto_offset_reset="earliest", **self.security)
        await consumer.start()
        attempts: dict[str, int] = {}
        try:
            while not stop.is_set():
                batch = await consumer.getmany(timeout_ms=1000, max_records=50)
                for tp, msgs in batch.items():
                    for msg in msgs:
                        event = json.loads(msg.value)
                        while True:
                            try:
                                await process(event)
                                break
                            except Exception:
                                n = attempts[event["id"]] = attempts.get(event["id"], 0) + 1
                                log.exception("handler failed (attempt %s) for %s", n, event.get("type"))
                                if n >= 5:
                                    await (await self._prod()).send_and_wait(f"{tp.topic}.dlq", msg.value)
                                    break
                                await asyncio.sleep(min(2 ** n, 30))
                        await consumer.commit()
        finally:
            await consumer.stop()

    async def close(self) -> None:
        if self._producer is not None:
            await self._producer.stop()


# ------------------------------------------------------------------ outbox relay & consumer runtime
async def outbox_relay(sm: async_sessionmaker, bus: EventBus, stop: asyncio.Event) -> None:
    while not stop.is_set():
        try:
            async with sm() as s, s.begin():
                rows = (await s.execute(
                    select(OutboxEvent).where(OutboxEvent.published_at.is_(None)).order_by(OutboxEvent.created_at)
                    .limit(100).with_for_update(skip_locked=True))).scalars().all()
                for row in rows:
                    try:
                        await bus.publish(row.topic, row.payload)
                        row.published_at = utcnow()
                        observe_event(_service_name, "out", row.type, "ok")
                    except Exception:
                        row.attempts += 1
                        observe_event(_service_name, "out", row.type, "error")
                        log.exception("outbox publish failed for %s", row.type)
            if not rows:
                await asyncio.wait_for(stop.wait(), timeout=0.5)
        except TimeoutError:
            pass
        except asyncio.CancelledError:
            raise
        except Exception:
            log.exception("outbox relay error")
            await asyncio.sleep(2)


def _matches(pattern: str, t: str) -> bool:
    if pattern == "*":
        return True
    if pattern.endswith("*"):
        return t.startswith(pattern[:-1])
    return pattern == t


def topics_for(handlers: dict[str, Handler]) -> list[str]:
    if "*" in handlers:
        return TOPICS
    return sorted({p.split(".")[0] for p in handlers})


async def run_consumers(sm: async_sessionmaker, bus: EventBus, group: str, handlers: dict[str, Handler],
                        stop: asyncio.Event) -> None:
    async def process(event: Event) -> None:
        t = short_type(event)
        matched = [h for p, h in handlers.items() if _matches(p, t)]
        if not matched:
            return
        token = correlation_id_var.set(event.get("correlationid", ""))
        try:
            async with sm() as s, s.begin():
                if await s.get(InboxEvent, event["id"]) is not None:
                    return  # duplicate delivery
                for h in matched:
                    await h(s, event)
                s.add(InboxEvent(event_id=event["id"], type=event["type"]))
            observe_event(_service_name, "in", t, "ok")
        finally:
            correlation_id_var.reset(token)

    await bus.run_consumer(group, topics_for(handlers), process, stop)
