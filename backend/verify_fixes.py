"""
Verification script to test the transfer endpoint and database constraints
"""
from app.db.database import SessionLocal
from app.db.models import Account, Transaction, LedgerEntry
from sqlalchemy import text, inspect
from app.db.database import engine

db = SessionLocal()

print("=" * 60)
print("VERIFICATION CHECKLIST")
print("=" * 60)

# 1. Check accounts exist
print("\n1. CHECKING ACCOUNTS...")
accounts = db.query(Account).all()
if accounts:
    for acc in accounts:
        print(f"   ✓ Account {acc.id}: balance = ${acc.balance}")
else:
    print("   ✗ NO ACCOUNTS FOUND - Need to create test accounts!")

# 2. Check foreign key constraints
print("\n2. CHECKING FOREIGN KEY CONSTRAINTS...")
with engine.connect() as conn:
    result = conn.execute(text("""
        SELECT 
            tc.constraint_name,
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
    
    for constraint, col, ftable in result:
        expected = "accounts" if col == "account_id" else "transactions"
        status = "✓" if ftable == expected else "✗"
        print(f"   {status} {col} → {ftable}(id) [expected: {expected}]")

# 3. Check idempotency_key table has request_hash
print("\n3. CHECKING IDEMPOTENCY_KEY TABLE...")
from app.db.models import IdempotencyKey
cols = list(IdempotencyKey.__table__.columns.keys())
if 'request_hash' in cols:
    print(f"   ✓ request_hash column exists")
    print(f"   ✓ All columns: {cols}")
else:
    print(f"   ✗ request_hash column MISSING! Columns: {cols}")

# 4. Summary
print("\n" + "=" * 60)
print("READY TO TEST!")
print("=" * 60)
print("\nRun the transfer API with:")
print("""
curl -X POST http://localhost:8000/transfer \\
  -H "idempotency-key: test-transfer-1" \\
  -H "Content-Type: application/json" \\
  -d '{"from_account": 10, "to_account": 20, "amount": 100.0}'
""")

db.close()
