from datetime import date, datetime, timedelta
from sqlalchemy import Column, Integer, String, Text, Boolean
from sqlalchemy.ext.hybrid import hybrid_property
from app.database import Base


def today_local() -> date:
    """Dzisiejsza data w Polsce (serwer na Renderze działa w czasie UTC)."""
    try:
        from zoneinfo import ZoneInfo
        return datetime.now(ZoneInfo("Europe/Warsaw")).date()
    except Exception:
        return date.today()


class FridgeItem(Base):
    __tablename__ = "fridge_items"

    id = Column(Integer, primary_key=True, index=True)
    device_id = Column(String, index=True, nullable=False)
    name = Column(String, index=True, nullable=False)
    quantity = Column(String, default="1 szt.")
    status = Column(String, default="active")
    # Ile dni ważności podano przy dodaniu produktu (zostawione dla zgodności ze starą bazą)
    initial_days = Column("days_left", Integer, default=5)
    # Data ważności w formacie RRRR-MM-DD – na jej podstawie liczymy, ile dni zostało
    expires_on = Column(String, index=True)

    @hybrid_property
    def days_left(self) -> int:
        """Ile dni zostało do końca ważności – liczone od dzisiaj, więc samo maleje."""
        if not self.expires_on:
            return self.initial_days if self.initial_days is not None else 5
        return (date.fromisoformat(self.expires_on) - today_local()).days

    @days_left.setter
    def days_left(self, value) -> None:
        days = int(value) if value is not None else 5
        self.initial_days = days
        self.expires_on = (today_local() + timedelta(days=days)).isoformat()

    @days_left.expression
    def days_left(cls):
        # Sortowanie po "dniach do końca" = sortowanie po dacie ważności
        return cls.expires_on

class SavedRecipe(Base):
    __tablename__ = "saved_recipes"

    id = Column(Integer, primary_key=True, index=True)
    device_id = Column(String, index=True, nullable=False)
    title = Column(String, nullable=False)
    prep_time = Column(String)
    calories = Column(String)
    macros = Column(String)
    content = Column(Text, nullable=False)

class ShoppingItem(Base):
    __tablename__ = "shopping_items"

    id = Column(Integer, primary_key=True, index=True)
    device_id = Column(String, index=True, nullable=False)
    name = Column(String, nullable=False)
    bought = Column(Boolean, default=False)

class NutritionGoal(Base):
    __tablename__ = "nutrition_goals"

    id = Column(Integer, primary_key=True, index=True)
    device_id = Column(String, unique=True, index=True, nullable=False)
    calories_goal = Column(Integer, default=2400)
    protein_goal = Column(Integer, default=160)
    fat_goal = Column(Integer, default=75)
    carbs_goal = Column(Integer, default=270)

class MealLog(Base):
    __tablename__ = "meal_logs"

    id = Column(Integer, primary_key=True, index=True)
    device_id = Column(String, index=True, nullable=False)
    date = Column(String, index=True, nullable=False)
    name = Column(String, nullable=False)
    calories = Column(Integer, default=0)
    protein = Column(Integer, default=0)
    fat = Column(Integer, default=0)
    carbs = Column(Integer, default=0)