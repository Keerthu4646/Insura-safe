from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Any

from insurasafe_common.db import Base, JSONType, TimestampMixin
from sqlalchemy import BigInteger, Boolean, Date, DateTime, ForeignKey, Integer, Numeric, String, Text, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column


class Product(TimestampMixin, Base):
    __tablename__ = "products"
    code: Mapped[str] = mapped_column(String(20), primary_key=True)
    line: Mapped[str] = mapped_column(String(24))
    name: Mapped[str] = mapped_column(String(120))
    summary: Mapped[str] = mapped_column(Text)
    product_version: Mapped[int] = mapped_column(Integer, default=1)
    coverages: Mapped[list[Any]] = mapped_column(JSONType)
    riders: Mapped[list[Any]] = mapped_column(JSONType)
    risk_schema: Mapped[dict[str, Any]] = mapped_column(JSONType)
    si_min: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    si_max: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    si_label: Mapped[str] = mapped_column(String(60))
    claim_types: Mapped[list[Any]] = mapped_column(JSONType)
    claim_docs: Mapped[list[Any]] = mapped_column(JSONType)
    exclusions: Mapped[list[Any]] = mapped_column(JSONType)
    waiting: Mapped[dict[str, Any] | None] = mapped_column(JSONType, nullable=True)
    status: Mapped[str] = mapped_column(String(12), default="ACTIVE")


class CustomerRef(Base):
    __tablename__ = "customer_refs"
    user_id: Mapped[str] = mapped_column(String(40), primary_key=True)
    name: Mapped[str] = mapped_column(String(160), default="")
    email: Mapped[str] = mapped_column(String(254), default="")
    kyc_status: Mapped[str] = mapped_column(String(10), default="NONE")


class Proposal(TimestampMixin, Base):
    __tablename__ = "proposals"
    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    quote_id: Mapped[str] = mapped_column(String(40), unique=True)
    quote_version: Mapped[int] = mapped_column(Integer)
    customer_id: Mapped[str] = mapped_column(String(40), index=True)  # identity user id
    product_code: Mapped[str] = mapped_column(String(20))
    status: Mapped[str] = mapped_column(String(20), index=True)
    risk_score: Mapped[int] = mapped_column(Integer, default=0)
    risk_reasons: Mapped[list[Any]] = mapped_column(JSONType, default=list)
    sum_insured: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    net_premium: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    total_premium: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    currency: Mapped[str] = mapped_column(String(3))
    premium_breakdown: Mapped[dict[str, Any]] = mapped_column(JSONType)
    risk_details: Mapped[dict[str, Any]] = mapped_column(JSONType)
    riders: Mapped[list[Any]] = mapped_column(JSONType, default=list)
    term_years: Mapped[int] = mapped_column(Integer, default=1)
    payment_plan: Mapped[str] = mapped_column(String(12))
    start_date: Mapped[date] = mapped_column(Date)
    declarations: Mapped[dict[str, Any]] = mapped_column(JSONType)
    decided_by: Mapped[str | None] = mapped_column(String(40), nullable=True)
    decision: Mapped[str | None] = mapped_column(String(24), nullable=True)
    decision_reason: Mapped[str | None] = mapped_column(String(60), nullable=True)
    decision_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    exclusions: Mapped[list[Any]] = mapped_column(JSONType, default=list)
    policy_id: Mapped[str | None] = mapped_column(String(40), nullable=True)


class Policy(TimestampMixin, Base):
    __tablename__ = "policies"
    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    policy_no: Mapped[str] = mapped_column(String(24), unique=True)
    proposal_id: Mapped[str] = mapped_column(ForeignKey("proposals.id"), unique=True)
    customer_id: Mapped[str] = mapped_column(String(40), index=True)
    product_code: Mapped[str] = mapped_column(String(20))
    product_name: Mapped[str] = mapped_column(String(120))
    line: Mapped[str] = mapped_column(String(24))
    status: Mapped[str] = mapped_column(String(12), index=True)
    start_date: Mapped[date] = mapped_column(Date)
    end_date: Mapped[date] = mapped_column(Date)
    sum_insured: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    net_premium: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    total_premium: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    currency: Mapped[str] = mapped_column(String(3))
    payment_plan: Mapped[str] = mapped_column(String(12))
    coverages: Mapped[list[Any]] = mapped_column(JSONType)
    riders: Mapped[list[Any]] = mapped_column(JSONType, default=list)
    insured_details: Mapped[dict[str, Any]] = mapped_column(JSONType)
    exclusions: Mapped[list[Any]] = mapped_column(JSONType, default=list)
    renewed_from_id: Mapped[str | None] = mapped_column(String(40), nullable=True)
    renewal_notice_sent: Mapped[bool] = mapped_column(Boolean, default=False)
    issued_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Endorsement(Base):
    __tablename__ = "endorsements"
    __table_args__ = (UniqueConstraint("policy_id", "seq"),)
    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    policy_id: Mapped[str] = mapped_column(ForeignKey("policies.id"), index=True)
    seq: Mapped[int] = mapped_column(Integer)
    type: Mapped[str] = mapped_column(String(24))
    changes: Mapped[dict[str, Any]] = mapped_column(JSONType)
    premium_delta: Mapped[Decimal] = mapped_column(Numeric(14, 2), default=0)
    effective_date: Mapped[date] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(20))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class StatusHistory(Base):
    __tablename__ = "policy_status_history"
    id: Mapped[int] = mapped_column(BigInteger().with_variant(Integer, "sqlite"), primary_key=True, autoincrement=True)
    entity_id: Mapped[str] = mapped_column(String(40), index=True)
    from_status: Mapped[str | None] = mapped_column(String(20), nullable=True)
    to_status: Mapped[str] = mapped_column(String(20))
    reason: Mapped[str | None] = mapped_column(String(200), nullable=True)
    actor_id: Mapped[str] = mapped_column(String(60))
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class PolicyNumberSeq(Base):
    __tablename__ = "policy_number_seq"
    line3: Mapped[str] = mapped_column(String(3), primary_key=True)
    year: Mapped[int] = mapped_column(Integer, primary_key=True)
    last: Mapped[int] = mapped_column(Integer, default=0)
