"""Module 1 – Menu management (Ang Zi Chen). FR-MN-01..04.

Photos: `photo_url` is always the photo customers see. A cashier's photo that
needs the owner's approval waits in `pending_photo_url`, so customers keep
seeing the old photo (or the category icon) until it is approved.
"""
from datetime import timedelta

import jwt
from sqlalchemy.orm import Session

from app.core import clock
from app.core.config import get_config
from app.core.errors import Conflict, NotAllowed, NotFound, ValidationFailed
from app.core.money import qty
from app.core.security import new_token
from app.models.inventory import Ingredient
from app.models.menu import MenuCategory, MenuItem, Recipe
from app.models.shared import Staff
from app.repositories import menu_repo, staff_repo
from app.schemas.menu import (AvailabilityIn, CategoryIn, MenuItemIn, MenuItemOut, PublicCategory, PublicDish,
                              RecipeLineOut)
from app.services import photo_storage, table_service

ALLOWED_TYPES = {"image/jpeg": "jpg", "image/png": "png", "image/webp": "webp"}
ONLY_IMAGES = "Only JPG, PNG or WebP photos"
MAX_PHOTO_BYTES = 400_000      # the browser already shrank it to ≈60 KB; this only stops mistakes
UNDO_SECONDS = 8


# ---------------------------------------------------------------- categories
# FR-MN-01
def create_category(db: Session, data: CategoryIn) -> MenuCategory:
    if menu_repo.category_by_name(db, data.name):
        raise Conflict(f"{data.name} already exists", {"name": f"{data.name} already exists. Choose another name."})
    c = MenuCategory(name=data.name)
    db.add(c)
    db.commit()
    return c


# FR-MN-01
def rename_category(db: Session, category_id: int, data: CategoryIn) -> MenuCategory:
    c = menu_repo.category(db, category_id)
    if c is None:
        raise NotFound("Category not found.")
    other = menu_repo.category_by_name(db, data.name)
    if other and other.category_id != category_id:
        raise Conflict(f"{data.name} already exists", {"name": f"{data.name} already exists. Choose another name."})
    c.name = data.name
    db.commit()
    return c


# ---------------------------------------------------------------- dishes
def best_sellers(db: Session) -> list[int]:
    """FR-MN-02 – top 5 by quantity sold in the last 30 days (same rule everywhere)."""
    return menu_repo.best_seller_ids(db, clock.now() - timedelta(days=30))


def _status(m: MenuItem) -> str:
    """None | Pending (a new photo waits for approval) | Live."""
    if m.pending_photo_url:
        return "Pending"
    return "Live" if m.photo_url else "None"


def to_out(db: Session, m: MenuItem, best: set[int] = frozenset(), plates: dict | None = None,
           counts: dict | None = None, with_recipe: bool = False) -> MenuItemOut:
    return MenuItemOut(
        item_id=m.item_id, category_id=m.category_id, category=m.category.name, name=m.name, price=m.price,
        description=m.description, photo_url=m.photo_url, thumb_url=photo_storage.thumb_url(m.photo_url),
        photo_status=_status(m), photo_note=m.photo_note,
        pending_photo_url=m.pending_photo_url, pending_thumb_url=photo_storage.thumb_url(m.pending_photo_url),
        pending_by=menu_repo.staff_name(db, m.pending_photo_by) if m.pending_photo_url else None,
        pending_at=m.pending_photo_at if m.pending_photo_url else None,
        reward_points=m.reward_points, is_spicy=m.is_spicy, earns_points=m.earns_points,
        is_available=m.is_available, status=m.status, is_best_seller=m.item_id in best,
        plates_left=(plates or {}).get(m.item_id),
        recipe_count=(counts or {}).get(m.item_id, len(m.recipe) if with_recipe else 0),
        recipe=[RecipeLineOut(ingredient_id=r.ingredient_id, name=r.ingredient.name, unit=r.ingredient.unit,
                              qty_used=qty(r.qty_used)) for r in m.recipe] if with_recipe else None)


# FR-MN-02
def list_items(db: Session, q=None, category_id=None, no_photo=False) -> list[MenuItemOut]:
    best = best_sellers(db)
    plates = menu_repo.plates_left(db)
    counts = menu_repo.recipe_counts(db)
    return [to_out(db, m, best, plates, counts) for m in menu_repo.items(db, q, category_id, no_photo)]


def get_item(db: Session, item_id: int, active_only: bool = True) -> MenuItem:
    m = menu_repo.item(db, item_id)
    if m is None or (active_only and m.status != "Active"):
        raise NotFound("Dish not found.")
    return m


# FR-MN-03
def item_detail(db: Session, item_id: int) -> MenuItemOut:
    m = get_item(db, item_id)
    return to_out(db, m, best_sellers(db), menu_repo.plates_left(db), with_recipe=True)


def _check(db: Session, data: MenuItemIn, item_id: int | None = None) -> None:
    errors = {}
    if menu_repo.category(db, data.category_id) is None:
        errors["category_id"] = "Choose a category."
    other = menu_repo.item_by_name(db, data.name)
    if other and other.item_id != item_id:
        errors["name"] = f"{other.name} already exists. Choose another name."     # removed dishes free their name (#21)
    for n, line in enumerate(data.recipe):
        if db.get(Ingredient, line.ingredient_id) is None:
            errors[f"recipe.{n}.ingredient_id"] = "Choose an ingredient."
    if errors:
        if list(errors) == ["name"]:
            raise Conflict(errors["name"], errors)
        raise ValidationFailed(errors)


def _set_recipe(m: MenuItem, data: MenuItemIn) -> None:
    m.recipe = [Recipe(ingredient_id=r.ingredient_id, qty_used=r.qty_used) for r in data.recipe]


# FR-MN-01 – menu_item and recipe saved in ONE database transaction
def create_item(db: Session, data: MenuItemIn) -> MenuItemOut:
    _check(db, data)
    m = MenuItem(category_id=data.category_id, name=data.name, price=data.price, description=data.description,
                 reward_points=data.reward_points, is_spicy=data.is_spicy, earns_points=data.earns_points, photo_status="None",
                 is_available=data.is_available, status="Active")
    _set_recipe(m, data)
    db.add(m)
    db.commit()
    db.refresh(m)
    return to_out(db, m, with_recipe=True)


# FR-MN-03 – same checks; replaces the recipe
def update_item(db: Session, item_id: int, data: MenuItemIn) -> MenuItemOut:
    m = get_item(db, item_id)
    _check(db, data, item_id)
    m.category_id, m.name, m.price = data.category_id, data.name, data.price
    m.description, m.reward_points, m.is_spicy = data.description, data.reward_points, data.is_spicy
    m.earns_points = data.earns_points
    m.recipe.clear()
    db.flush()
    _set_recipe(m, data)
    db.commit()
    db.refresh(m)
    return to_out(db, m, with_recipe=True)


# FR-MN-03 – "Mark dishes unavailable": the whole list is saved at once
def set_availability(db: Session, data: AvailabilityIn, staff: Staff) -> int:
    if staff.role == "Cashier" and not staff_repo.get_settings(db).cashier_unavailable:
        raise NotAllowed("Only the owner can mark dishes unavailable now.")
    changed = 0
    for line in data.items:
        m = get_item(db, line.item_id)
        if m.is_available != line.is_available:
            m.is_available = line.is_available
            changed += 1
    db.commit()
    return changed


# FR-MN-04 – soft delete
def deactivate_item(db: Session, item_id: int) -> None:
    m = get_item(db, item_id)
    order_id = menu_repo.active_order_id(db, item_id)
    if order_id:
        raise Conflict("This dish is in an active order", order_id=order_id,
                       hint=f"Order #{order_id} has it. Mark it unavailable instead.")
    m.status = "Inactive"
    m.is_available = False
    db.commit()


# ---------------------------------------------------------------- photos (FR-MN-03)
def _sniff(data: bytes) -> str | None:
    if data[:3] == b"\xff\xd8\xff":
        return "image/jpeg"
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "image/png"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    return None


def _check_image(data: bytes, field: str) -> str:
    kind = _sniff(data)
    if kind is None:
        raise ValidationFailed({field: ONLY_IMAGES}, ONLY_IMAGES)
    if len(data) > MAX_PHOTO_BYTES:
        raise ValidationFailed({field: "Photo is too large. Choose it again so it can be shrunk."})
    return kind


_PHOTO_FIELDS = ("photo_url", "photo_note", "pending_photo_url", "pending_photo_by", "pending_photo_at")


def _snapshot(m: MenuItem) -> dict:
    return {k: (v.isoformat() if hasattr(v, "isoformat") else v) for k in _PHOTO_FIELDS for v in [getattr(m, k)]}


def _restore(m: MenuItem, snap: dict) -> None:
    from datetime import datetime
    for k in _PHOTO_FIELDS:
        v = snap.get(k)
        setattr(m, k, datetime.fromisoformat(v) if k == "pending_photo_at" and v else v)
    m.photo_status = _status(m)


def _undo_token(m: MenuItem, staff: Staff) -> str:
    payload = {"item": m.item_id, "staff": staff.staff_id, "prev": _snapshot(m),
               "exp": int((clock.now() + timedelta(seconds=UNDO_SECONDS)).timestamp())}
    return jwt.encode(payload, get_config().jwt_secret + ":photo-undo", algorithm="HS256")


def upload_photo(db: Session, item_id: int, staff: Staff, detail: bytes, thumb: bytes | None) -> dict:
    s = staff_repo.get_settings(db)
    if staff.role == "Cashier" and not s.cashier_photos:
        raise NotAllowed("Only the owner can change photos now.")
    m = get_item(db, item_id)
    kind = _check_image(detail, "photo")
    thumb_kind = _check_image(thumb, "thumbnail") if thumb else kind
    undo = _undo_token(m, staff)          # remembers the photo state before this upload
    try:
        store = photo_storage.get_storage()
    except RuntimeError:
        raise Conflict("Photo storage is not set up yet. Ask the owner to add the Supabase key on the server.")
    base = f"{item_id}/{new_token()[:12]}"
    ext = ALLOWED_TYPES[kind]           # both files share one extension so "-detail." ↔ "-thumb." stays exact
    url = store.put(f"{base}-detail.{ext}", detail, kind)
    store.put(f"{base}-thumb.{ext}", thumb or detail, thumb_kind)
    pending = staff.role == "Cashier" and s.photo_approval
    if pending:          # customers keep the live photo until the owner approves
        m.pending_photo_url, m.pending_photo_by, m.pending_photo_at = url, staff.staff_id, clock.now()
    else:
        m.photo_url = url
        m.pending_photo_url = m.pending_photo_by = m.pending_photo_at = None
    m.photo_note = None
    m.photo_status = _status(m)
    db.commit()
    return {"message": "Sent for approval" if pending else "Photo added", "photo_status": m.photo_status,
            "approver": menu_repo.approver_name(db) if pending else None,
            "photo_url": url, "thumb_url": photo_storage.thumb_url(url), "undo_token": undo,
            "undo_seconds": UNDO_SECONDS}


def _delete_files(url: str | None) -> None:
    store = photo_storage.get_storage()
    p = store.path_of(url) if url else None
    if p:
        store.delete([p, p.replace("-detail.", "-thumb.")])


def delete_photo(db: Session, item_id: int, staff: Staff, undo_token: str | None) -> dict:
    """Cashier: undo their upload within 8 s (puts back the previous state).
    Owner: same undo, or remove the live photo at any time."""
    m = get_item(db, item_id)
    if undo_token:
        try:
            u = jwt.decode(undo_token, get_config().jwt_secret + ":photo-undo", algorithms=["HS256"],
                           options={"verify_exp": False})
        except jwt.PyJWTError:
            raise ValidationFailed({"undo_token": "Undo link is not valid."})
        if u["item"] != item_id or u["staff"] != staff.staff_id:
            raise NotAllowed("You can only undo your own upload.")
        if u["exp"] < clock.now().timestamp():
            raise Conflict("Undo is only possible for 8 seconds after adding a photo.")
        prev = u["prev"]
        new_files = {m.photo_url, m.pending_photo_url} - {prev.get("photo_url"), prev.get("pending_photo_url")}
        _restore(m, prev)
        db.commit()
        for f in new_files:
            _delete_files(f)
        return {"message": "Photo upload undone"}
    if staff.role != "Owner":
        raise NotAllowed("Only the owner can remove a dish photo. You can replace it with a new one.")
    old = m.photo_url
    m.photo_url, m.photo_note = None, None
    m.photo_status = _status(m)
    db.commit()
    _delete_files(old)
    return {"message": "Photo removed"}


def approve_photo(db: Session, item_id: int) -> dict:
    m = get_item(db, item_id)
    if not m.pending_photo_url:
        raise Conflict("This dish has no photo waiting for approval.")
    old = m.photo_url
    m.photo_url, m.photo_note = m.pending_photo_url, None
    m.pending_photo_url = m.pending_photo_by = m.pending_photo_at = None
    m.photo_status = _status(m)
    db.commit()
    _delete_files(old)
    return {"message": "Photo approved"}


def reject_photo(db: Session, item_id: int, reason: str) -> dict:
    m = get_item(db, item_id)
    if not m.pending_photo_url:
        raise Conflict("This dish has no photo waiting for approval.")
    old = m.pending_photo_url
    m.pending_photo_url = m.pending_photo_by = m.pending_photo_at = None
    m.photo_note = reason
    m.photo_status = _status(m)
    db.commit()
    _delete_files(old)
    return {"message": "Photo rejected"}


# ---------------------------------------------------------------- customer menu
# FR-MN-02 – sold-out dishes stay visible (is_available=false), never hidden
def public_menu(db: Session, table_token: str) -> dict:
    t = table_service.by_token(db, table_token)
    best = best_sellers(db)
    cats: dict[int, PublicCategory] = {c.category_id: PublicCategory(category_id=c.category_id, name=c.name, dishes=[])
                                       for c in menu_repo.categories(db)}
    for m in menu_repo.items(db):
        cats[m.category_id].dishes.append(PublicDish(
            item_id=m.item_id, name=m.name, price=m.price, description=m.description,
            thumb_url=photo_storage.thumb_url(m.photo_url), photo_url=m.photo_url,
            is_available=m.is_available, is_best_seller=m.item_id in best, is_spicy=m.is_spicy))
    st = staff_repo.get_settings(db)
    return {"table": {"table_id": t.table_id, "label": t.label},
            "rates": {"service_charge_rate": f"{st.service_charge_rate:.2f}", "sst_rate": f"{st.sst_rate:.2f}"},
            "categories": [c for c in cats.values() if c.dishes],
            # #37: the menu's Popular section, best first; only dishes still on the menu
            "popular": [i for i in best if any(d.item_id == i for c in cats.values() for d in c.dishes)][:3]}
