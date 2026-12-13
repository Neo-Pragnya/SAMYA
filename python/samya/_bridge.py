"""The only place that talks to the native module: JSON text in, JSON text out."""

from __future__ import annotations

import json
from typing import Any

from samya import _native
from samya.errors import SamyaError, error_from_payload

JSONDict = dict[str, Any]


def call(operation: str, request: JSONDict) -> JSONDict:
    """Run ``operation`` in the Rust core and return its result object, or raise the typed error."""
    text = json.dumps(request, ensure_ascii=True, allow_nan=False)
    envelope = json.loads(_native.execute(operation, text))
    if envelope.get("ok") is True:
        result = envelope["result"]
        if not isinstance(result, dict):  # pragma: no cover - the core always returns an object
            raise SamyaError("internal", "the core returned a non-object result")
        return result
    raise error_from_payload(envelope.get("error") or {})


def digest(document: JSONDict) -> str:
    """SHA-256 of a document's canonical JSON, exactly as the core computes model and scenario digests."""
    return str(call("digest", {"document": document})["sha256"])


# --- discrete (Stage B) ---


def call_text(operation: str, request: JSONDict) -> JSONDict:
    """Like :func:`call`, through the core's one-pass text path (sealed results are written once).

    Used for operations whose result has no detached record; see ``samya._parts`` for the ones that do.
    """
    text = json.dumps(request, ensure_ascii=True, allow_nan=False)
    envelope_text, _detached = _native.execute_parts(operation, text)
    envelope = json.loads(envelope_text)
    if envelope.get("ok") is True:
        result = envelope["result"]
        if not isinstance(result, dict):  # pragma: no cover - the core always returns an object
            raise SamyaError("internal", "the core returned a non-object result")
        return result
    raise error_from_payload(envelope.get("error") or {})
