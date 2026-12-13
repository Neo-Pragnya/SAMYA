"""Type stub for the Rust extension module (crates/samya-python)."""

__version__: str

def execute(operation: str, request_json: str) -> str:
    """Run one operation on a JSON request; returns a JSON envelope ``{"ok": ..., "result" | "error": ...}``."""

def core_version() -> str:
    """Version of the Rust core."""

# --- mechanics (Stage B) ---
def execute_parts(operation: str, request_json: str) -> tuple[str, list[str] | None]:
    """Like ``execute``; a large result record (a fracture result's ``rounds``) comes back separately, one
    canonical JSON text per element, and is absent from the envelope's result."""
