"""The tables. What was recorded is written once. What follows from it can be made again."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Any, ClassVar

from sqlalchemy import (
    JSON,
    TIMESTAMP,
    BigInteger,
    CheckConstraint,
    Double,
    ForeignKey,
    Identity,
    MetaData,
    Numeric,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

# In place of a judge, for the verdict that came with a run.
SENDER = "sender"


class Base(DeclarativeBase):
    metadata = MetaData(
        naming_convention={
            "pk": "pk_%(table_name)s",
            "fk": "fk_%(table_name)s_%(column_0_name)s",
            "uq": "uq_%(table_name)s_%(column_0_name)s",
            "ck": "ck_%(table_name)s_%(constraint_name)s",
        }
    )
    type_annotation_map: ClassVar[dict[Any, Any]] = {
        str: Text,
        float: Double,
        Decimal: Numeric,
        datetime: TIMESTAMP(timezone=True),
        dict[str, Any]: JSONB,
    }


class RunRow(Base):
    __tablename__ = "runs"

    # A digest of the plan and the first form, so the same run sent twice is one row.
    id: Mapped[str] = mapped_column(primary_key=True)
    suite: Mapped[str]
    plan: Mapped[dict[str, Any]]
    forms: Mapped[int]
    started_at: Mapped[datetime]
    paid_usd: Mapped[Decimal]
    sent_at: Mapped[datetime] = mapped_column(server_default=func.now())
    closed_at: Mapped[datetime | None]


class EpisodeRow(Base):
    __tablename__ = "episodes"
    __table_args__ = (
        UniqueConstraint("run_id", "agent", "task_id", "attempt"),
        CheckConstraint("attempt > 0", name="attempt"),
        CheckConstraint("ended_at >= started_at", name="ended_at"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    run_id: Mapped[str] = mapped_column(ForeignKey(RunRow.id, ondelete="CASCADE"))
    agent: Mapped[str]
    task_id: Mapped[str]
    attempt: Mapped[int]
    # Of everything the sender said about this form, so another story about it is noticed.
    sha256: Mapped[str]
    started_at: Mapped[datetime]
    ended_at: Mapped[datetime]
    seconds: Mapped[float]
    load_average: Mapped[float]
    error: Mapped[str]
    timed_out: Mapped[bool]
    notes: Mapped[str]
    restarts: Mapped[int]
    lost: Mapped[bool]
    resume_sha256: Mapped[str]
    model: Mapped[dict[str, Any] | None] = mapped_column(JSONB(none_as_null=True))


class EventRow(Base):
    __tablename__ = "events"

    episode_id: Mapped[int] = mapped_column(
        ForeignKey(EpisodeRow.id, ondelete="CASCADE"), primary_key=True
    )
    seq: Mapped[int] = mapped_column(primary_key=True)
    at: Mapped[float]
    kind: Mapped[str]
    field: Mapped[str]
    # Not JSONB, which writes 1e16 and longer numbers in another way.
    value: Mapped[Any | None] = mapped_column(JSON(none_as_null=True))
    load: Mapped[int]
    client_seq: Mapped[int]
    detail: Mapped[dict[str, Any]] = mapped_column(JSON)


class VerdictRow(Base):
    __tablename__ = "verdicts"

    episode_id: Mapped[int] = mapped_column(
        ForeignKey(EpisodeRow.id, ondelete="CASCADE"), primary_key=True
    )
    judge: Mapped[str] = mapped_column(primary_key=True)
    ready: Mapped[bool]
    clean: Mapped[bool]
    accuracy: Mapped[float]
    verdict: Mapped[dict[str, Any]]
    made_at: Mapped[datetime] = mapped_column(server_default=func.now())


class EntryRow(Base):
    """What a closed run brings to the rankings, by one judge."""

    __tablename__ = "entries"

    run_id: Mapped[str] = mapped_column(ForeignKey(RunRow.id, ondelete="CASCADE"), primary_key=True)
    judge: Mapped[str] = mapped_column(primary_key=True)
    entry: Mapped[dict[str, Any]]
    made_at: Mapped[datetime] = mapped_column(server_default=func.now())
