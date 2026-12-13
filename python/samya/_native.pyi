"""Type stub for the Rust extension module (crates/samya-python)."""

__version__: str

def execute(operation: str, request_json: str) -> str:
    """Run one operation on a JSON request; returns a JSON envelope ``{"ok": ..., "result" | "error": ...}``."""

def core_version() -> str:
    """Version of the Rust core."""
