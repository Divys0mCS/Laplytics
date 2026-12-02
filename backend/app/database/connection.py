from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.database.connection_args import get_connect_args
from app.database.urls import resolve_database_url

__all__ = ["SessionLocal", "engine", "resolve_database_url"]


engine = create_engine(
    resolve_database_url(),
    pool_pre_ping=True,
    connect_args=get_connect_args(),
)

SessionLocal = sessionmaker(
    bind=engine,
    autoflush=False,
    autocommit=False,
)