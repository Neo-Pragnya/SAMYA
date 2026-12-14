"""Connected components of a distance graph across thresholds (packet SAM-GEOMETRY).

Distances and thresholds are exact decimals: integers or decimal strings such as ``"3.99"`` (binary floats are
refused). Under the inclusive convention a threshold ``t`` connects edges with ``distance <= t``. Mechanical
fields on an edge (``stiffness``, ``strength``) are validated but kept out of the topology projection. All
computation happens in the Rust core.
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any

from samya import _native
from samya._bridge import call_text
from samya._common import Solver, converted, document_reader, encode_json, to_document
from samya.errors import error_from_payload

__all__ = [
    "ComponentResult",
    "DistanceGraph",
    "Edge",
    "PersistencePair",
    "ThresholdCount",
    "ThresholdQuery",
    "component_counts",
    "component_counts_columns",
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
        d = self.distance
        out: dict[str, Any] = {
            "a": self.a,
            "b": self.b,
            "distance": str(d) if type(d) is Decimal else d,
        }
        if self.id is not None:
            out["id"] = self.id
        if self.stiffness is not None:
            out["stiffness"] = _dec(self.stiffness)
        if self.strength is not None:
            out["strength"] = _dec(self.strength)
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
    @document_reader("component result")
    def from_dict(cls, data: Mapping[str, Any]) -> ComponentResult:
        return cls._from_owned(json.loads(json.dumps(data)))

    @classmethod
    @document_reader("component result")
    def _from_owned(cls, data: dict[str, Any]) -> ComponentResult:
        """Build from a document nobody else holds (freshly decoded from the core): no defensive copy."""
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
    request = {
        "graph": to_document(graph, DistanceGraph, "graph"),
        "query": to_document(query, ThresholdQuery, "query"),
    }
    raw = call_text("component_counts", request)
    return ComponentResult._from_owned(raw)


#: An integer column: a ``list`` of ``int``, packed little-endian int64 ``bytes``, or any buffer of 64- or
#: 32-bit integers (``array.array("q")``, a NumPy ``int64``/``int32`` array, a ``memoryview``).
IntColumn = Any


def component_counts_columns(
    a: IntColumn,
    b: IntColumn,
    distance: IntColumn | Sequence[str],
    vertices: int | Sequence[str],
    query: ThresholdQuery | Sequence[ExactDecimal],
    *,
    distance_scale: int = 0,
    graph_id: str = "graph",
    distance_unit: str = "dimensionless",
) -> ComponentResult:
    """Component counts of a graph given as columns, crossing into the core once.

    ``a[i]`` and ``b[i]`` are the vertex indices of edge ``i``; ``vertices`` is the vertex count (vertex ``k`` is
    then named ``str(k)``) or the list of names. ``distance`` is an integer column, each value meaning
    ``d * 10**-distance_scale``, or a list of decimal strings. ``query`` is a :class:`ThresholdQuery` or just the
    thresholds (then with ``partitions=False``).

    The result is byte-identical to :func:`component_counts` on the equivalent :class:`DistanceGraph`: the same
    ``graph_id`` and ``distance_unit``, the vertex names in index order, and one :class:`Edge` per row in row
    order whose distance is the integer itself when ``distance_scale`` is 0, the normalized decimal text
    otherwise, or the given string.
    """
    if not isinstance(query, ThresholdQuery):
        thresholds = query
        query = converted("query", lambda: ThresholdQuery(tuple(thresholds), partitions=False))
    if not isinstance(vertices, int):
        names = vertices
        vertices = converted("vertices", lambda: list(names))
    if isinstance(distance, (list, tuple)) and distance and isinstance(distance[0], (str, Decimal)):
        distance = [str(d) for d in distance]
    elif isinstance(distance, tuple):
        distance = list(distance)
    a = list(a) if isinstance(a, tuple) else a
    b = list(b) if isinstance(b, tuple) else b
    options = {
        "graph_id": graph_id,
        "distance_unit": distance_unit,
        "distance_scale": distance_scale,
        "query": query.to_dict(),
    }
    text = _native.component_counts_columns(a, b, distance, vertices, encode_json(options))
    envelope = json.loads(text)
    if envelope.get("ok") is True:
        return ComponentResult._from_owned(envelope["result"])
    raise error_from_payload(envelope.get("error") or {})
