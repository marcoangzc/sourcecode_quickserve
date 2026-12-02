"""One error shape for the whole API (API.md section 0):

    {"error": "VALIDATION_FAILED", "message": "...", "fields": {"price": "..."}}
"""
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException


class AppError(Exception):
    status = 400
    code = "VALIDATION_FAILED"

    def __init__(self, message: str, fields: dict | None = None, **extra):
        super().__init__(message)
        self.message = message
        self.fields = fields or {}
        self.extra = extra          # e.g. hint="Order #1042 is still open. Close it first.", order_id=1042


class ValidationFailed(AppError):
    status, code = 400, "VALIDATION_FAILED"

    def __init__(self, fields: dict, message: str = "Please fix the fields below."):
        super().__init__(message, fields)


class NotSignedIn(AppError):
    status, code = 401, "NOT_SIGNED_IN"


class BadCredentials(AppError):
    status, code = 401, "BAD_CREDENTIALS"


class NotAllowed(AppError):
    status, code = 403, "NOT_ALLOWED"


class NotFound(AppError):
    status, code = 404, "NOT_FOUND"


class Conflict(AppError):
    status, code = 409, "CONFLICT"


class Expired(AppError):
    status, code = 410, "EXPIRED"


def _label(name: str) -> str:
    return name.replace("_", " ").capitalize()


def _friendly(err: dict) -> tuple[str, str]:
    """Turn one Pydantic error into (field, message that says how to fix it)."""
    loc = [str(p) for p in err.get("loc", [])
           if p not in ("body", "query", "path") and not any(c in str(p) for c in "[]-")]
    field = ".".join(loc) or "request"
    name = loc[-1] if loc else "value"
    if name.isdigit() and len(loc) > 1:
        name = loc[-2]
    label = _label(name)
    t = err.get("type", "")
    ctx = err.get("ctx") or {}
    if t == "missing":
        return field, f"{label} is required."
    if t == "value_error":
        msg = str(ctx.get("error", err.get("msg", "")))
        return field, msg.removeprefix("Value error, ")
    if t in ("string_too_short",):
        if ctx.get("min_length", 1) <= 1:
            return field, f"{label} is required."
        return field, f"{label} must be at least {ctx['min_length']} characters."
    if t == "string_too_long":
        return field, f"{label} must be {ctx['max_length']} characters or fewer."
    if t in ("greater_than", "greater_than_equal", "less_than", "less_than_equal"):
        words = {"greater_than": "more than", "greater_than_equal": "at least",
                 "less_than": "less than", "less_than_equal": "at most"}[t]
        limit = next(iter(ctx.values()), "")
        return field, f"{label} must be {words} {limit}."
    if t.startswith("int") or t.startswith("decimal") or t.startswith("float"):
        return field, f"{label} must be a number."
    if t == "literal_error" or t == "enum":
        return field, f"{label} must be one of: {ctx.get('expected', '')}."
    if t.startswith("date"):
        return field, f"{label} must be a date (YYYY-MM-DD)."
    if t.startswith("bool"):
        return field, f"{label} must be true or false."
    return field, f"{label} is not valid."


def _body(code: str, message: str, fields: dict | None = None) -> dict:
    return {"error": code, "message": message, "fields": fields or {}}


def install_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(AppError)
    async def app_error(_: Request, exc: AppError):
        return JSONResponse({**_body(exc.code, exc.message, exc.fields), **exc.extra}, status_code=exc.status)

    @app.exception_handler(RequestValidationError)
    async def validation_error(_: Request, exc: RequestValidationError):
        fields: dict[str, str] = {}
        for err in exc.errors():
            f, m = _friendly(err)
            fields.setdefault(f, m)
        return JSONResponse(_body("VALIDATION_FAILED", "Please fix the fields below.", fields), status_code=400)

    @app.exception_handler(StarletteHTTPException)
    async def http_error(_: Request, exc: StarletteHTTPException):
        code = {401: "NOT_SIGNED_IN", 403: "NOT_ALLOWED", 404: "NOT_FOUND", 405: "NOT_FOUND",
                409: "CONFLICT", 410: "EXPIRED"}.get(exc.status_code, "VALIDATION_FAILED")
        msg = exc.detail if isinstance(exc.detail, str) else "Request failed."
        if exc.status_code in (404, 405):
            msg = "Not found."
        return JSONResponse(_body(code, msg), status_code=exc.status_code)
