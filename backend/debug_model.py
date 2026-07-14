from app.db.models import IdempotencyKey

# Check if request_hash is actually a class attribute
print("Class attributes with 'request_hash':")
if hasattr(IdempotencyKey, 'request_hash'):
    print(f"  Found: {IdempotencyKey.request_hash}")
else:
    print("  NOT FOUND!")

print("\nTable columns from SQLAlchemy:")
for col in IdempotencyKey.__table__.columns:
    print(f"  {col.name}: {col.type}")
