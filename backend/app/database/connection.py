from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.database.connection_args import get_connect_args
from app.database.urls import resolve_database_url

__all__ = ["SessionLocal", "engine", "resolve_database_url"]


engine = create_engine(
    resolve_database_url(),
    pool_pre_ping=True,
    pool_size=4,
    max_overflow=2,
    pool_timeout=3,
    pool_recycle=300,
    hide_parameters=True,
    connect_args=get_connect_args(),
)

SessionLocal = sessionmaker(
    bind=engine,
    autoflush=False,
    autocommit=False,
)