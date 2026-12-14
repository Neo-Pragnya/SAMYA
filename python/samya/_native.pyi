"""Type stub for the Rust extension module (crates/samya-python)."""

__version__: str

def execute(operation: str, request_json: str) -> str:
    """Run one operation on a JSON request; returns a JSON envelope ``{"ok": ..., "result" | "error": ...}``."""

def core_version() -> str:
    """Version of the Rust core."""

# --- discrete ---
from typing import Any  # noqa: E402

def capacity_batch(
    demand: bytes | list[Any],
    capacity: bytes | list[Any],
    used: bytes | list[Any],
    eligible: bytes | list[Any],
    headroom: bytes | list[Any] | None,
    modeled: bytes | list[Any] | None,
    options_json: str,
) -> tuple[str, bytes | None, bytes | None, bytes | None, list[bytes] | None, bytes | None]:
    """Batch capacity allocation: ``(envelope_json, status, recovered, unmet, sealed, offsets)``.

    ``sealed`` is the rows' sealed texts in pieces of whole rows; ``offsets`` index their concatenation."""

# --- mechanics ---
def execute_parts(operation: str, request_json: str) -> tuple[str, list[str] | None]:
    """Like ``execute``; sealed results are written once, and a large result record (a fracture result's ``rounds``) comes back separately, one
    canonical JSON text per element, and is absent from the envelope's result."""

def component_counts_columns(
    a: Any, b: Any, distance: Any, vertices: int | list[str], options_json: str
) -> str:
    """Component counts of a graph given as columns; the same envelope as ``execute("component_counts", ...)``."""
