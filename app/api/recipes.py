from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from typing import List
from app.database import get_db
from app import models, schemas
from app.services.ai_service import generate_recipe_from_ingredients

router = APIRouter(prefix="/recipes", tags=["Recipes"])

@router.post("/generate")
def create_recipe(req: schemas.RecipeGenerateRequest, db: Session = Depends(get_db)):
    active_items = db.query(models.FridgeItem).filter(
        models.FridgeItem.device_id == req.device_id,
        models.FridgeItem.status == "active"
    ).order_by(models.FridgeItem.days_left.asc()).all()
    
    # Produkty po terminie pomijamy – AI nie powinno proponować dań z przeterminowanego jedzenia
    items_data = [
        {"name": item.name, "quantity": item.quantity, "days_left": item.days_left}
        for item in active_items
        if item.days_left >= 0
    ]
    if not active_items:
        raise HTTPException(status_code=400, detail={
            "code": "empty_fridge",
            "message": "Twoja lodówka jest pusta! Dodaj produkty (np. przyciskiem Skanuj), a Szef Kuchni AI coś z nich wyczaruje."
        })
    if not items_data:
        raise HTTPException(status_code=400, detail={
            "code": "only_expired",
            "message": "Wszystkie produkty w Twojej lodówce są po terminie! Usuń je i dodaj świeże, żeby dostać przepis."
        })

    style = req.style if req.style else "Dowolny"

    recipe_data = generate_recipe_from_ingredients(items_data, style, req.avoid_titles)
    if recipe_data is None:
        raise HTTPException(status_code=502, detail={
            "code": "ai_error",
            "message": "Szef Kuchni AI się zaciął i nie udało się przygotować przepisu. Spróbuj jeszcze raz."
        })
    return recipe_data

@router.get("/saved", response_model=List[schemas.SavedRecipeResponse])
def get_saved_recipes(device_id: str, db: Session = Depends(get_db)):
    return db.query(models.SavedRecipe).filter(models.SavedRecipe.device_id == device_id).order_by(models.SavedRecipe.id.desc()).all()

@router.post("/saved", response_model=schemas.SavedRecipeResponse)
def save_recipe(recipe: schemas.SavedRecipeCreate, db: Session = Depends(get_db)):
    db_recipe = models.SavedRecipe(**recipe.model_dump())
    db.add(db_recipe)
    db.commit()
    db.refresh(db_recipe)
    return db_recipe

@router.delete("/saved/{recipe_id}")
def delete_saved_recipe(recipe_id: int, device_id: str, db: Session = Depends(get_db)):
    # Usuwamy tylko przepis należący do tego urządzenia
    db_recipe = db.query(models.SavedRecipe).filter(
        models.SavedRecipe.id == recipe_id,
        models.SavedRecipe.device_id == device_id
    ).first()
    if not db_recipe:
        raise HTTPException(status_code=404, detail="Recipe not found")
    db.delete(db_recipe)
    db.commit()
    return {"message": "Deleted"}