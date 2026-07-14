from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker, declarative_base
from app.core.config import settings


DATABASE_URL = settings.DATABASE_URL

engine = create_engine(DATABASE_URL, pool_pre_ping=True)

SessionLocal = sessionmaker(  #sessionmaker is a factory that creates new database sessions.
    autocommit= False, #Changes are NOT automatically committed to the database.
    autoflush=False,
    bind=engine # Use this database connection engine for all sessions created by SessionLocal
)

# Flush = sending changes to the database without committing.
# Normally:
# SQLAlchemy may auto-flush before queries.
# That means it pushes pending changes to DB automatically.

# Base class for models
Base = declarative_base()

#  Dependencies for FastAPI
def get_db():
    db= SessionLocal()
    try:
        yield db
    finally:
        db.close()

# Code before yield runs first:
# The yielded value (db) is injected into your route
# After the request finishes, the code after yield runs