from app.db.database import engine, Base

print("⚠️ Dropping all tables...")
Base.metadata.drop_all(bind=engine)

print("✅ Creating tables again...")
Base.metadata.create_all(bind=engine)

print("🎉 Database reset complete!")