from app.db.database import engine
from sqlalchemy import text

with engine.connect() as conn:
    # Get foreign key constraints using PostgreSQL system catalog
    result = conn.execute(text("""
        SELECT 
            tc.constraint_name, 
            kcu.table_name,
            kcu.column_name,
            ccu.table_name AS foreign_table_name,
            ccu.column_name AS foreign_column_name
        FROM information_schema.table_constraints AS tc 
        JOIN information_schema.key_column_usage AS kcu 
            ON tc.constraint_name = kcu.constraint_name 
        JOIN information_schema.constraint_column_usage AS ccu 
            ON ccu.constraint_name = tc.constraint_name
        WHERE tc.table_name = 'ledger_entries' AND tc.constraint_type = 'FOREIGN KEY'
    """))
    
    print("=== FOREIGN KEY CONSTRAINTS ON ledger_entries ===")
    for row in result:
        constraint, table, col, ftable, fcol = row
        print(f"{col} → {ftable}({fcol})")
