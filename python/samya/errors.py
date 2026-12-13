"""Typed exceptions raised when a request cannot be evaluated.

A valid problem with a bad outcome (unknown capacity, no load path, an exhausted budget) is a result status,
never an exception.
"""

from __future__ import annotations

from typing import Any

__all__ = [
    "SamyaError",
    "UnsupportedFeatureError",
    "UnsupportedVersionError",
    "ValidationError",
    "error_from_payload",
]


class SamyaError(Exception):
    """Base class. ``code`` is stable and machine-readable; ``message`` is for people."""

    def __init__(self, code: str, message: str, path: str = "", details: Any = None) -> None:
        super().__init__(f"{code}: {message}" + (f" (at {path})" if path else ""))
        self.code = code
        self.message = message
        self.path = path
        self.details = details


class ValidationError(SamyaError):
    """The input is invalid: a value outside its domain, mixed or undeclared units, duplicate IDs, bad JSON."""


class UnsupportedVersionError(SamyaError):
    """A document names a schema major this release does not read."""


class UnsupportedFeatureError(SamyaError):
    """The request is valid but uses a feature this release does not implement (or an unknown operation)."""


def error_from_payload(payload: dict[str, Any]) -> SamyaError:
    """Build the matching exception from the core's error object."""
    code = str(payload.get("code", "internal"))
    args = (
        code,
        str(payload.get("message", "")),
        str(payload.get("path", "")),
        payload.get("details"),
    )
    if code.startswith("validation."):
        return ValidationError(*args)
    if code == "unsupported.schema_version":
        return UnsupportedVersionError(*args)
    if code.startswith("unsupported."):
        return UnsupportedFeatureError(*args)
    return SamyaError(*args)
