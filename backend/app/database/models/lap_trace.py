"""Validated historical samples stored together for a single lap."""

from sqlalchemy import JSON, ForeignKey
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base


class LapTraceModel(Base):
    __tablename__ = "lap_traces"

    lap_id: Mapped[int] = mapped_column(
        ForeignKey("laps.lap_id", ondelete="CASCADE"), primary_key=True
    )
    source: Mapped[str] = mapped_column(nullable=False)
    samples: Mapped[list[dict]] = mapped_column(JSON, nullable=False)
