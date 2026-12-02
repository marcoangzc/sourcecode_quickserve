# Import every model once so SQLAlchemy knows all tables (foreign keys across modules).
from app.models import shared, tables, inventory, menu, membership, payment, orders  # noqa: F401
