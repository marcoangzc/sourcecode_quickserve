"""QuickServe API – FastAPI app: CORS, error handlers and all routers."""
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from app.core.config import get_config
from app.core.errors import install_error_handlers
from app.routers import auth, home, ingredients, members, menu, orders, payments, queue, reports, settings, splits, staff, tables

cfg = get_config()
app = FastAPI(title="QuickServe API", version="1.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=[o.strip() for o in cfg.cors_origins.split(",") if o.strip()],
    allow_methods=["*"],
    allow_headers=["*"],
)
install_error_handlers(app)

for r in (auth, staff, home, settings, tables, menu, ingredients, orders, payments, members, queue, splits, reports):
    app.include_router(r.router)

if cfg.storage_backend == "local":           # development only: serve uploaded dish photos
    media = Path(__file__).resolve().parent.parent / "media"
    media.mkdir(exist_ok=True)
    app.mount("/media", StaticFiles(directory=media), name="media")


@app.get("/api/health")
def health():
    return {"ok": True}
