"""API error type: rendered as {"error": code} with the given status."""
from __future__ import annotations


class ApiError(Exception):
    def __init__(self, status: int, code: str):
        super().__init__(code)
        self.status = status
        self.code = code
