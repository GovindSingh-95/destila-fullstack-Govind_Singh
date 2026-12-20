import os
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker, declarative_base

# Default to SQLite so the app runs with zero infrastructure (no Docker required).
# Set DATABASE_URL=postgresql+psycopg2://user:pass@host:5432/db to use Postgres.
DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./destila.db")

connect_args = {"check_same_thread": False} if DATABASE_URL.startswith("sqlite") else {}
engine = create_engine(DATABASE_URL, connect_args=connect_args, pool_pre_ping=True)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()