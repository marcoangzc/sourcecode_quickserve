"""Module 2 – Ingredient inventory (FR-IN-01..04) and kitchen waste."""
from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import require_role
from app.models.shared import Staff
from app.schemas.inventory import IngredientIn, StockInIn, StockTakeIn, WasteIn
from app.services import stock_service

router = APIRouter(tags=["inventory"])
owner = require_role("Owner")
kitchen = require_role("Owner", "Kitchen", "Cashier")   # waste from the Kitchen view


# FR-IN-02 – stock list, low rows first
@router.get("/api/ingredients", dependencies=[Depends(owner)])
def list_ingredients(q: str | None = None, low: bool = False, db: Session = Depends(get_db)):
    return stock_service.list_ingredients(db, q, low)["ingredients"]


# FR-IN-02 – the Inventory page (stats + list)
@router.get("/api/ingredients/overview", dependencies=[Depends(owner)])
def overview(q: str | None = None, low: bool = False, db: Session = Depends(get_db)):
    return stock_service.list_ingredients(db, q, low)


# FR-IN-01 → "Ingredient added"
@router.post("/api/ingredients", status_code=201, dependencies=[Depends(owner)])
def create(body: IngredientIn, db: Session = Depends(get_db)):
    return stock_service.create(db, body)


# FR-IN-01
@router.patch("/api/ingredients/{ingredient_id}", dependencies=[Depends(owner)])
def update(ingredient_id: int, body: IngredientIn, db: Session = Depends(get_db)):
    return stock_service.update(db, ingredient_id, body)


# FR-IN-03
@router.get("/api/ingredients/{ingredient_id}/history", dependencies=[Depends(owner)])
def history(ingredient_id: int, db: Session = Depends(get_db)):
    return stock_service.history(db, ingredient_id)


# FR-IN-01 → "Stock-in recorded"
@router.post("/api/ingredients/{ingredient_id}/stock-in")
def stock_in(ingredient_id: int, body: StockInIn, db: Session = Depends(get_db), me: Staff = Depends(owner)):
    return stock_service.stock_in(db, ingredient_id, body, me)


# FR-IN-03 → "Stock adjusted" + difference
@router.post("/api/ingredients/{ingredient_id}/stock-take")
def stock_take(ingredient_id: int, body: StockTakeIn, db: Session = Depends(get_db), me: Staff = Depends(owner)):
    return stock_service.stock_take(db, ingredient_id, body, me)


# FR-IN-04
@router.delete("/api/ingredients/{ingredient_id}", dependencies=[Depends(owner)])
def remove(ingredient_id: int, db: Session = Depends(get_db)):
    return stock_service.remove(db, ingredient_id)


# FR-IN-03 – Record waste form (Kitchen, Owner)
@router.get("/api/waste/ingredients", dependencies=[Depends(kitchen)])
def waste_options(db: Session = Depends(get_db)):
    return stock_service.waste_options(db)


# FR-IN-03 → "Waste recorded"
@router.post("/api/waste")
def waste(body: WasteIn, db: Session = Depends(get_db), me: Staff = Depends(kitchen)):
    return stock_service.waste(db, body, me)
