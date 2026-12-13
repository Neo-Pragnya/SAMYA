"""The specification's conformance runner protocol.

``run_conformance(operation, input)`` returns the small projection the golden vectors compare:
``{"status", "recovered", "unmet"}`` for ``capacity`` and ``{"state", "removed_batches", "reaction_N"}`` for
``fracture``. ``adapter_main()`` reads one ``{"operation", "input"}`` object from stdin and writes exactly one
JSON result to stdout.
"""

from __future__ import annotations

import json
import sys
from typing import Any, TextIO

from samya._bridge import call
from samya.errors import SamyaError

__all__ = ["SUITES", "adapter_main", "run_conformance"]

#: Vector suites SAMYA answers.
SUITES = ("capacity", "fracture")


def run_conformance(operation: str, data: Any) -> dict[str, Any]:
    """Run one vector through the full model and project the result."""
    return call("conformance", {"operation": operation, "input": data})


def adapter_main(stdin: TextIO | None = None, stdout: TextIO | None = None) -> int:
    """Runner protocol: exit 0 with one JSON result; exit 2 with a JSON error on stderr for invalid input."""
    src = stdin if stdin is not None else sys.stdin
    out = stdout if stdout is not None else sys.stdout
    try:
        request = json.loads(src.read())
        if not isinstance(request, dict):
            raise SamyaError("validation.field", 'expected {"operation": ..., "input": ...}')
        result = run_conformance(str(request.get("operation")), request.get("input"))
    except (SamyaError, json.JSONDecodeError) as exc:
        code = getattr(exc, "code", "validation.invalid_json")
        sys.stderr.write(json.dumps({"error": {"code": code, "message": str(exc)}}) + "\n")
        return 2
    out.write(json.dumps(result) + "\n")
    out.flush()
    return 0
