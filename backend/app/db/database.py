import os
from sqlalchemy import create_engine
from sqlalchemy.orm import declarative_base, sessionmaker

from app.core.config import settings

# Configure connection pooling suitable for Supabase + Render Free (512 MB RAM)
# pool_pre_ping=True verifies connections before usage, eliminating stale drops from Supabase.
# pool_size=5 and max_overflow=5 ensure connection count stays within free tier connection limits.
raw_url = settings.DATABASE_URL or "postgresql+psycopg://localhost/placeholder"
if raw_url.startswith("postgres://"):
    raw_url = raw_url.replace("postgres://", "postgresql+psycopg://", 1)
elif raw_url.startswith("postgresql://") and not raw_url.startswith("postgresql+"):
    raw_url = raw_url.replace("postgresql://", "postgresql+psycopg://", 1)

database_url = raw_url

engine = create_engine(
    database_url,
    connect_args={
        "prepare_threshold": None,
        "sslmode": "require",
    },
    pool_pre_ping=True,
    pool_size=5,
    max_overflow=5,
    pool_recycle=300,
)

SessionLocal = sessionmaker(
    autocommit=False,
    autoflush=False,
    bind=engine,
)

Base = declarative_base()


def get_db():
    if not settings.DATABASE_URL:
        raise RuntimeError("DATABASE_URL environment variable is missing.")
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
