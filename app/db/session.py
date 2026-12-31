from sqlalchemy import create_engine, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import sessionmaker, declarative_base
from sqlalchemy.orm import Session
import logging
import os

from app.core.config import settings

logger = logging.getLogger(__name__)

SQLALCHEMY_DATABASE_URL = os.getenv("DATABASE_URL") or settings.DATABASE_URL

engine = create_engine(
    SQLALCHEMY_DATABASE_URL,
    pool_pre_ping=True,
    pool_recycle=300,
)

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

Base = declarative_base()

def get_db():
    """
    Yields a database session that defaults to the 'public' schema.
    Essential for globally querying Tenants and Users before routing.
    """
    db = SessionLocal()
    try:
        db.execute(text('SET search_path TO "public"'))
        yield db
    finally:
        db.close()

def reset_search_path(db: Session) -> None:
    """
    Safely resets the PostgreSQL search_path to 'public'.

    Rolls back first if the session is in an inactive or aborted transaction
    state to prevent InFailedSqlTransaction or PendingRollbackError from
    masking route exceptions or poisoning the connection pool.
    """
    try:
        if not db.is_active:
            db.rollback()
        db.execute(text('SET search_path TO "public"'))
    except SQLAlchemyError:
        try:
            db.rollback()
            db.execute(text('SET search_path TO "public"'))
        except SQLAlchemyError:
            logger.exception("Failed to reset PostgreSQL search_path to public.")