"""Module 1 – Menu (FR-MN-01..04)."""
from fastapi import APIRouter, Depends, File, Query, UploadFile
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import require_role
from app.models.shared import Staff
from app.repositories import menu_repo
from app.schemas.common import Message
from app.schemas.menu import AvailabilityIn, CategoryIn, CategoryOut, MenuItemIn, MenuItemOut, PhotoRejectIn
from app.services import menu_service

router = APIRouter(tags=["menu"])
owner = require_role("Owner")
staff = require_role("Owner", "Cashier")


# FR-MN-01
@router.get("/api/categories", response_model=list[CategoryOut], dependencies=[Depends(staff)])
def categories(db: Session = Depends(get_db)):
    return menu_repo.categories(db)


# FR-MN-01
@router.post("/api/categories", response_model=CategoryOut, status_code=201, dependencies=[Depends(owner)])
def create_category(body: CategoryIn, db: Session = Depends(get_db)):
    return menu_service.create_category(db, body)


# FR-MN-01
@router.patch("/api/categories/{category_id}", response_model=CategoryOut, dependencies=[Depends(owner)])
def rename_category(category_id: int, body: CategoryIn, db: Session = Depends(get_db)):
    return menu_service.rename_category(db, category_id, body)


# FR-MN-02 – staff dish list, each row has is_best_seller
@router.get("/api/menu-items", response_model=list[MenuItemOut], dependencies=[Depends(staff)])
def list_items(q: str | None = None, category_id: int | None = None, no_photo: bool = False,
               db: Session = Depends(get_db)):
    return menu_service.list_items(db, q, category_id, no_photo)


# FR-MN-03 – how many more plates the current stock allows
@router.get("/api/menu-items/plates-left", dependencies=[Depends(staff)])
def plates_left(db: Session = Depends(get_db)):
    return [{"item_id": k, "plates_left": v} for k, v in menu_repo.plates_left(db).items()]


# FR-MN-03 – "Mark dishes unavailable"; nothing changes until Save
@router.put("/api/menu-items/availability", response_model=Message)
def availability(body: AvailabilityIn, db: Session = Depends(get_db), me: Staff = Depends(staff)):
    n = menu_service.set_availability(db, body, me)
    return Message(message="Saved" if n else "No changes")


# FR-MN-03
@router.get("/api/menu-items/{item_id}", response_model=MenuItemOut, dependencies=[Depends(staff)])
def get_item(item_id: int, db: Session = Depends(get_db)):
    return menu_service.item_detail(db, item_id)


# FR-MN-01 → "Dish added successfully"
@router.post("/api/menu-items", status_code=201, dependencies=[Depends(owner)])
def create_item(body: MenuItemIn, db: Session = Depends(get_db)):
    return {"message": "Dish added successfully", "item": menu_service.create_item(db, body)}


# FR-MN-03 → "Dish updated"
@router.put("/api/menu-items/{item_id}", dependencies=[Depends(owner)])
def update_item(item_id: int, body: MenuItemIn, db: Session = Depends(get_db)):
    return {"message": "Dish updated", "item": menu_service.update_item(db, item_id, body)}


# FR-MN-04 – soft delete
@router.delete("/api/menu-items/{item_id}", response_model=Message, dependencies=[Depends(owner)])
def delete_item(item_id: int, db: Session = Depends(get_db)):
    menu_service.deactivate_item(db, item_id)
    return Message(message="Dish removed from the menu")


# FR-MN-03 – photo (browser already shrank it): `photo` ≈60 KB detail, `thumbnail` ≈10 KB
@router.post("/api/menu-items/{item_id}/photo")
async def upload_photo(item_id: int, photo: UploadFile = File(...), thumbnail: UploadFile | None = File(None),
                       db: Session = Depends(get_db), me: Staff = Depends(staff)):
    detail = await photo.read()
    thumb = await thumbnail.read() if thumbnail else None
    return menu_service.upload_photo(db, item_id, me, detail, thumb)


# FR-MN-03 – undo within 8 s (cashier, with undo_token) or remove (owner)
@router.delete("/api/menu-items/{item_id}/photo")
def delete_photo(item_id: int, undo_token: str | None = Query(None), db: Session = Depends(get_db),
                 me: Staff = Depends(staff)):
    return menu_service.delete_photo(db, item_id, me, undo_token)


# FR-MN-03
@router.post("/api/menu-items/{item_id}/photo/approve", dependencies=[Depends(owner)])
def approve_photo(item_id: int, db: Session = Depends(get_db)):
    return menu_service.approve_photo(db, item_id)


# FR-MN-03
@router.post("/api/menu-items/{item_id}/photo/reject", dependencies=[Depends(owner)])
def reject_photo(item_id: int, body: PhotoRejectIn, db: Session = Depends(get_db)):
    return menu_service.reject_photo(db, item_id, body.reason)


# FR-MN-02 – customer menu (410 "This QR code has expired" for an old token)
@router.get("/api/public/menu")
def public_menu(table_token: str = Query(""), db: Session = Depends(get_db)):
    return menu_service.public_menu(db, table_token)
