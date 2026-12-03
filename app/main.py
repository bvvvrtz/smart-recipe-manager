import os
from datetime import timedelta
from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import inspect, text
from app.database import engine, Base, SessionLocal
from app.api import inventory, recipes
from app import models


def upgrade_database():
    """Dopasowuje starszą bazę do nowej wersji aplikacji (bez kasowania danych)."""
    inspector = inspect(engine)
    if "fridge_items" not in inspector.get_table_names():
        return

    columns = [c["name"] for c in inspector.get_columns("fridge_items")]
    if "expires_on" not in columns:
        with engine.begin() as conn:
            conn.execute(text("ALTER TABLE fridge_items ADD COLUMN expires_on VARCHAR"))

    # Produkty dodane przed tą zmianą: data ważności = dziś + zapisana liczba dni
    db = SessionLocal()
    try:
        today = models.today_local()
        old_items = db.query(models.FridgeItem).filter(models.FridgeItem.expires_on.is_(None)).all()
        for item in old_items:
            days = item.initial_days if item.initial_days is not None else 5
            item.expires_on = (today + timedelta(days=days)).isoformat()
        if old_items:
            db.commit()
    finally:
        db.close()


# Automatyczne tworzenie tabel w bazie danych przy starcie
Base.metadata.create_all(bind=engine)
upgrade_database()

# Publiczna strona z opisem API (/docs) jest wyłączona, żeby nie podpowiadać nikomu,
# jak obejść aplikację. Do testów na komputerze: ustaw zmienną ENABLE_API_DOCS=1.
_docs_enabled = os.getenv("ENABLE_API_DOCS") == "1"
app = FastAPI(
    title="Smart Fridge AI Pro",
    docs_url="/docs" if _docs_enabled else None,
    redoc_url="/redoc" if _docs_enabled else None,
    openapi_url="/openapi.json" if _docs_enabled else None,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(inventory.router)
app.include_router(recipes.router)

@app.get("/")
def serve_home():
    return FileResponse(
        "app/index.html",
        headers={
            "Cache-Control": "no-cache, no-store, must-revalidate",
            "Pragma": "no-cache",
            "Expires": "0",
        }
    )