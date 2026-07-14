from app.db.database import engine, SessionLocal
from app.db.models import LedgerEntry
from sqlalchemy import text

db = SessionLocal()

# Drop ledger_entries table to recreate with correct FKs
with engine.connect() as conn:
    conn.execute(text("DROP TABLE IF EXISTS ledger_entries CASCADE"))
    conn.commit()
    print("✓ Dropped ledger_entries table")

# Recreate the table with correct schema
from app.db.database import Base
Base.metadata.create_all(bind=engine)
print("✓ Recreated ledger_entries table")

# Verify the constraints
with engine.connect() as conn:
    result = conn.execute(text("""
        SELECT 
            kcu.column_name,
            ccu.table_name AS foreign_table_name
        FROM information_schema.table_constraints AS tc 
        JOIN information_schema.key_column_usage AS kcu 
            ON tc.constraint_name = kcu.constraint_name 
        JOIN information_schema.constraint_column_usage AS ccu 
            ON ccu.constraint_name = tc.constraint_name
        WHERE tc.table_name = 'ledger_entries' AND tc.constraint_type = 'FOREIGN KEY'
        ORDER BY kcu.column_name
    """))
    
    print("\n✓ Verified constraints:")
    for col, ftable in result:
        print(f"  {col} → {ftable}(id)")

db.close()
