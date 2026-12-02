"""Passwords (bcrypt, NFR-08), JWT access tokens and random link tokens (NFR-10)."""
import secrets
from datetime import timedelta

import bcrypt
import jwt

from app.core import clock
from app.core.config import get_config


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode(), bcrypt.gensalt(rounds=10)).decode()


def verify_password(password: str, password_hash: str) -> bool:
    try:
        return bcrypt.checkpw(password.encode(), password_hash.encode())
    except ValueError:
        return False


# A fixed hash so a login with an unknown Staff ID takes as long as a wrong password.
_DUMMY_HASH = hash_password("not-a-real-password")


def burn_time() -> None:
    verify_password("x", _DUMMY_HASH)


def create_access_token(staff_id: int, role: str) -> str:
    cfg = get_config()
    now = clock.now()
    payload = {"sub": str(staff_id), "role": role, "iat": int(now.timestamp()),
               "exp": int((now + timedelta(hours=cfg.jwt_hours)).timestamp())}
    return jwt.encode(payload, cfg.jwt_secret, algorithm="HS256")


def decode_access_token(token: str) -> dict | None:
    try:
        payload = jwt.decode(token, get_config().jwt_secret, algorithms=["HS256"],
                             options={"verify_exp": False, "verify_iat": False, "require": ["exp", "sub"]})
    except jwt.PyJWTError:
        return None
    if payload["exp"] <= clock.now().timestamp():      # checked with our clock (8 h session)
        return None
    return payload


def new_token() -> str:
    """32 hex characters = 128 random bits (NFR-10)."""
    return secrets.token_hex(16)
