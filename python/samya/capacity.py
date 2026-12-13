"""Capacity allocation (packet SAM-CAPACITY): typed documents and the ``allocate_capacity`` entry point.

All computation happens in the Rust core. This module only converts between frozen dataclasses and JSON.

Tri-state inputs: a resource that is not listed in ``CapacityModel.resources`` is not modeled (no constraint);
a listed resource whose headroom is ``None`` is unknown; ``0`` is a measured binding limit.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any

from samya._bridge import call
from samya._common import Solver, SourceRef, sources_from

__all__ = [
    "Allocation",
    "AllocationResult",
    "AllocationStatus",
    "CapacityModel",
    "LimitingConstraint",
    "Measurement",
    "MissingInput",
    "OutageScenario",
    "Quantity",
    "Resource",
    "Route",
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


@dataclass(frozen=True)
class Route:
    """A directed route with endpoint capacity, existing load and the shared resources it consumes."""

    id: str
    capacity: Quantity
    used: Quantity
    resources: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "id": self.id,
            "capacity": _quantity_json(self.capacity),
            "used": _quantity_json(self.used),
        }
        if self.resources:
            out["resources"] = list(self.resources)
        return out

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> Route:
        return cls(
            id=str(data["id"]),
            capacity=_quantity_from(data.get("capacity")),
            used=_quantity_from(data.get("used")),
            resources=tuple(data.get("resources", ())),
        )


@dataclass(frozen=True)
class Resource:
    """A shared resource with residual headroom (``None`` = unknown)."""

    id: str
    headroom: Quantity

    def to_dict(self) -> dict[str, Any]:
        return {"id": self.id, "headroom": _quantity_json(self.headroom)}

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> Resource:
        return cls(id=str(data["id"]), headroom=_quantity_from(data.get("headroom")))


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
        return out

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), sort_keys=True)

    @classmethod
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

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "schema": self.schema,
            "scenario_id": self.scenario_id,
            "demand": self.demand,
            "unit": self.unit,
            "fallback_routes": list(self.fallback_routes),
            "eligibility": dict(self.eligibility),
        }
        for key in ("lost_route", "eligibility_ref", "as_of", "model_sha256"):
            value = getattr(self, key)
            if value is not None:
                out[key] = value
        return out

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), sort_keys=True)

    @classmethod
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
        )


class AllocationStatus(StrEnum):
    """Outcome of an allocation. ``UNKNOWN`` means an input was missing; it is never coerced to zero."""

    COMPLETE = "complete"
    PARTIAL = "partial"
    UNKNOWN = "unknown"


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

    def to_dict(self) -> dict[str, Any]:
        return json.loads(json.dumps(self._raw))  # type: ignore[no-any-return]

    def to_json(self) -> str:
        return json.dumps(self._raw, sort_keys=True)

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> AllocationResult:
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
            missing_inputs=tuple(
                MissingInput(m["input"], m["reason"], m["observed_at"], m["age_s"])
                for m in data["missing_inputs"]
            ),
            assumptions=tuple(data["assumptions"]),
            model_id=str(data["model_id"]),
            scenario_id=str(data["scenario_id"]),
            solver=Solver.from_dict(data["solver"]),
            model_sha256=str(data["model_sha256"]),
            scenario_sha256=str(data["scenario_sha256"]),
            input_sha256=str(data["input_sha256"]),
            result_sha256=str(data["result_sha256"]),
            schema=str(data["schema"]),
            _raw=json.loads(json.dumps(data)),
        )


def allocate_capacity(model: CapacityModel, scenario: OutageScenario) -> AllocationResult:
    """Allocate displaced demand to the approved fallback route.

    Raises :class:`~samya.ValidationError` for invalid input; returns a result with
    ``AllocationStatus.UNKNOWN`` when a needed measurement is missing.
    """
    raw = call("allocate_capacity", {"model": model.to_dict(), "scenario": scenario.to_dict()})
    return AllocationResult.from_dict(raw)
