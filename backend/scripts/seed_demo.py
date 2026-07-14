from app.db import models
from app.db.database import Base, SessionLocal, engine


def main():
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        users = []
        for name, email in [
            ("Demo Sender", "sender@demo.local"),
            ("Demo Receiver", "receiver@demo.local"),
        ]:
            user = db.query(models.User).filter(models.User.email == email).first()
            if user is None:
                user = models.User(name=name, email=email)
                db.add(user)
                db.flush()
            users.append(user)

        accounts = []
        for user, balance in zip(users, [100_000, 50_000]):
            account = (
                db.query(models.Account)
                .filter(models.Account.user_id == user.id)
                .first()
            )
            if account is None:
                account = models.Account(user_id=user.id, balance=balance)
                db.add(account)
                db.flush()
            accounts.append(account)

        db.commit()
        print("Demo accounts are ready:")
        for account in accounts:
            print(f"  account_id={account.id}, balance={account.balance / 100:.2f}")
    finally:
        db.close()


if __name__ == "__main__":
    main()
