"""Elastic models (packets SAM-MEMBER, SAM-CASCADE, SAM-FRACTURE): typed documents, ``solve_fracture`` and
``evaluate_members``.

All computation happens in the Rust core. Exact quantities (fracture stiffness, strength, load) travel as
integers, decimal strings or :class:`fractions.Fraction`; results come back as ``Fraction``.
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from enum import StrEnum
from fractions import Fraction
from functools import cached_property
from typing import TYPE_CHECKING, Any, overload

from samya._bridge import call
from samya._common import (
    ExactNumber,
    Solver,
    SourceRef,
    converted,
    document_reader,
    encode_json,
    enum_value,
    exact_to_json,
    fraction_or_none,
    parse_fraction,
    sources_from,
    to_document,
)
from samya._parts import LazyList, call_parts, request_text

if TYPE_CHECKING:
    from samya.network import Lattice, NetworkFractureResult, NetworkScenario

__all__ = [
    "BalanceStatus",
    "Control",
    "ControlMode",
    "ElasticModel",
    "FractureResult",
    "FractureRound",
    "FractureState",
    "Load",
    "LoadScenario",
    "Member",
    "MemberForce",
    "MemberLaw",
    "MemberReport",
    "MemberState",
    "Node",
    "NodeState",
    "OverloadRule",
    "Protocol",
    "Record",
    "Tolerance",
    "Topology",
    "Units",
    "evaluate_members",
    "solve_fracture",
]

ELASTIC_MODEL_SCHEMA = "samya.elastic-model/1"
LOAD_SCENARIO_SCHEMA = "samya.load-scenario/1"


class Topology(StrEnum):
    """``PARALLEL``: members between one support and one rigid plate. ``NETWORK``: pin-jointed nodes."""

    PARALLEL = "parallel"
    NETWORK = "network"


class MemberLaw(StrEnum):
    """Tension-only cable, compression-only strut, or bilateral spring."""

    CABLE = "cable"
    STRUT = "strut"
    SPRING = "spring"


class ControlMode(StrEnum):
    """Actuator boundary condition: hold the total force or hold the plate extension."""

    FORCE = "force"
    EXTENSION = "extension"


class Protocol(StrEnum):
    """Rupture protocol."""

    BATCH = "batch"
    SEQUENTIAL_LARGEST_OVERLOAD = "sequential_largest_overload"


class OverloadRule(StrEnum):
    """``STRICT``: force > strength breaks (equality survives). ``INCLUSIVE``: force >= strength breaks."""

    STRICT = "strict"
    INCLUSIVE = "inclusive"


class Record(StrEnum):
    """Round detail in a fracture result: every member (``FULL``), only the overloaded ones (``SUMMARY``), or
    only the removed ones with a count of the overloaded and no active list (``EVENTS``, which grows with the
    number of removals rather than members times rounds)."""

    FULL = "full"
    SUMMARY = "summary"
    EVENTS = "events"


class FractureState(StrEnum):
    """Final state of a fracture run."""

    EQUILIBRIUM = "equilibrium"
    NO_LOAD_PATH = "no_load_path"
    RESOURCE_LIMITED = "resource_limited"


class BalanceStatus(StrEnum):
    """Whether the evaluated configuration meets the declared residual tolerance."""

    BALANCED = "balanced"
    UNBALANCED = "unbalanced"


@dataclass(frozen=True)
class Units:
    """Declared units. This release supports SI only (N, m)."""

    force: str = "N"
    length: str = "m"

    def to_dict(self) -> dict[str, str]:
        return {"force": self.force, "length": self.length}


@dataclass(frozen=True)
class Member:
    """A member. Parallel models use ``stiffness`` and ``strength`` (exact). Network models also need
    ``from_node``, ``to_node`` and ``rest_length`` (floats allowed)."""

    id: str
    stiffness: ExactNumber | float
    strength: ExactNumber | float | None = None
    law: MemberLaw = MemberLaw.CABLE
    from_node: str | None = None
    to_node: str | None = None
    rest_length: float | None = None

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "id": self.id,
            "law": enum_value(MemberLaw, self.law, "/model/members"),
            "stiffness": exact_to_json(self.stiffness),
        }
        if self.strength is not None:
            out["strength"] = exact_to_json(self.strength)
        if self.from_node is not None:
            out["from"] = self.from_node
        if self.to_node is not None:
            out["to"] = self.to_node
        if self.rest_length is not None:
            out["rest_length"] = self.rest_length
        return out

    @classmethod
    @document_reader("member")
    def from_dict(cls, data: Mapping[str, Any]) -> Member:
        return cls(
            id=str(data["id"]),
            stiffness=data["stiffness"],
            strength=data.get("strength"),
            law=MemberLaw(data.get("law", "cable")),
            from_node=data.get("from"),
            to_node=data.get("to"),
            rest_length=data.get("rest_length"),
        )


@dataclass(frozen=True)
class Node:
    """A network node; ``position`` has one coordinate per dimension, in metres."""

    id: str
    position: tuple[float, ...]


@dataclass(frozen=True)
class ElasticModel:
    """A versioned elastic model."""

    model_id: str
    topology: Topology
    members: tuple[Member, ...]
    nodes: tuple[Node, ...] = ()
    supports: tuple[str, ...] = ()
    dimension: int | None = None
    units: Units = field(default_factory=Units)
    sources: tuple[SourceRef, ...] = ()
    schema: str = ELASTIC_MODEL_SCHEMA

    @classmethod
    def parallel(cls, model_id: str, members: tuple[Member, ...]) -> ElasticModel:
        """Members in parallel between a fixed support and a rigid load plate."""
        return cls(model_id=model_id, topology=Topology.PARALLEL, members=members)

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "schema": self.schema,
            "model_id": self.model_id,
            "units": self.units.to_dict(),
            "topology": enum_value(Topology, self.topology, "/model/topology"),
            "members": [m.to_dict() for m in self.members],
        }
        if self.topology is Topology.NETWORK:
            out["dimension"] = self.dimension
            out["nodes"] = [{"id": n.id, "position": list(n.position)} for n in self.nodes]
            out["supports"] = [{"node": s} for s in self.supports]
        if self.sources:
            out["sources"] = [s.to_dict() for s in self.sources]
        return out

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), sort_keys=True)

    @cached_property
    def wire_json(self) -> str:
        """Compact JSON sent to the core, built once per (immutable) model and reused by later solves."""
        return encode_json(self.to_dict())

    @classmethod
    @document_reader("elastic model")
    def from_dict(cls, data: Mapping[str, Any]) -> ElasticModel:
        units = data.get("units", {})
        return cls(
            model_id=str(data["model_id"]),
            topology=Topology(data["topology"]),
            members=tuple(Member.from_dict(m) for m in data["members"]),
            nodes=tuple(Node(str(n["id"]), tuple(n["position"])) for n in data.get("nodes", ())),
            supports=tuple(str(s["node"]) for s in data.get("supports", ())),
            dimension=data.get("dimension"),
            units=Units(units.get("force", "N"), units.get("length", "m")),
            sources=sources_from(data),
            schema=str(data.get("schema", ELASTIC_MODEL_SCHEMA)),
        )


@dataclass(frozen=True)
class Control:
    """Actuator boundary condition with an exact value (N for force, m for extension)."""

    mode: ControlMode
    value: ExactNumber

    @classmethod
    def force(cls, value: ExactNumber) -> Control:
        return cls(ControlMode.FORCE, value)

    @classmethod
    def extension(cls, value: ExactNumber) -> Control:
        return cls(ControlMode.EXTENSION, value)

    @property
    def unit(self) -> str:
        return "N" if self.mode is ControlMode.FORCE else "m"

    def to_dict(self) -> dict[str, Any]:
        return {
            "mode": enum_value(ControlMode, self.mode, "/scenario/control/mode"),
            "value": exact_to_json(self.value),
            "unit": self.unit,
        }


@dataclass(frozen=True)
class Load:
    """External force on a network node (N, one component per dimension)."""

    node: str
    force: tuple[float, ...]


@dataclass(frozen=True)
class Tolerance:
    """Convergence rule ``max |r_free| <= absolute_n + relative * reference_force_n``."""

    absolute_n: float
    relative: float
    reference_force_n: float

    def to_dict(self) -> dict[str, float]:
        return {
            "absolute_N": self.absolute_n,
            "relative": self.relative,
            "reference_force_N": self.reference_force_n,
        }


@dataclass(frozen=True)
class LoadScenario:
    """A frozen load case. Fracture uses ``control``/``protocol``/``overload_rule``/``max_equilibrium_solves``
    and the digit budgets ``max_denominator_digits``/``max_scaled_digits`` (``None``: the core's defaults,
    20,000 and 10^8); member evaluation uses ``loads`` and ``tolerance``."""

    scenario_id: str
    control: Control | None = None
    protocol: Protocol | None = None
    overload_rule: OverloadRule | None = None
    max_equilibrium_solves: int | None = None
    record: Record | None = None
    loads: tuple[Load, ...] = ()
    tolerance: Tolerance | None = None
    model_sha256: str | None = None
    schema: str = LOAD_SCENARIO_SCHEMA
    max_denominator_digits: int | None = None
    max_scaled_digits: int | None = None

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {"schema": self.schema, "scenario_id": self.scenario_id}
        if self.model_sha256 is not None:
            out["model_sha256"] = self.model_sha256
        if self.control is not None:
            out["control"] = self.control.to_dict()
        if self.protocol is not None:
            out["protocol"] = enum_value(Protocol, self.protocol, "/scenario/protocol")
        if self.overload_rule is not None:
            out["overload_rule"] = enum_value(
                OverloadRule, self.overload_rule, "/scenario/overload_rule"
            )
        budget = {
            key: value
            for key, value in (
                ("max_equilibrium_solves", self.max_equilibrium_solves),
                ("max_denominator_digits", self.max_denominator_digits),
                ("max_scaled_digits", self.max_scaled_digits),
            )
            if value is not None
        }
        if budget:
            out["budget"] = budget
        if self.record is not None:
            out["record"] = enum_value(Record, self.record, "/scenario/record")
        if self.loads:
            out["loads"] = [
                {"node": ld.node, "force": list(ld.force), "unit": "N"} for ld in self.loads
            ]
        if self.tolerance is not None:
            out["tolerance"] = self.tolerance.to_dict()
        return out

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), sort_keys=True)

    @classmethod
    @document_reader("load scenario")
    def from_dict(cls, data: Mapping[str, Any]) -> LoadScenario:
        c = data.get("control")
        t = data.get("tolerance")
        budget = data.get("budget") or {}
        return cls(
            scenario_id=str(data["scenario_id"]),
            control=Control(ControlMode(c["mode"]), c["value"]) if c else None,
            protocol=Protocol(data["protocol"]) if "protocol" in data else None,
            overload_rule=OverloadRule(data["overload_rule"]) if "overload_rule" in data else None,
            max_equilibrium_solves=budget.get("max_equilibrium_solves"),
            record=Record(data["record"]) if "record" in data else None,
            loads=tuple(Load(str(ld["node"]), tuple(ld["force"])) for ld in data.get("loads", ())),
            tolerance=(
                Tolerance(t["absolute_N"], t["relative"], t["reference_force_N"]) if t else None
            ),
            model_sha256=data.get("model_sha256"),
            schema=str(data.get("schema", LOAD_SCENARIO_SCHEMA)),
            max_denominator_digits=budget.get("max_denominator_digits"),
            max_scaled_digits=budget.get("max_scaled_digits"),
        )


@dataclass(frozen=True)
class MemberForce:
    """One member's exact force in a round, measured against that round's equilibrium."""

    id: str
    force_n: Fraction
    strength_n: Fraction
    overloaded: bool


@dataclass(frozen=True)
class FractureRound:
    """A round as persisted before any member was removed. ``active`` is ``None`` and ``overloaded_count`` is
    set in the ``events`` record mode."""

    round: int
    active: tuple[str, ...] | None
    extension_m: Fraction
    reaction_n: Fraction
    members: tuple[MemberForce, ...]
    removed: tuple[str, ...]
    overloaded_count: int | None = None

    @classmethod
    @document_reader("fracture round")
    def from_dict(cls, r: Mapping[str, Any]) -> FractureRound:
        active = r.get("active")
        count = r.get("overloaded_count")
        return cls(
            round=int(r["round"]),
            active=None if active is None else tuple(active),
            extension_m=parse_fraction(r["extension_m"]),
            reaction_n=parse_fraction(r["reaction_N"]),
            members=tuple(
                MemberForce(
                    m["id"],
                    parse_fraction(m["force_N"]),
                    parse_fraction(m["strength_N"]),
                    m["overloaded"],
                )
                for m in r["members"]
            ),
            removed=tuple(r["removed"]),
            overloaded_count=None if count is None else int(count),
        )


def _raw_copy(data: Mapping[str, Any]) -> dict[str, Any]:
    return json.loads(json.dumps(data))  # type: ignore[no-any-return]


@dataclass(frozen=True)
class FractureResult:
    """Result of :func:`solve_fracture`. ``reaction_n`` is ``None`` when equilibrium was not established.

    ``rounds`` is a lazy sequence: each round is decoded the first time it is read (``rounds.raw(i)`` gives the
    JSON object, ``rounds.text(i)`` its canonical text), so a large round record costs nothing until used."""

    state: FractureState
    removed_batches: tuple[tuple[str, ...], ...]
    reaction_n: Fraction | None
    extension_m: Fraction | None
    surviving: tuple[str, ...] | None
    protocol: Protocol
    overload_rule: OverloadRule
    record: Record
    control: Control
    rounds: Sequence[FractureRound]
    ledger: Mapping[str, Any]
    diagnostics: Mapping[str, Any]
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
        out = _raw_copy(self._raw)
        rounds = self.rounds
        if not isinstance(
            rounds, LazyList
        ):  # pragma: no cover - results are built by from_dict / solve
            raise TypeError("a FractureResult built by hand has no round documents to export")
        out["rounds"] = rounds.decoded()
        return out

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), sort_keys=True)

    @classmethod
    @document_reader("fracture result")
    def from_dict(cls, data: Mapping[str, Any]) -> FractureResult:
        head = {k: v for k, v in data.items() if k != "rounds"}
        return cls._build(_raw_copy(head), list(data["rounds"]))

    @classmethod
    def _build(
        cls, data: Mapping[str, Any], rounds: Sequence[str | dict[str, Any]]
    ) -> FractureResult:
        c = data["control"]
        surviving = data.get("surviving")
        return cls(
            state=FractureState(data["state"]),
            removed_batches=tuple(tuple(b) for b in data["removed_batches"]),
            reaction_n=fraction_or_none(data["reaction_N"]),
            extension_m=fraction_or_none(data["extension_m"]),
            surviving=None if surviving is None else tuple(surviving),
            protocol=Protocol(data["protocol"]),
            overload_rule=OverloadRule(data["overload_rule"]),
            record=Record(data["record"]),
            control=Control(ControlMode(c["mode"]), parse_fraction(c["value"])),
            rounds=LazyList(rounds, FractureRound.from_dict),
            ledger=dict(data["ledger"]),
            diagnostics=dict(data["diagnostics"]),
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
        )


@dataclass(frozen=True)
class MemberState:
    """Evaluated member: geometry, signed axial force (tension positive) and stored energy."""

    id: str
    law: MemberLaw
    from_node: str
    to_node: str
    length_m: float
    extension_m: float
    signed_force_n: float
    energy_j: float
    active: bool
    state: str


@dataclass(frozen=True)
class NodeState:
    """Evaluated node. Free nodes carry ``residual_n``; supported nodes carry ``reaction_n``."""

    id: str
    supported: bool
    internal_force_n: tuple[float, ...]
    external_force_n: tuple[float, ...]
    residual_n: tuple[float, ...] | None
    reaction_n: tuple[float, ...] | None


def _vec(v: Any) -> tuple[float, ...] | None:
    return None if v is None else tuple(float(x) for x in v)


@dataclass(frozen=True)
class MemberReport:
    """Result of :func:`evaluate_members`."""

    status: BalanceStatus
    dimension: int
    members: tuple[MemberState, ...]
    nodes: tuple[NodeState, ...]
    free_residual_inf_n: float
    threshold_n: float
    total_energy_j: float
    reaction_sum_n: tuple[float, ...]
    external_sum_n: tuple[float, ...]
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
        return _raw_copy(self._raw)

    def member(self, member_id: str) -> MemberState:
        return next(m for m in self.members if m.id == member_id)

    def node(self, node_id: str) -> NodeState:
        return next(n for n in self.nodes if n.id == node_id)

    @classmethod
    @document_reader("member report")
    def from_dict(cls, data: Mapping[str, Any]) -> MemberReport:
        return cls(
            status=BalanceStatus(data["status"]),
            dimension=int(data["dimension"]),
            members=tuple(
                MemberState(
                    id=m["id"],
                    law=MemberLaw(m["law"]),
                    from_node=m["from"],
                    to_node=m["to"],
                    length_m=m["length_m"],
                    extension_m=m["extension_m"],
                    signed_force_n=m["signed_force_N"],
                    energy_j=m["energy_J"],
                    active=m["active"],
                    state=m["state"],
                )
                for m in data["members"]
            ),
            nodes=tuple(
                NodeState(
                    id=n["id"],
                    supported=n["supported"],
                    internal_force_n=_vec(n["internal_force_N"]) or (),
                    external_force_n=_vec(n["external_force_N"]) or (),
                    residual_n=_vec(n["residual_N"]),
                    reaction_n=_vec(n["reaction_N"]),
                )
                for n in data["nodes"]
            ),
            free_residual_inf_n=float(data["free_residual_inf_N"]),
            threshold_n=float(data["tolerance"]["threshold_N"]),
            total_energy_j=float(data["total_energy_J"]),
            reaction_sum_n=_vec(data["reaction_sum_N"]) or (),
            external_sum_n=_vec(data["external_sum_N"]) or (),
            model_id=str(data["model_id"]),
            scenario_id=str(data["scenario_id"]),
            solver=Solver.from_dict(data["solver"]),
            model_sha256=str(data["model_sha256"]),
            scenario_sha256=str(data["scenario_sha256"]),
            input_sha256=str(data["input_sha256"]),
            result_sha256=str(data["result_sha256"]),
            schema=str(data["schema"]),
            _raw=_raw_copy(data),
        )


@overload
def solve_fracture(model: ElasticModel, scenario: LoadScenario) -> FractureResult: ...


@overload
def solve_fracture(
    model: ElasticModel | Lattice, scenario: NetworkScenario
) -> NetworkFractureResult: ...


def solve_fracture(
    model: ElasticModel | Lattice, scenario: LoadScenario | NetworkScenario
) -> FractureResult | NetworkFractureResult:
    """Quasi-static brittle fracture. A :class:`LoadScenario` on a parallel-member model runs the exact rational
    engine and returns a :class:`FractureResult`; a :class:`~samya.network.NetworkScenario` on a network model
    or lattice runs the network cascade on the floating-point equilibrium solver and returns a
    :class:`~samya.network.NetworkFractureResult`."""
    from samya.errors import ValidationError
    from samya.network import NetworkScenario, solve_network_fracture

    if isinstance(scenario, NetworkScenario):
        return solve_network_fracture(model, scenario)
    if not isinstance(model, ElasticModel) or model.topology is Topology.NETWORK:
        raise ValidationError(
            "validation.field",
            "a LoadScenario drives the exact parallel-member engine; give a network model a NetworkScenario",
            "/scenario",
        )
    scenario_doc = to_document(scenario, LoadScenario, "scenario")
    text = request_text(
        model=converted("model", lambda: model.wire_json), scenario=encode_json(scenario_doc)
    )
    head, rounds = call_parts("solve_fracture", text)
    if rounds is None:
        return FractureResult.from_dict(head)
    return FractureResult._build(head, rounds)


def evaluate_members(model: ElasticModel, scenario: LoadScenario) -> MemberReport:
    """Member forces, energy, free residual and support reactions of a network at its given positions."""
    request = {
        "model": to_document(model, ElasticModel, "model"),
        "scenario": to_document(scenario, LoadScenario, "scenario"),
    }
    raw = call("evaluate_members", request)
    return MemberReport.from_dict(raw)
