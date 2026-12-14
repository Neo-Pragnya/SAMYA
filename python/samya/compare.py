"""Paired comparison of two results of the same kind."""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

from samya._bridge import call
from samya._common import document_reader, to_document
from samya.capacity import AllocationResult
from samya.mechanics import FractureResult

__all__ = ["Comparison", "compare"]


@dataclass(frozen=True)
class Comparison:
    """What changed from ``baseline`` to ``candidate``. Deltas are candidate minus baseline, ``None`` when
    either side is unknown."""

    kind: str
    baseline_sha256: str
    candidate_sha256: str
    same_model: bool
    same_scenario: bool
    same_solver: bool
    changed: tuple[str, ...]
    fields: Mapping[str, Any]
    deltas: Mapping[str, Any]
    result_sha256: str
    _raw: Mapping[str, Any] = field(repr=False, compare=False)

    def to_dict(self) -> dict[str, Any]:
        return json.loads(json.dumps(self._raw))  # type: ignore[no-any-return]

    @classmethod
    @document_reader("comparison")
    def from_dict(cls, data: Mapping[str, Any]) -> Comparison:
        return cls(
            kind=str(data["kind"]),
            baseline_sha256=str(data["baseline_sha256"]),
            candidate_sha256=str(data["candidate_sha256"]),
            same_model=bool(data["same_model"]),
            same_scenario=bool(data["same_scenario"]),
            same_solver=bool(data["same_solver"]),
            changed=tuple(data["changed"]),
            fields=dict(data["fields"]),
            deltas=dict(data["deltas"]),
            result_sha256=str(data["result_sha256"]),
            _raw=json.loads(json.dumps(data)),
        )


Result = AllocationResult | FractureResult


def compare(baseline: Result, candidate: Result) -> Comparison:
    """Compare two results of the same kind. Each result's ``result_sha256`` is verified first."""
    kinds = (AllocationResult, FractureResult)
    request = {
        "baseline": to_document(baseline, kinds, "baseline"),
        "candidate": to_document(candidate, kinds, "candidate"),
    }
    raw = call("compare", request)
    return Comparison.from_dict(raw)
