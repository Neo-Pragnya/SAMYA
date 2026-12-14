"""The only place that talks to the native module: JSON text in, JSON text out."""

from __future__ import annotations

import json
import math
from collections.abc import Callable
from typing import Any

from samya import _native
from samya._common import check_integers, encode_json
from samya._layout import Layout, write_text, write_texts
from samya.errors import SamyaError, error_from_payload

JSONDict = dict[str, Any]


def call(operation: str, request: JSONDict) -> JSONDict:
    """Run ``operation`` in the Rust core and return its result object, or raise the typed error."""
    text = encode_json(request)
    envelope = json.loads(_native.execute(operation, text))
    if envelope.get("ok") is True:
        result = envelope["result"]
        if not isinstance(result, dict):  # pragma: no cover - the core always returns an object
            raise SamyaError("internal", "the core returned a non-object result")
        return result
    raise error_from_payload(envelope.get("error") or {})


def digest(document: JSONDict) -> str:
    """SHA-256 of a document's canonical JSON, exactly as the core computes model and scenario digests.

    Integers outside [-2**63, 2**64) raise ``ValidationError`` (the core would read them as floats)."""
    check_integers(document)
    return str(call("digest", {"document": document})["sha256"])


# --- discrete ---


def call_text(operation: str, request: JSONDict) -> JSONDict:
    """Like :func:`call`, through the core's one-pass text path (sealed results are written once).

    Used for operations whose result has no detached record; see ``samya._parts`` for the ones that do.
    """
    text = encode_json(request)
    envelope_text, _detached = _native.execute_parts(operation, text)
    envelope = json.loads(envelope_text)
    if envelope.get("ok") is True:
        result = envelope["result"]
        if not isinstance(result, dict):  # pragma: no cover - the core always returns an object
            raise SamyaError("internal", "the core returned a non-object result")
        return result
    raise error_from_payload(envelope.get("error") or {})


_OK_TEXT = '{"ok":true,"result":'
# The member the core returns apart from the result, one text per element (``_native.execute_parts``).
_DETACHED = {"solve_fracture": "rounds", "allocate_capacity_many": "results"}


def write_result(
    operation: str, request: JSONDict, write: Callable[[str], object], indent: int | None
) -> None:
    """Write the result of ``operation`` as ``json.dumps(result, indent=indent, sort_keys=True)`` would, or raise
    the typed error before writing anything.

    The result is laid out from the core's own text a piece at a time (:mod:`samya._layout`), so the whole result
    is never held as Python objects: the command line needs about one copy of its output, not many.
    """
    envelope_text, detached = _native.execute_parts(operation, encode_json(request))
    if not (envelope_text.startswith(_OK_TEXT) and envelope_text.endswith("}")):
        envelope = json.loads(envelope_text)
        if envelope.get("ok") is True:  # pragma: no cover - ok envelopes start with _OK_TEXT
            write(json.dumps(envelope["result"], indent=indent, sort_keys=True))
            return
        raise error_from_payload(envelope.get("error") or {})
    start, end = len(_OK_TEXT), len(envelope_text) - 1
    if detached is None:
        write_text(envelope_text, write, Layout(indent), start, end)
        return
    # The rest of the result is small: write it with a NaN where the detached member goes. ``json.dumps`` writes
    # NaN only for a float NaN, which no result holds, so the key followed by NaN occurs exactly once.
    key = _DETACHED[operation]
    head = json.loads(envelope_text[start:end])
    del envelope_text
    head[key] = math.nan
    place = f'"{key}": NaN'
    before, found, after = json.dumps(head, indent=indent, sort_keys=True).partition(place)
    if not found:  # pragma: no cover - the head is an object
        raise SamyaError("internal", f"the core returned a result without a place for {key}")
    write(f'{before}"{key}": ')
    write_texts(detached, write, Layout(indent, depth=1))
    write(after)


def call_sealed_text(operation: str, request: JSONDict) -> str:
    """The sealed result of ``operation`` as the core's own canonical JSON text, or raise the typed error.

    The core's text path places the sealed text in its envelope unchanged, so it is cut out rather than parsed and
    written again: no Python serialiser is involved.
    """
    envelope_text, _detached = _native.execute_parts(operation, encode_json(request))
    if envelope_text.startswith(_OK_TEXT) and envelope_text.endswith("}"):
        return envelope_text[len(_OK_TEXT) : -1]
    envelope = json.loads(envelope_text)
    if envelope.get("ok") is True:  # pragma: no cover - only text-path operations are passed here
        raise SamyaError("internal", f"{operation} has no canonical text path")
    raise error_from_payload(envelope.get("error") or {})
