from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, sessionmaker
from app.config import settings

# pool_pre_ping avoids stale connection drops with hosted Postgres (Supabase)
engine = create_engine(settings.DATABASE_URL, pool_pre_ping=True)

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


class Base(DeclarativeBase):
    pass


def get_db():
    """FastAPI dependency: opens one DB session per request and always closes it."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()