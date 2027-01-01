"""Isolated, bounded processed session data; no cross-provider identity guess."""
from sqlalchemy import CheckConstraint, Integer, JSON, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base


class HistoricalWeekendModel(Base):
    __tablename__ = "historical_weekend_sessions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    season: Mapped[int] = mapped_column(Integer, nullable=False)
    event: Mapped[str] = mapped_column(String(100), nullable=False)
    session: Mapped[str] = mapped_column(String(30), nullable=False)
    lap_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    weather_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    summary: Mapped[dict] = mapped_column(JSON, nullable=False)
    laps: Mapped[list] = mapped_column(JSON, nullable=False)
    weather: Mapped[list] = mapped_column(JSON, nullable=False)

    __table_args__ = (
        UniqueConstraint("season", "event", "session", name="uq_historical_weekend_scope"),
        CheckConstraint("season >= 1950 AND season <= 2100", name="ck_historical_weekend_season"),
    )
