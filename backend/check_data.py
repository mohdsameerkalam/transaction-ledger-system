from app.db.database import SessionLocal
from app.db.models import Account, User

db = SessionLocal()

# Check existing users
users = db.query(User).all()
print("=== EXISTING USERS ===")
if users:
    for u in users:
        print(f"User ID {u.id}: {u.name} ({u.email})")
else:
    print("No users found")

# Check existing accounts
accounts = db.query(Account).all()
print("\n=== EXISTING ACCOUNTS ===")
if accounts:
    for a in accounts:
        print(f"Account ID {a.id}: user_id={a.user_id}, balance={a.balance}")
else:
    print("No accounts found")

db.close()
