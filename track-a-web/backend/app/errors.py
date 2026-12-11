"""Uniform error type: every failure maps to {code, message, correlation_id, field_errors?}."""
from __future__ import annotations

from typing import Any


class AppError(Exception):
    def __init__(
        self,
        status: int,
        code: str,
        message: str,
        field_errors: dict[str, str] | None = None,
        extra: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message
        self.field_errors = field_errors
        self.extra = extra or {}


def not_found(what: str = "object") -> AppError:
    return AppError(404, "not_found", f"{what} not found")


def forbidden(message: str = "not permitted") -> AppError:
    return AppError(403, "forbidden", message)


def conflict(code: str, message: str, **extra: Any) -> AppError:
    return AppError(409, code, message, extra=extra)


def invalid(message: str, field_errors: dict[str, str] | None = None) -> AppError:
    return AppError(422, "invalid", message, field_errors=field_errors)


def version_conflict(current: int | None = None) -> AppError:
    return conflict(
        "version_conflict",
        "This record changed since you loaded it. Reload and re-apply your edits.",
        current_version=current,
    )
