"""Connected components of a distance graph across thresholds (packet SAM-GEOMETRY).

Distances and thresholds are exact decimals: integers or decimal strings such as ``"3.99"`` (binary floats are
refused). Under the inclusive convention a threshold ``t`` connects edges with ``distance <= t``. Mechanical
fields on an edge (``stiffness``, ``strength``) are validated but kept out of the topology projection. All
computation happens in the Rust core.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any

from samya._bridge import call_text
from samya._common import Solver

__all__ = [
    "ComponentResult",
    "DistanceGraph",
    "Edge",
    "PersistencePair",
    "ThresholdCount",
    "ThresholdQuery",
    "component_counts",
]

DISTANCE_GRAPH_SCHEMA = "samya.distance-graph/1"
THRESHOLD_QUERY_SCHEMA = "samya.threshold-query/1"

#: An exact decimal: an integer, decimal text, or a :class:`decimal.Decimal`.
ExactDecimal = int | str | Decimal


def _dec(value: ExactDecimal | float) -> int | str | float:
    return str(value) if isinstance(value, Decimal) else value


@dataclass(frozen=True)
class Edge:
    """An undirected edge with an exact distance and optional mechanical fields."""

    a: str
    b: str
    distance: ExactDecimal
    id: str | None = None
    stiffness: ExactDecimal | None = None
    strength: ExactDecimal | None = None

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {"a": self.a, "b": self.b, "distance": _dec(self.distance)}
        for key in ("id", "stiffness", "strength"):
            value = getattr(self, key)
            if value is not None:
                out[key] = _dec(value)
        return out


@dataclass(frozen=True)
class DistanceGraph:
    """Named vertices and undirected edges with exact distances."""

    graph_id: str
    vertices: tuple[str, ...]
    edges: tuple[Edge, ...]
    distance_unit: str = "dimensionless"
    schema: str = DISTANCE_GRAPH_SCHEMA

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema": self.schema,
            "graph_id": self.graph_id,
            "distance_unit": self.distance_unit,
            "vertices": list(self.vertices),
            "edges": [e.to_dict() for e in self.edges],
        }

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), sort_keys=True)


@dataclass(frozen=True)
class ThresholdQuery:
    """Thresholds to evaluate, the comparison convention, and whether to report partitions."""

    thresholds: tuple[ExactDecimal, ...]
    comparison: str = "inclusive"
    partitions: bool = True
    query_id: str | None = None
    schema: str = THRESHOLD_QUERY_SCHEMA

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "schema": self.schema,
            "thresholds": [_dec(t) for t in self.thresholds],
            "comparison": self.comparison,
            "partitions": self.partitions,
        }
        if self.query_id is not None:
            out["query_id"] = self.query_id
        return out


@dataclass(frozen=True)
class ThresholdCount:
    """Component count (and partition, when requested) at one threshold."""

    threshold: str
    components: int
    partition: tuple[tuple[str, ...], ...] | None


@dataclass(frozen=True)
class PersistencePair:
    """``multiplicity`` components born at ``birth`` and merged at ``death``."""

    birth: str
    death: str
    multiplicity: int


@dataclass(frozen=True)
class ComponentResult:
    """Result of :func:`component_counts`. ``to_dict()`` returns the exact document the core produced."""

    status: str
    comparison: str
    thresholds: tuple[ThresholdCount, ...]
    levels: tuple[tuple[str, int], ...]
    persistence: tuple[PersistencePair, ...]
    essential: int
    topology_sha256: str
    solver: Solver
    input_sha256: str
    result_sha256: str
    schema: str
    _raw: Mapping[str, Any] = field(repr=False, compare=False)

    def counts(self) -> tuple[int, ...]:
        """Component counts in the query's threshold order."""
        return tuple(t.components for t in self.thresholds)

    def to_dict(self) -> dict[str, Any]:
        return json.loads(json.dumps(self._raw))  # type: ignore[no-any-return]

    def to_json(self) -> str:
        return json.dumps(self._raw, sort_keys=True)

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> ComponentResult:
        data = json.loads(json.dumps(data))
        return cls(
            status=str(data["status"]),
            comparison=str(data["comparison"]),
            thresholds=tuple(
                ThresholdCount(
                    t["threshold"],
                    t["components"],
                    tuple(tuple(g) for g in t["partition"]) if "partition" in t else None,
                )
                for t in data["thresholds"]
            ),
            levels=tuple((lv["level"], lv["components"]) for lv in data["levels"]),
            persistence=tuple(
                PersistencePair(p["birth"], p["death"], p["multiplicity"])
                for p in data["persistence"]["pairs"]
            ),
            essential=int(data["persistence"]["essential"]),
            topology_sha256=str(data["topology_sha256"]),
            solver=Solver.from_dict(data["solver"]),
            input_sha256=str(data["input_sha256"]),
            result_sha256=str(data["result_sha256"]),
            schema=str(data["schema"]),
            _raw=data,
        )


def component_counts(graph: DistanceGraph, query: ThresholdQuery) -> ComponentResult:
    """Count connected components at each threshold, with the 0-dimensional persistence summary."""
    raw = call_text("component_counts", {"graph": graph.to_dict(), "query": query.to_dict()})
    return ComponentResult.from_dict(raw)
