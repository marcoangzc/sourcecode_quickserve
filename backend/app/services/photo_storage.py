"""Where dish photos are kept (FR-MN-03).

* "supabase" – Supabase Storage, public bucket `dish-photos` (production).
* "local"    – files under backend/media, served at /media (development).
* "memory"   – kept in a dict (tests).

Each photo is stored twice: a small list thumbnail (≈10 KB) and a detail
photo (≈60 KB), both already shrunk in the browser. `photo_url` in the
database holds the detail URL; the thumbnail URL is the same with
"-thumb" instead of "-detail".
"""
from pathlib import Path

import httpx

from app.core.config import get_config

BUCKET = "dish-photos"
MEDIA_DIR = Path(__file__).resolve().parents[2] / "media"


def thumb_url(detail_url: str | None) -> str | None:
    return detail_url.replace("-detail.", "-thumb.") if detail_url else None


class PhotoStorage:
    def put(self, path: str, data: bytes, content_type: str) -> str:   # returns the public URL
        raise NotImplementedError

    def delete(self, paths: list[str]) -> None:
        raise NotImplementedError

    def path_of(self, url: str) -> str | None:
        raise NotImplementedError


class LocalStorage(PhotoStorage):
    def put(self, path, data, content_type):
        f = MEDIA_DIR / BUCKET / path
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_bytes(data)
        return f"{get_config().public_api_url.rstrip('/')}/media/{BUCKET}/{path}"

    def delete(self, paths):
        for p in paths:
            (MEDIA_DIR / BUCKET / p).unlink(missing_ok=True)

    def path_of(self, url):
        marker = f"/media/{BUCKET}/"
        return url.split(marker, 1)[1] if url and marker in url else None


class SupabaseStorage(PhotoStorage):
    def __init__(self):
        cfg = get_config()
        if not cfg.supabase_url or not cfg.supabase_service_key:
            raise RuntimeError("STORAGE_BACKEND=supabase needs SUPABASE_URL and SUPABASE_SERVICE_KEY "
                               "(Render > Environment). Photos cannot be stored until both are set.")
        self.base = cfg.supabase_url.rstrip("/")
        self.headers = {"Authorization": f"Bearer {cfg.supabase_service_key}", "apikey": cfg.supabase_service_key}

    def put(self, path, data, content_type):
        r = httpx.post(f"{self.base}/storage/v1/object/{BUCKET}/{path}", content=data, timeout=20,
                       headers={**self.headers, "Content-Type": content_type, "x-upsert": "true",
                                "Cache-Control": "max-age=31536000"})
        r.raise_for_status()
        return f"{self.base}/storage/v1/object/public/{BUCKET}/{path}"

    def delete(self, paths):
        if paths:
            httpx.request("DELETE", f"{self.base}/storage/v1/object/{BUCKET}", json={"prefixes": paths},
                          headers=self.headers, timeout=20)

    def path_of(self, url):
        marker = f"/object/public/{BUCKET}/"
        return url.split(marker, 1)[1] if url and marker in url else None


class MemoryStorage(PhotoStorage):
    files: dict[str, bytes] = {}

    def put(self, path, data, content_type):
        self.files[path] = data
        return f"memory://{BUCKET}/{path}"

    def delete(self, paths):
        for p in paths:
            self.files.pop(p, None)

    def path_of(self, url):
        prefix = f"memory://{BUCKET}/"
        return url[len(prefix):] if url and url.startswith(prefix) else None


_storage: PhotoStorage | None = None


def get_storage() -> PhotoStorage:
    global _storage
    if _storage is None:
        kind = get_config().storage_backend
        _storage = {"supabase": SupabaseStorage, "local": LocalStorage}.get(kind, MemoryStorage)()
    return _storage
