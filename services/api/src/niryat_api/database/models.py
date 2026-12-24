"""Tables of the application. ``ref_`` tables hold published data and are replaced as a whole."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Any

from sqlalchemy import BigInteger, ForeignKey, Index, Numeric, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from niryat_api.database.base import Base, Created, Id, Name, utc_now

Money = Numeric(18, 4)
#: No real address can end like this (RFC 2606), so it marks visitors who have not registered yet.
GUEST_DOMAIN = "guest.invalid"


class User(Base):
    __tablename__ = "users"

    id: Mapped[Id]
    email: Mapped[str] = mapped_column(String(320), unique=True)
    password_hash: Mapped[str] = mapped_column(String(200))
    name: Mapped[Name]
    locale: Mapped[str] = mapped_column(String(5), default="en")
    is_active: Mapped[bool] = mapped_column(default=True)
    is_staff: Mapped[bool] = mapped_column(default=False)
    created_at: Mapped[Created]

    business: Mapped[Business | None] = relationship(back_populates="owner", cascade="all, delete-orphan")

    @property
    def is_guest(self) -> bool:
        return self.email.endswith(f"@{GUEST_DOMAIN}")


class Business(Base):
    __tablename__ = "businesses"

    id: Mapped[Id]
    owner_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), unique=True)
    name: Mapped[Name]
    iec: Mapped[str] = mapped_column(String(10), default="")
    address: Mapped[str] = mapped_column(String(400), default="")
    state: Mapped[str] = mapped_column(String(60), default="")
    sector: Mapped[str] = mapped_column(String(60), default="")
    created_at: Mapped[Created]

    owner: Mapped[User] = relationship(back_populates="business")
    products: Mapped[list[Product]] = relationship(back_populates="business", cascade="all, delete-orphan")


class Product(Base):
    """Something the business sells, with its bill of materials."""

    __tablename__ = "products"

    id: Mapped[Id]
    business_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("businesses.id", ondelete="CASCADE"), index=True
    )
    name: Mapped[Name]
    code: Mapped[str] = mapped_column(String(10))
    destination: Mapped[str] = mapped_column(String(2), default="DE")
    ex_works_price: Mapped[float | None] = mapped_column(Money)
    fob_price: Mapped[float | None] = mapped_column(Money)
    net_weight_kg: Mapped[float | None] = mapped_column(Money)
    rule_id: Mapped[str | None] = mapped_column(String(200))
    operations: Mapped[list[str]] = mapped_column(default=list)
    materials: Mapped[list[Any]] = mapped_column(default=list)
    last_verdict: Mapped[str | None] = mapped_column(String(20))
    last_criterion: Mapped[str | None] = mapped_column(String(3))
    created_at: Mapped[Created]
    updated_at: Mapped[Created] = mapped_column(onupdate=utc_now)

    business: Mapped[Business] = relationship(back_populates="products")


class Statement(Base):
    """A Statement on Origin (Annex 3-C). The number must never be used twice by one exporter."""

    __tablename__ = "statements"
    __table_args__ = (UniqueConstraint("business_id", "number"),)

    id: Mapped[Id]
    business_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"))
    product_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("products.id", ondelete="SET NULL"))
    number: Mapped[str] = mapped_column(String(40))
    content: Mapped[dict[str, Any]]
    created_at: Mapped[Created]


class Conversation(Base):
    __tablename__ = "conversations"
    __table_args__ = (Index("ix_conversations_user_recent", "user_id", "updated_at"),)

    id: Mapped[Id]
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    title: Mapped[Name]
    created_at: Mapped[Created]
    updated_at: Mapped[Created] = mapped_column(onupdate=utc_now)

    messages: Mapped[list[ChatMessage]] = relationship(
        back_populates="conversation", cascade="all, delete-orphan", order_by="ChatMessage.created_at"
    )


class ChatMessage(Base):
    __tablename__ = "messages"
    __table_args__ = (Index("ix_messages_conversation", "conversation_id", "created_at"),)

    id: Mapped[Id]
    conversation_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("conversations.id", ondelete="CASCADE"))
    role: Mapped[str] = mapped_column(String(12))
    text: Mapped[str] = mapped_column(Text)
    #: Citations, facts, product and guardrail result of an answer.
    details: Mapped[dict[str, Any]] = mapped_column(default=dict)
    rating: Mapped[int | None]
    comment: Mapped[str | None] = mapped_column(String(1000))
    created_at: Mapped[Created]

    conversation: Mapped[Conversation] = relationship(back_populates="messages")


class Job(Base):
    """Background work. Workers claim rows with ``FOR UPDATE SKIP LOCKED`` on PostgreSQL."""

    __tablename__ = "jobs"
    __table_args__ = (Index("ix_jobs_queue", "status", "run_after"),)

    id: Mapped[Id]
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(40))
    status: Mapped[str] = mapped_column(String(12), default="queued")
    payload: Mapped[dict[str, Any]]
    result: Mapped[dict[str, Any] | None]
    error: Mapped[str | None] = mapped_column(String(500))
    attempts: Mapped[int] = mapped_column(default=0)
    run_after: Mapped[Created]
    created_at: Mapped[Created]
    finished_at: Mapped[datetime | None]


class UsageEvent(Base):
    """One row per model call, for daily limits and cost reports."""

    __tablename__ = "usage_events"
    __table_args__ = (Index("ix_usage_user_day", "user_id", "day"), Index("ix_usage_day", "day"))

    id: Mapped[Id]
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    day: Mapped[date]
    kind: Mapped[str] = mapped_column(String(20))
    model: Mapped[str] = mapped_column(String(120))
    input_tokens: Mapped[int] = mapped_column(default=0)
    output_tokens: Mapped[int] = mapped_column(default=0)
    cost_usd: Mapped[float] = mapped_column(Numeric(12, 6), default=0)
    created_at: Mapped[Created]


class AnswerCache(Base):
    """Answers to general questions. Never stores anything that depends on a user's own data."""

    __tablename__ = "answer_cache"

    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    answer: Mapped[dict[str, Any]]
    hits: Mapped[int] = mapped_column(default=0)
    created_at: Mapped[Created]


class RateLimit(Base):
    """How often something was tried in one window of time. The key is a keyed hash, never an address."""

    __tablename__ = "rate_limits"

    key: Mapped[str] = mapped_column(String(40), primary_key=True)
    window: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=False)
    hits: Mapped[int] = mapped_column(default=0)
    created_at: Mapped[Created]


class TariffLine(Base):
    __tablename__ = "ref_tariff_lines"
    __table_args__ = (
        Index("ix_tariff_side_code", "side", "code"),
        Index("ix_tariff_side_hs6", "side", "hs6"),
    )

    line_id: Mapped[str] = mapped_column(String(40), primary_key=True)
    side: Mapped[str] = mapped_column(String(2))
    code: Mapped[str] = mapped_column(String(10))
    chapter: Mapped[str] = mapped_column(String(2))
    hs6: Mapped[str] = mapped_column(String(6))
    description: Mapped[str] = mapped_column(Text)
    full_description: Mapped[str] = mapped_column(Text)
    base_rate: Mapped[str] = mapped_column(Text)
    staging: Mapped[str] = mapped_column(String(60))
    mfn_pct: Mapped[float | None]
    treatment: Mapped[str] = mapped_column(String(20))
    free_from_year: Mapped[int | None]
    gsp_status: Mapped[str | None] = mapped_column(String(20))
    gsp_pct: Mapped[float | None]
    source_doc: Mapped[str] = mapped_column(String(40))
    source_page: Mapped[int]


class CatalogueProduct(Base):
    """One HS6 product group with the names people use for it."""

    __tablename__ = "ref_products"

    hs6: Mapped[str] = mapped_column(String(6), primary_key=True)
    chapter: Mapped[str] = mapped_column(String(2), index=True)
    sector: Mapped[str] = mapped_column(String(60))
    name: Mapped[Name]
    name_hi: Mapped[str] = mapped_column(String(200), default="")
    keywords: Mapped[str] = mapped_column(String(300), default="")
    is_common: Mapped[bool]
    search_text: Mapped[str] = mapped_column(Text)


class Opportunity(Base):
    __tablename__ = "ref_opportunities"
    __table_args__ = (Index("ix_opportunities_rank", "overall_rank"),)

    hs6: Mapped[str] = mapped_column(String(6), primary_key=True)
    chapter: Mapped[str] = mapped_column(String(2), index=True)
    trade_year: Mapped[int]
    score: Mapped[float]
    overall_rank: Mapped[int]
    chapter_rank: Mapped[int]
    eu_import_eur: Mapped[float]
    market_growth: Mapped[float | None]
    india_eur: Mapped[float]
    india_share: Mapped[float]
    india_growth: Mapped[float | None]
    india_eur_per_kg: Mapped[float | None]
    top_rival: Mapped[str | None] = mapped_column(String(20))
    rival_share: Mapped[float | None]
    rival_eur_per_kg: Mapped[float | None]
    mfn_pct: Mapped[float | None]
    today_pct: Mapped[float | None]
    fta_year1_pct: Mapped[float | None]
    fta_year5_pct: Mapped[float | None]
    yearly_saving_eur: Mapped[float]
    quota_lines: Mapped[int]
    is_simple: Mapped[bool]
    duty_score: Mapped[float]
    size_score: Mapped[float]
    presence_score: Mapped[float]
    growth_score: Mapped[float]
    headroom_score: Mapped[float]


class KnowledgePassage(Base):
    __tablename__ = "ref_passages"

    id: Mapped[str] = mapped_column(String(80), primary_key=True)
    note_id: Mapped[str] = mapped_column(String(80))
    title: Mapped[Name]
    heading: Mapped[str] = mapped_column(String(300))
    text: Mapped[str] = mapped_column(Text)
    topics: Mapped[list[str]]
    hs: Mapped[list[str]]
    confidence: Mapped[str] = mapped_column(String(12))
    sources: Mapped[list[Any]]
    content_hash: Mapped[str] = mapped_column(String(64))


class WatchEvent(Base):
    """Official news that the watcher found. A person decides what happens with it."""

    __tablename__ = "watch_events"
    __table_args__ = (Index("ix_watch_status_seen", "status", "seen_at"),)

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    source: Mapped[str] = mapped_column(String(60))
    url: Mapped[str] = mapped_column(String(500))
    title: Mapped[str] = mapped_column(String(1000))
    topics: Mapped[list[str]]
    published_on: Mapped[date | None]
    #: new, published (exporters see it) or ignored
    status: Mapped[str] = mapped_column(String(12), default="new")
    #: What it means for exporters, in one or two sentences.
    comment: Mapped[str] = mapped_column(String(500), default="")
    seen_at: Mapped[Created]


class DataRelease(Base):
    """Which version of the published data is loaded."""

    __tablename__ = "ref_releases"

    name: Mapped[str] = mapped_column(String(40), primary_key=True)
    version: Mapped[str] = mapped_column(String(64))
    rows: Mapped[int]
    loaded_at: Mapped[Created]
