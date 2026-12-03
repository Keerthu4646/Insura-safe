"""RFC 9457 Problem Details error model and FastAPI handlers."""
from __future__ import annotations

import logging
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

log = logging.getLogger("insurasafe.errors")
PROBLEM = "application/problem+json"


class ApiError(Exception):
    def __init__(self, status: int, code: str, title: str, detail: str | None = None,
                 errors: list[dict[str, Any]] | None = None) -> None:
        super().__init__(detail or title)
        self.status, self.code, self.title, self.detail, self.errors = status, code, title, detail, errors or []


def not_found(entity: str) -> ApiError:
    return ApiError(404, f"{entity.upper()}_NOT_FOUND", f"{entity.capitalize()} not found")


def conflict(code: str, detail: str) -> ApiError:
    return ApiError(409, code, "State conflict", detail)


def unprocessable(code: str, detail: str, errors: list[dict[str, Any]] | None = None) -> ApiError:
    return ApiError(422, code, "Business rule violation", detail, errors)


def forbidden(code: str = "FORBIDDEN_ROLE", detail: str = "You are not allowed to perform this action") -> ApiError:
    return ApiError(403, code, "Forbidden", detail)


def _body(request: Request, status: int, code: str, title: str, detail: str | None, errors: list) -> dict:
    return {
        "type": f"https://errors.insurasafe.example/{code.lower().replace('_', '-')}",
        "title": title,
        "status": status,
        "detail": detail,
        "instance": request.url.path,
        "code": code,
        "correlation_id": getattr(request.state, "correlation_id", None),
        "errors": errors,
    }


def install_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(ApiError)
    async def _api(request: Request, exc: ApiError) -> JSONResponse:
        headers = {"Retry-After": "30"} if exc.status == 429 else None
        return JSONResponse(_body(request, exc.status, exc.code, exc.title, exc.detail, exc.errors),
                            status_code=exc.status, media_type=PROBLEM, headers=headers)

    @app.exception_handler(RequestValidationError)
    async def _validation(request: Request, exc: RequestValidationError) -> JSONResponse:
        errors = [{"field": ".".join(str(p) for p in e["loc"][1:]) or str(e["loc"]), "message": e["msg"], "code": e["type"]}
                  for e in exc.errors()]
        return JSONResponse(_body(request, 422, "VALIDATION_FAILED", "Validation failed", "Request is invalid", errors),
                            status_code=422, media_type=PROBLEM)

    @app.exception_handler(StarletteHTTPException)
    async def _http(request: Request, exc: StarletteHTTPException) -> JSONResponse:
        code = {404: "NOT_FOUND", 405: "METHOD_NOT_ALLOWED", 401: "AUTH_TOKEN_MISSING"}.get(exc.status_code, "HTTP_ERROR")
        return JSONResponse(_body(request, exc.status_code, code, str(exc.detail), None, []),
                            status_code=exc.status_code, media_type=PROBLEM)

    @app.exception_handler(Exception)
    async def _unhandled(request: Request, exc: Exception) -> JSONResponse:
        log.exception("unhandled error", extra={"path": request.url.path})
        return JSONResponse(_body(request, 500, "INTERNAL_ERROR", "Internal error", "An unexpected error occurred", []),
                            status_code=500, media_type=PROBLEM)
