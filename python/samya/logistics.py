"""On-time recovery on a time-expanded network (packet SAM-LOGISTICS).

A vertex is a facility at an instant (UTC, whole seconds). Arcs carry an integer capacity and a cost per unit;
goods may wait at a facility (holdover, limited by declared storage); a vertex capacity models a shared dock.
A delivery deadline is inclusive at seconds resolution. The solver maximizes on-time units, then minimizes cost,
then follows the declared tie order of arcs. All computation happens in the Rust core.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

from samya._bridge import call_text
from samya._common import Solver, document_reader, to_document
from samya.capacity import ABSENT, Absent, MissingInput, Quantity, _missing, _quantity_json

__all__ = [
    "Arc",
    "ArcFlow",
    "Conservation",
    "Delivery",
    "Facility",
    "LogisticsModel",
    "LogisticsResult",
    "ShipmentScenario",
    "Supply",
    "VertexCapacity",
    "solve_logistics",
]

LOGISTICS_MODEL_SCHEMA = "samya.logistics-model/1"
SHIPMENT_SCENARIO_SCHEMA = "samya.shipment-scenario/1"


@dataclass(frozen=True)
class Facility:
    """A facility; ``storage`` bounds goods waiting between its instants (``ABSENT`` = unbounded)."""

    id: str
    storage: Quantity | Absent = ABSENT

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {"id": self.id}
        if not isinstance(self.storage, Absent):
            out["storage"] = _quantity_json(self.storage)
        return out


@dataclass(frozen=True)
class Arc:
    """A transport, handling or holdover arc from ``source`` at ``depart`` to ``target`` at ``arrive``."""

    id: str
    source: str
    depart: str
    target: str
    arrive: str
    capacity: Quantity
    cost: int = 0
    kind: str = "transport"

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "kind": self.kind,
            "from": self.source,
            "depart": self.depart,
            "to": self.target,
            "arrive": self.arrive,
            "capacity": _quantity_json(self.capacity),
            "cost": self.cost,
        }


@dataclass(frozen=True)
class VertexCapacity:
    """The most units that can pass through ``facility`` at instant ``at`` (for example a shared dock)."""

    facility: str
    at: str
    capacity: Quantity

    def to_dict(self) -> dict[str, Any]:
        return {"facility": self.facility, "at": self.at, "capacity": _quantity_json(self.capacity)}


@dataclass(frozen=True)
class LogisticsModel:
    """A versioned time-expanded network."""

    model_id: str
    quantity_unit: str
    cost_unit: str
    facilities: tuple[Facility, ...]
    arcs: tuple[Arc, ...]
    vertex_capacities: tuple[VertexCapacity, ...] = ()
    schema: str = LOGISTICS_MODEL_SCHEMA

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "schema": self.schema,
            "model_id": self.model_id,
            "quantity_unit": self.quantity_unit,
            "cost_unit": self.cost_unit,
            "time_resolution": "s",
            "facilities": [f.to_dict() for f in self.facilities],
            "arcs": [a.to_dict() for a in self.arcs],
        }
        if self.vertex_capacities:
            out["vertex_capacities"] = [v.to_dict() for v in self.vertex_capacities]
        return out

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), sort_keys=True)


@dataclass(frozen=True)
class Supply:
    """Units available at ``facility`` from instant ``at``."""

    id: str
    facility: str
    at: str
    quantity: int

    def to_dict(self) -> dict[str, Any]:
        return {"id": self.id, "facility": self.facility, "at": self.at, "quantity": self.quantity}


@dataclass(frozen=True)
class Delivery:
    """Units reaching ``facility`` at or before ``deadline`` (inclusive) are on time."""

    id: str
    facility: str
    deadline: str
    quantity: int | None = None

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {"id": self.id, "facility": self.facility, "deadline": self.deadline}
        if self.quantity is not None:
            out["quantity"] = self.quantity
        return out


@dataclass(frozen=True)
class ShipmentScenario:
    """A frozen disruption: supplies, deliveries with deadlines, and the declared tie order of arcs."""

    scenario_id: str
    quantity_unit: str
    supply: tuple[Supply, ...]
    deliveries: tuple[Delivery, ...]
    tie_order: tuple[str, ...] | None = None
    as_of: str | None = None
    model_sha256: str | None = None
    schema: str = SHIPMENT_SCENARIO_SCHEMA
    #: Arcs the flow solves' shortest-path searches may examine (``None``: the core's default, 10^8). Past
    #: it the result is ``resource_limited`` with bounds.
    max_flow_work: int | None = None

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "schema": self.schema,
            "scenario_id": self.scenario_id,
            "quantity_unit": self.quantity_unit,
            "supply": [s.to_dict() for s in self.supply],
            "deliveries": [d.to_dict() for d in self.deliveries],
        }
        if self.tie_order is not None:
            out["tie_order"] = list(self.tie_order)
        for key in ("as_of", "model_sha256", "max_flow_work"):
            value = getattr(self, key)
            if value is not None:
                out[key] = value
        return out

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), sort_keys=True)


@dataclass(frozen=True)
class ArcFlow:
    """Units on one declared arc (``None`` when the result is unknown)."""

    arc: str
    flow: int | None


@dataclass(frozen=True)
class Conservation:
    """Flow conservation: ``supply == delivered_on_time + unmet_by_cutoff`` and every vertex balanced."""

    supply: int
    delivered_on_time: int | None
    unmet_by_cutoff: int | None
    balanced: bool
    max_vertex_imbalance: int


@dataclass(frozen=True)
class LogisticsResult:
    """Result of :func:`solve_logistics`. ``to_dict()`` returns the exact document the core produced."""

    status: str
    on_time: int | None
    unmet_by_cutoff: int | None
    supply: int
    cost_total: int | None
    cost_unit: str
    flows: tuple[ArcFlow, ...]
    conservation: Conservation
    limiting: tuple[Mapping[str, Any], ...]
    excluded_late: tuple[Mapping[str, Any], ...]
    missing_inputs: tuple[MissingInput, ...]
    unresolved_inputs: tuple[MissingInput, ...]
    solver: Solver
    input_sha256: str
    result_sha256: str
    schema: str
    _raw: Mapping[str, Any] = field(repr=False, compare=False)

    def to_dict(self) -> dict[str, Any]:
        return json.loads(json.dumps(self._raw))  # type: ignore[no-any-return]

    def to_json(self) -> str:
        return json.dumps(self._raw, sort_keys=True)

    @classmethod
    @document_reader("logistics result")
    def from_dict(cls, data: Mapping[str, Any]) -> LogisticsResult:
        return cls._from_owned(json.loads(json.dumps(data)))

    @classmethod
    @document_reader("logistics result")
    def _from_owned(cls, data: dict[str, Any]) -> LogisticsResult:
        """Build from a document nobody else holds (freshly decoded from the core): no defensive copy."""
        c = data["conservation"]
        return cls(
            status=str(data["status"]),
            on_time=data["on_time"],
            unmet_by_cutoff=data["unmet_by_cutoff"],
            supply=int(data["supply"]),
            cost_total=None if data["cost"]["total"] is None else int(data["cost"]["total"]),
            cost_unit=str(data["cost"]["unit"]),
            flows=tuple(ArcFlow(f["arc"], f["flow"]) for f in data["flows"]),
            conservation=Conservation(
                c["supply"],
                c["delivered_on_time"],
                c["unmet_by_cutoff"],
                c["balanced"],
                c["max_vertex_imbalance"],
            ),
            limiting=tuple(data["limiting"]),
            excluded_late=tuple(data["excluded_late"]),
            missing_inputs=_missing(data["missing_inputs"]),
            unresolved_inputs=_missing(data["unresolved_inputs"]),
            solver=Solver.from_dict(data["solver"]),
            input_sha256=str(data["input_sha256"]),
            result_sha256=str(data["result_sha256"]),
            schema=str(data["schema"]),
            _raw=data,
        )


def solve_logistics(model: LogisticsModel, scenario: ShipmentScenario) -> LogisticsResult:
    """Maximize on-time units, then minimize cost, then follow the tie order (exact integer flow)."""
    request = {
        "model": to_document(model, LogisticsModel, "model"),
        "scenario": to_document(scenario, ShipmentScenario, "scenario"),
    }
    raw = call_text("solve_logistics", request)
    return LogisticsResult._from_owned(raw)
