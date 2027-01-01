"""Isolated processed-lap trace store (not an observed telemetry table)."""
from sqlalchemy import CheckConstraint, Integer, JSON, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base


class ProcessedLapModel(Base):
    __tablename__ = "historical_processed_laps"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    season: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    event: Mapped[str] = mapped_column(String(100), nullable=False)
    session: Mapped[str] = mapped_column(String(30), nullable=False)
    provider_session_key: Mapped[int] = mapped_column(Integer, nullable=False)
    provider_meeting_key: Mapped[int] = mapped_column(Integer, nullable=False)
    provider_circuit_key: Mapped[int] = mapped_column(Integer, nullable=False)
    driver_code: Mapped[str] = mapped_column(String(3), nullable=False)
    driver_number: Mapped[int] = mapped_column(Integer, nullable=False)
    lap_number: Mapped[int] = mapped_column(Integer, nullable=False)
    fingerprint: Mapped[str] = mapped_column(String(64), nullable=False)
    summary: Mapped[dict] = mapped_column(JSON, nullable=False)
    samples: Mapped[dict] = mapped_column(JSON, nullable=False)
    __table_args__ = (
        UniqueConstraint("provider_session_key", "driver_code", "lap_number",
                         name="uq_processed_lap_scope"),
        CheckConstraint("season >= 1950 AND season <= 2100", name="ck_processed_lap_season"),
        CheckConstraint("provider_session_key > 0 AND provider_meeting_key > 0 AND provider_circuit_key > 0",
                        name="ck_processed_lap_provider"),
        CheckConstraint("driver_number >= 1 AND driver_number <= 999 AND lap_number >= 1 AND lap_number <= 150",
                        name="ck_processed_lap_identity"),
    )
