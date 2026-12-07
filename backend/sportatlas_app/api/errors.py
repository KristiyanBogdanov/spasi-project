"""Error format ``{code, message, details?}`` - no stack traces and no values from the data."""

from __future__ import annotations

from typing import Any


class ApiError(Exception):
    def __init__(
        self, status: int, code: str, message: str, details: dict[str, Any] | None = None, headers: dict[str, str] | None = None
    ):
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message
        self.details = details
        self.headers = headers or {}

    def body(self) -> dict[str, Any]:
        out: dict[str, Any] = {"code": self.code, "message": self.message}
        if self.details is not None:
            out["details"] = self.details
        return out


def invalid(param: str, message: str, **details: Any) -> ApiError:
    return ApiError(422, "invalid_parameter", message, {"parameter": param, **details})


def not_found(message: str, **details: Any) -> ApiError:
    return ApiError(404, "not_found", message, details or None)
