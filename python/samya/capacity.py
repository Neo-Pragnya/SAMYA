"""Capacity allocation (packet SAM-CAPACITY): typed documents and the ``allocate_capacity`` entry point.

All computation happens in the Rust core. This module only converts between frozen dataclasses and JSON.

Tri-state inputs: a resource that is not listed in ``CapacityModel.resources`` is not modeled (no constraint);
a listed resource whose headroom is ``None`` is unknown; ``0`` is a measured binding limit.

Multi-route allocation (SAM-RESOURCE): several fallback routes, per-route resource-use vectors (:class:`Use`), rate and
concurrency resources with units, per-route costs and declared latency bounds (:class:`LatencyComponent`). A
problem that uses none of these is answered by the single-route path, exactly as before.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass, field
from enum import Enum, StrEnum
from typing import Any

from samya._bridge import call_text
from samya._common import Solver, SourceRef, document_reader, sources_from, to_document

__all__ = [
    "ABSENT",
    "Absent",
    "Allocation",
    "AllocationResult",
    "AllocationStatus",
    "Bounds",
    "CapacityModel",
    "Constraint",
    "Incidence",
    "LatencyComponent",
    "LimitingConstraint",
    "Measurement",
    "MissingInput",
    "OutageScenario",
    "Quantity",
    "Resource",
    "Route",
    "RouteReport",
    "SearchStats",
    "Use",
    "Window",
    "allocate_capacity",
]

CAPACITY_MODEL_SCHEMA = "samya.capacity-model/1"
OUTAGE_SCENARIO_SCHEMA = "samya.outage-scenario/1"


@dataclass(frozen=True)
class Measurement:
    """A measured integer whose value may be unknown, with the observation time and a note.

    Use it to keep an expired observation's timestamp: ``Measurement(None, observed_at=..., note="expired")``.
    """

    value: int | None
    observed_at: str | None = None
    note: str | None = None

    def to_json(self) -> int | dict[str, Any] | None:
        if self.observed_at is None and self.note is None:
            return self.value
        out: dict[str, Any] = {"value": self.value}
        if self.observed_at is not None:
            out["observed_at"] = self.observed_at
        if self.note is not None:
            out["note"] = self.note
        return out

    @classmethod
    def from_json(cls, data: Any) -> Measurement:
        if isinstance(data, Mapping):
            return cls(data.get("value"), data.get("observed_at"), data.get("note"))
        return cls(data)


#: A quantity field: a known integer, ``None`` for unknown, or a full :class:`Measurement`.
Quantity = int | None | Measurement


def _quantity_json(q: Quantity) -> int | dict[str, Any] | None:
    return q.to_json() if isinstance(q, Measurement) else q


def _quantity_from(data: Any) -> Quantity:
    return Measurement.from_json(data) if isinstance(data, Mapping) else data


class Absent(Enum):
    """Marks a field that is not given at all (different from ``None``, which means unknown)."""

    ABSENT = "absent"


#: The field is not given (for example an occupancy time that was never supplied).
ABSENT = Absent.ABSENT


@dataclass(frozen=True)
class Use:
    """One entry of a route's resource-use vector: ``amount`` resource units per unit of allocated demand.

    For a concurrency resource (slots) give ``occupancy_s``, the seconds one request holds one slot; ``None``
    means unknown. Leaving it :data:`ABSENT` for a concurrency resource is a units error.
    """

    resource: str
    amount: int = 1
    occupancy_s: Quantity | Absent = ABSENT

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {"resource": self.resource, "amount": self.amount}
        if not isinstance(self.occupancy_s, Absent):
            out["occupancy_s"] = _quantity_json(self.occupancy_s)
        return out

    @classmethod
    @document_reader("use")
    def from_dict(cls, data: Mapping[str, Any]) -> Use:
        occ: Quantity | Absent = (
            _quantity_from(data["occupancy_s"]) if "occupancy_s" in data else ABSENT
        )
        return cls(str(data["resource"]), int(data.get("amount", 1)), occ)


@dataclass(frozen=True)
class LatencyComponent:
    """A declared latency component in milliseconds: ``upper_bound``, ``mean`` or ``distribution``."""

    component: str
    value: Quantity
    kind: str = "upper_bound"

    def to_dict(self) -> dict[str, Any]:
        return {"component": self.component, "value": _quantity_json(self.value), "kind": self.kind}

    @classmethod
    @document_reader("latency component")
    def from_dict(cls, data: Mapping[str, Any]) -> LatencyComponent:
        return cls(str(data["component"]), _quantity_from(data.get("value")), str(data["kind"]))


@dataclass(frozen=True)
class Route:
    """A directed route with endpoint capacity, existing load and the shared resources it consumes."""

    id: str
    capacity: Quantity
    used: Quantity
    resources: tuple[str, ...] = ()
    uses: tuple[Use, ...] = ()
    cost: int | None = None
    latency_ms: tuple[LatencyComponent, ...] | None = None

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "id": self.id,
            "capacity": _quantity_json(self.capacity),
            "used": _quantity_json(self.used),
        }
        if self.resources:
            out["resources"] = list(self.resources)
        if self.uses:
            out["uses"] = [u.to_dict() for u in self.uses]
        if self.cost is not None:
            out["cost"] = self.cost
        if self.latency_ms is not None:
            out["latency_ms"] = [c.to_dict() for c in self.latency_ms]
        return out

    @classmethod
    @document_reader("route")
    def from_dict(cls, data: Mapping[str, Any]) -> Route:
        latency = data.get("latency_ms")
        return cls(
            id=str(data["id"]),
            capacity=_quantity_from(data.get("capacity")),
            used=_quantity_from(data.get("used")),
            resources=tuple(data.get("resources", ())),
            uses=tuple(Use.from_dict(u) for u in data.get("uses", ())),
            cost=data.get("cost"),
            latency_ms=None
            if latency is None
            else tuple(LatencyComponent.from_dict(c) for c in latency),
        )


@dataclass(frozen=True)
class Resource:
    """A shared resource with residual headroom (``None`` = unknown).

    ``kind`` is ``"rate"`` (headroom over the model unit's period, in ``unit`` or the model unit) or
    ``"concurrency"`` (headroom in slots; ``unit`` is required, for example ``"slots"``).
    """

    id: str
    headroom: Quantity
    unit: str | None = None
    kind: str = "rate"

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {"id": self.id, "headroom": _quantity_json(self.headroom)}
        if self.unit is not None:
            out["unit"] = self.unit
        if self.kind != "rate":
            out["kind"] = self.kind
        return out

    @classmethod
    @document_reader("resource")
    def from_dict(cls, data: Mapping[str, Any]) -> Resource:
        return cls(
            id=str(data["id"]),
            headroom=_quantity_from(data.get("headroom")),
            unit=data.get("unit"),
            kind=str(data.get("kind", "rate")),
        )


@dataclass(frozen=True)
class Window:
    """Observation window, UTC whole seconds (``YYYY-MM-DDTHH:MM:SSZ``)."""

    start: str
    end: str

    def to_dict(self) -> dict[str, Any]:
        return {"start": self.start, "end": self.end}


@dataclass(frozen=True)
class CapacityModel:
    """A versioned capacity model in one rate unit."""

    model_id: str
    unit: str
    routes: tuple[Route, ...]
    resources: tuple[Resource, ...] = ()
    window: Window | None = None
    sources: tuple[SourceRef, ...] = ()
    schema: str = CAPACITY_MODEL_SCHEMA
    cost_unit: str | None = None

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "schema": self.schema,
            "model_id": self.model_id,
            "unit": self.unit,
            "routes": [r.to_dict() for r in self.routes],
        }
        if self.resources:
            out["resources"] = [r.to_dict() for r in self.resources]
        if self.window is not None:
            out["window"] = self.window.to_dict()
        if self.sources:
            out["sources"] = [s.to_dict() for s in self.sources]
        if self.cost_unit is not None:
            out["cost_unit"] = self.cost_unit
        return out

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), sort_keys=True)

    @classmethod
    @document_reader("capacity model")
    def from_dict(cls, data: Mapping[str, Any]) -> CapacityModel:
        window = data.get("window")
        return cls(
            model_id=str(data["model_id"]),
            unit=str(data["unit"]),
            routes=tuple(Route.from_dict(r) for r in data["routes"]),
            resources=tuple(Resource.from_dict(r) for r in data.get("resources", ())),
            window=Window(str(window["start"]), str(window["end"])) if window else None,
            sources=sources_from(data),
            schema=str(data.get("schema", CAPACITY_MODEL_SCHEMA)),
            cost_unit=data.get("cost_unit"),
        )


@dataclass(frozen=True)
class OutageScenario:
    """A frozen outage: displaced demand, the approved fallback and the caller's eligibility mask."""

    scenario_id: str
    demand: int
    unit: str
    fallback_routes: tuple[str, ...]
    eligibility: Mapping[str, bool]
    lost_route: str | None = None
    eligibility_ref: str | None = None
    as_of: str | None = None
    model_sha256: str | None = None
    schema: str = OUTAGE_SCENARIO_SCHEMA
    deadline_ms: int | None = None
    max_search_nodes: int | None = None

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "schema": self.schema,
            "scenario_id": self.scenario_id,
            "demand": self.demand,
            "unit": self.unit,
            "fallback_routes": list(self.fallback_routes),
            "eligibility": dict(self.eligibility),
        }
        for key in (
            "lost_route",
            "eligibility_ref",
            "as_of",
            "model_sha256",
            "deadline_ms",
            "max_search_nodes",
        ):
            value = getattr(self, key)
            if value is not None:
                out[key] = value
        return out

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), sort_keys=True)

    @classmethod
    @document_reader("outage scenario")
    def from_dict(cls, data: Mapping[str, Any]) -> OutageScenario:
        return cls(
            scenario_id=str(data["scenario_id"]),
            demand=data["demand"],
            unit=str(data["unit"]),
            fallback_routes=tuple(data["fallback_routes"]),
            eligibility=dict(data["eligibility"]),
            lost_route=data.get("lost_route"),
            eligibility_ref=data.get("eligibility_ref"),
            as_of=data.get("as_of"),
            model_sha256=data.get("model_sha256"),
            schema=str(data.get("schema", OUTAGE_SCENARIO_SCHEMA)),
            deadline_ms=data.get("deadline_ms"),
            max_search_nodes=data.get("max_search_nodes"),
        )


class AllocationStatus(StrEnum):
    """Outcome of an allocation. ``UNKNOWN`` means an input was missing; it is never coerced to zero."""

    COMPLETE = "complete"
    PARTIAL = "partial"
    UNKNOWN = "unknown"
    RESOURCE_LIMITED = "resource_limited"


@dataclass(frozen=True)
class Allocation:
    """Units recovered on one route (``None`` when unknown)."""

    route: str
    recovered: int | None


@dataclass(frozen=True)
class LimitingConstraint:
    """A constraint that bounds the allocation below demand: ``eligibility``, ``route_capacity`` or
    ``shared_resource``."""

    kind: str
    id: str
    available: int


@dataclass(frozen=True)
class MissingInput:
    """An input whose absence made the result unknown, with the original observation time and age."""

    input: str
    reason: str
    observed_at: str | None
    age_s: int | None


@dataclass(frozen=True)
class Incidence:
    """One route's use of a shared resource inside a constraint."""

    route: str
    amount: int
    coefficient: int | str | None
    active: bool
    occupancy_s: int | None = None


@dataclass(frozen=True)
class Constraint:
    """One constraint of the multi-route projection (``demand``, ``route_capacity`` or ``shared_resource``)."""

    kind: str
    id: str
    unit: str
    capacity: int | str | None
    used: int | str | None
    slack: int | None
    binding: bool
    incidences: tuple[Incidence, ...] = ()

    @classmethod
    @document_reader("constraint")
    def from_dict(cls, data: Mapping[str, Any]) -> Constraint:
        return cls(
            kind=str(data["kind"]),
            id=str(data["id"]),
            unit=str(data["unit"]),
            capacity=data["capacity"],
            used=data["used"],
            slack=data["slack"],
            binding=bool(data["binding"]),
            incidences=tuple(
                Incidence(
                    i["route"], i["amount"], i["coefficient"], i["active"], i.get("occupancy_s")
                )
                for i in data.get("incidences", ())
            ),
        )


@dataclass(frozen=True)
class RouteReport:
    """Why a fallback route did or did not receive demand."""

    route: str
    eligible: bool
    timeliness: str
    excluded_by: str | None
    spare: int | None
    recovered: int | None
    latency_upper_ms: int | None = None
    cost_per_unit: int | None = None


@dataclass(frozen=True)
class Bounds:
    """The recovered total is between these values (equal when the answer is known)."""

    recovered_at_least: int
    recovered_at_most: int


@dataclass(frozen=True)
class SearchStats:
    """Branch-and-bound work: nodes used, budget, and whether it ran out."""

    nodes: int
    budget: int
    exhausted: bool


def _missing(items: Any) -> tuple[MissingInput, ...]:
    return tuple(MissingInput(m["input"], m["reason"], m["observed_at"], m["age_s"]) for m in items)


@dataclass(frozen=True)
class AllocationResult:
    """Result of :func:`allocate_capacity`. ``to_dict()`` returns the exact document the core produced."""

    status: AllocationStatus
    decided_by: str
    unit: str
    demand: int
    recovered: int | None
    unmet: int | None
    allocations: tuple[Allocation, ...]
    limiting: tuple[LimitingConstraint, ...]
    missing_inputs: tuple[MissingInput, ...]
    assumptions: tuple[str, ...]
    model_id: str
    scenario_id: str
    solver: Solver
    model_sha256: str
    scenario_sha256: str
    input_sha256: str
    result_sha256: str
    schema: str
    _raw: Mapping[str, Any] = field(repr=False, compare=False)
    unresolved_inputs: tuple[MissingInput, ...] = ()
    constraints: tuple[Constraint, ...] = ()
    routes: tuple[RouteReport, ...] = ()
    bounds: Bounds | None = None
    search: SearchStats | None = None
    cost_total: int | str | None = None
    cost_unit: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return json.loads(json.dumps(self._raw))  # type: ignore[no-any-return]

    def to_json(self) -> str:
        return json.dumps(self._raw, sort_keys=True)

    @classmethod
    @document_reader("allocation result")
    def from_dict(cls, data: Mapping[str, Any]) -> AllocationResult:
        return cls._from_owned(json.loads(json.dumps(data)))

    @classmethod
    @document_reader("allocation result")
    def _from_owned(cls, data: Mapping[str, Any]) -> AllocationResult:
        """Build from a freshly decoded result that nothing else holds (no defensive copy)."""
        bounds = data.get("bounds")
        search = data.get("search")
        cost = data.get("cost") or {}
        return cls(
            status=AllocationStatus(data["status"]),
            decided_by=str(data["decided_by"]),
            unit=str(data["unit"]),
            demand=int(data["demand"]),
            recovered=data["recovered"],
            unmet=data["unmet"],
            allocations=tuple(Allocation(a["route"], a["recovered"]) for a in data["allocations"]),
            limiting=tuple(
                LimitingConstraint(c["kind"], c["id"], c["available"]) for c in data["limiting"]
            ),
            missing_inputs=_missing(data["missing_inputs"]),
            assumptions=tuple(data["assumptions"]),
            model_id=str(data["model_id"]),
            scenario_id=str(data["scenario_id"]),
            solver=Solver.from_dict(data["solver"]),
            model_sha256=str(data["model_sha256"]),
            scenario_sha256=str(data["scenario_sha256"]),
            input_sha256=str(data["input_sha256"]),
            result_sha256=str(data["result_sha256"]),
            schema=str(data["schema"]),
            _raw=data,
            unresolved_inputs=_missing(data.get("unresolved_inputs", ())),
            constraints=tuple(Constraint.from_dict(c) for c in data.get("constraints", ())),
            routes=tuple(
                RouteReport(
                    r["route"],
                    r["eligible"],
                    r["timeliness"],
                    r["excluded_by"],
                    r["spare"],
                    r["recovered"],
                    r["latency_upper_ms"],
                    r["cost_per_unit"],
                )
                for r in data.get("routes", ())
            ),
            bounds=Bounds(bounds["recovered_at_least"], bounds["recovered_at_most"])
            if bounds
            else None,
            search=SearchStats(search["nodes"], search["budget"], search["exhausted"])
            if search
            else None,
            cost_total=cost.get("total"),
            cost_unit=cost.get("unit"),
        )


def allocate_capacity(model: CapacityModel, scenario: OutageScenario) -> AllocationResult:
    """Allocate displaced demand to the approved fallback routes.

    One fallback route with only single-route features takes the single-route path. Several routes, resource-use
    vectors, costs or a deadline take the multi-route solver: maximize completed units, then minimize cost, then
    fill routes in the declared ``fallback_routes`` order.

    Raises :class:`~samya.ValidationError` for invalid input; returns a result with
    ``AllocationStatus.UNKNOWN`` when a missing measurement could change the recovered total, and
    ``AllocationStatus.RESOURCE_LIMITED`` when the search budget runs out before the answer is proved.
    """
    request = {
        "model": to_document(model, CapacityModel, "model"),
        "scenario": to_document(scenario, OutageScenario, "scenario"),
    }
    raw = call_text("allocate_capacity", request)
    return AllocationResult._from_owned(raw)
