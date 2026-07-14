from app.db.database import Base, engine

# IMPORTANT: import models so SQLAlchemy registers them
from app.db.models import User, Account, Transaction, LedgerEntry, IdempotencyKey

print("Creating tables...")

Base.metadata.create_all(bind=engine)

print("Tables created successfully!")