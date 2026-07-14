from app.db.database import engine
from sqlalchemy import text

# Drop the old table
with engine.connect() as conn:
    conn.execute(text("DROP TABLE IF EXISTS idempotency_keys"))
    conn.commit()
    print("✓ Dropped old idempotency_keys table")

# Recreate with new schema
from app.db.database import Base
from app.db.models import IdempotencyKey
Base.metadata.create_all(bind=engine)
print("✓ Recreated idempotency_keys table with request_hash column")

# Verify
with engine.connect() as conn:
    result = conn.execute(text("SELECT column_name FROM information_schema.columns WHERE table_name = 'idempotency_keys'"))
    cols = result.fetchall()
    print("✓ Table columns:", [col[0] for col in cols])
