"""Provider-scoped storage isolated from historical sessions and lap traces."""
from datetime import datetime
from sqlalchemy import CheckConstraint, DateTime, ForeignKeyConstraint, Index, Integer, JSON, String
from sqlalchemy.orm import Mapped, mapped_column
from app.database.base import Base


class LiveSessionModel(Base):
    __tablename__ = "live_sessions"
    source: Mapped[str] = mapped_column(String(256), primary_key=True)
    session_key: Mapped[int] = mapped_column(Integer, primary_key=True)
    manifest: Mapped[dict] = mapped_column(JSON, nullable=False)
    __table_args__ = (CheckConstraint("session_key > 0", name="ck_live_session_key_positive"),)


class LiveObservationModel(Base):
    __tablename__ = "live_observations"
    record_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    source: Mapped[str] = mapped_column(String(256), nullable=False)
    session_key: Mapped[int] = mapped_column(Integer, nullable=False)
    driver_number: Mapped[int] = mapped_column(Integer, nullable=False)
    topic: Mapped[str] = mapped_column(String(20), nullable=False)
    observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    evidence: Mapped[dict] = mapped_column(JSON, nullable=False)
    __table_args__ = (
        ForeignKeyConstraint(["source", "session_key"], ["live_sessions.source", "live_sessions.session_key"], ondelete="CASCADE"),
        CheckConstraint("driver_number > 0", name="ck_live_driver_positive"),
        CheckConstraint("topic IN ('car_data', 'location', 'timing')", name="ck_live_topic"),
        Index("ix_live_observations_session_time", "source", "session_key", "observed_at"),
        Index("ix_live_observations_driver_time", "source", "session_key", "driver_number", "observed_at"),
    )
