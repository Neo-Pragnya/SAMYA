"""Networks (packets SAM-MEMBER, SAM-CASCADE): ``solve_equilibrium``, the network fracture cascade and
generated lattices.

The solver works in binary64 floating point (Newton's method on the potential energy with a preconditioned
conjugate-gradient inner solve; see ``docs/concepts/network-equilibrium.md``). Results come back as floats
and are stored column by column: ``result.member_ids[i]`` goes with ``result.forces_N[i]``.
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from enum import StrEnum
from functools import cached_property
from typing import Any

from samya._bridge import call
from samya._common import argument, converted, document_reader, encode_json, enum_value, to_document
from samya.mechanics import ElasticModel, OverloadRule, Protocol, Record, Tolerance, Topology

__all__ = [
    "EquilibriumResult",
    "EquilibriumStatus",
    "Lattice",
    "LatticeKind",
    "NetworkFractureResult",
    "NetworkLoad",
    "NetworkRound",
    "NetworkScenario",
    "Prescribed",
    "SolverSettings",
    "build_lattice",
    "solve_equilibrium",
    "solve_network_fracture",
]

LATTICE_SCHEMA = "samya.lattice/1"
LOAD_SCENARIO_SCHEMA = "samya.load-scenario/1"


class EquilibriumStatus(StrEnum):
    CONVERGED = "converged"
    UNDERDETERMINED = "underdetermined"
    NO_LOAD_PATH = "no_load_path"
    RESOURCE_LIMITED = "resource_limited"


class LatticeKind(StrEnum):
    GRID = "grid"
    TRIANGULATED = "triangulated"


@dataclass(frozen=True)
class Lattice:
    """A generated two-dimensional lattice (``samya.lattice/1``), expanded inside the core.

    ``strength`` is ``None`` (unbreakable), one value in newtons for every bond, or ``(min, max, seed)`` for
    seeded uniform draws. ``supports`` is one of ``none``, ``bottom``, ``left``, ``perimeter`` or
    ``bottom_corners``. Node IDs are ``n{row:05}_{col:05}``.
    """

    model_id: str
    kind: LatticeKind
    nx: int
    ny: int
    spacing_m: float = 1.0
    law: str = "spring"
    stiffness: float = 1000.0
    strength: float | tuple[float, float, int] | None = None
    diagonals: int | None = None
    prestrain: float = 0.0
    supports: str = "bottom"

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "schema": LATTICE_SCHEMA,
            "model_id": self.model_id,
            "units": {"force": "N", "length": "m", "stiffness": "N/m"},
            "kind": enum_value(LatticeKind, self.kind, "/model/kind"),
            "nx": self.nx,
            "ny": self.ny,
            "spacing_m": self.spacing_m,
            "law": self.law,
            "stiffness": self.stiffness,
            "prestrain": self.prestrain,
            "supports": self.supports,
        }
        if isinstance(self.strength, tuple):
            lo, hi, seed = self.strength
            out["strength"] = {"min": lo, "max": hi, "seed": seed}
        elif self.strength is not None:
            out["strength"] = self.strength
        if self.diagonals is not None:
            out["diagonals"] = self.diagonals
        return out

    @cached_property
    def wire_json(self) -> str:
        return encode_json(self.to_dict())

    @staticmethod
    def node(row: int, col: int) -> str:
        """The ID of the node at ``row``, ``col``."""
        return f"n{row:05d}_{col:05d}"


def build_lattice(lattice: Lattice) -> ElasticModel:
    """Expand a lattice into the equivalent explicit network model (for inspection or export)."""
    raw = call("build_lattice", {"model": to_document(lattice, Lattice, "lattice")})
    return ElasticModel.from_dict(raw["model"])


@dataclass(frozen=True)
class NetworkLoad:
    """A nodal load in newtons, one component per dimension."""

    node: str
    force: tuple[float, ...]


@dataclass(frozen=True)
class Prescribed:
    """A prescribed nodal displacement in metres (the node is held there in every axis)."""

    node: str
    displacement: tuple[float, ...]


@dataclass(frozen=True)
class SolverSettings:
    """Newton iterations per equilibrium solve and conjugate-gradient iterations per Newton step."""

    max_iterations: int = 200
    max_linear_iterations: int = 20000


@dataclass(frozen=True)
class NetworkScenario:
    """A frozen scenario for a network model: nodal loads, prescribed displacements, the convergence rule
    ``‖r_free‖∞ ≤ absolute_N + relative · reference_force_N`` and, for the cascade, the rupture settings."""

    scenario_id: str
    tolerance: Tolerance
    loads: tuple[NetworkLoad, ...] = ()
    prescribed: tuple[Prescribed, ...] = ()
    solver: SolverSettings = field(default_factory=SolverSettings)
    protocol: Protocol = Protocol.BATCH
    overload_rule: OverloadRule = OverloadRule.STRICT
    record: Record = Record.FULL
    max_equilibrium_solves: int | None = None
    threshold_band_N: float | None = None
    model_sha256: str | None = None

    def to_dict(self, *, fracture: bool = True) -> dict[str, Any]:
        out: dict[str, Any] = {
            "schema": LOAD_SCENARIO_SCHEMA,
            "scenario_id": self.scenario_id,
            "loads": [{"node": ld.node, "force": list(ld.force), "unit": "N"} for ld in self.loads],
            "prescribed": [
                {"node": p.node, "displacement": list(p.displacement), "unit": "m"}
                for p in self.prescribed
            ],
            "tolerance": self.tolerance.to_dict(),
            "solver": {
                "method": "newton_cg",
                "max_iterations": self.solver.max_iterations,
                "max_linear_iterations": self.solver.max_linear_iterations,
            },
        }
        if self.model_sha256 is not None:
            out["model_sha256"] = self.model_sha256
        if fracture:
            out["protocol"] = enum_value(Protocol, self.protocol, "/scenario/protocol")
            out["overload_rule"] = enum_value(
                OverloadRule, self.overload_rule, "/scenario/overload_rule"
            )
            out["record"] = enum_value(Record, self.record, "/scenario/record")
            if self.max_equilibrium_solves is not None:
                out["budget"] = {"max_equilibrium_solves": self.max_equilibrium_solves}
            if self.threshold_band_N is not None:
                out["threshold_band_N"] = self.threshold_band_N
        return out


NetworkModel = ElasticModel | Lattice


def _model_dict(model: NetworkModel) -> dict[str, Any]:
    if isinstance(model, ElasticModel) and model.topology is not Topology.NETWORK:
        from samya.errors import UnsupportedFeatureError

        raise UnsupportedFeatureError(
            "unsupported.feature",
            "solve_equilibrium needs a network model or a Lattice; parallel models use solve_fracture",
        )
    return model.to_dict()


def _vectors(rows: Sequence[Any]) -> tuple[tuple[float, ...] | None, ...]:
    return tuple(None if r is None else tuple(r) for r in rows)


@dataclass(frozen=True)
class EquilibriumResult:
    """A sealed ``samya.equilibrium-result/1``. Node and member data are parallel columns."""

    status: EquilibriumStatus
    model_id: str
    scenario_id: str
    dimension: int
    node_ids: tuple[str, ...]
    constrained: tuple[bool, ...]
    positions_m: tuple[tuple[float, ...] | None, ...]
    displacements_m: tuple[tuple[float, ...] | None, ...]
    residuals_N: tuple[tuple[float, ...] | None, ...]
    reactions_N: tuple[tuple[float, ...] | None, ...]
    member_ids: tuple[str, ...]
    laws: tuple[str, ...]
    lengths_m: tuple[float | None, ...]
    extensions_m: tuple[float | None, ...]
    forces_N: tuple[float | None, ...]
    energies_J: tuple[float | None, ...]
    states: tuple[str, ...]
    active_set: tuple[str, ...]
    total_energy_J: float | None
    potential_energy_J: float | None
    free_residual_inf_N: float | None
    reaction_sum_N: tuple[float | None, ...]
    external_sum_N: tuple[float | None, ...]
    diagnostics: Mapping[str, Any]
    input_sha256: str
    result_sha256: str
    _raw: Mapping[str, Any] = field(repr=False, compare=False)

    @cached_property
    def _member_index(self) -> dict[str, int]:
        return {m: i for i, m in enumerate(self.member_ids)}

    @cached_property
    def _node_index(self) -> dict[str, int]:
        return {n: i for i, n in enumerate(self.node_ids)}

    def force(self, member_id: str) -> float | None:
        """Signed axial force of one member (tension positive), in newtons."""
        return self.forces_N[self._member_index[member_id]]

    def reaction(self, node_id: str) -> tuple[float, ...] | None:
        """Support reaction at a constrained node, ``None`` at a free node."""
        return self.reactions_N[self._node_index[node_id]]

    def position(self, node_id: str) -> tuple[float, ...] | None:
        return self.positions_m[self._node_index[node_id]]

    def to_dict(self) -> dict[str, Any]:
        return dict(self._raw)

    def to_json(self) -> str:
        return json.dumps(self._raw, sort_keys=True)

    @classmethod
    @document_reader("equilibrium result")
    def from_dict(cls, data: Mapping[str, Any]) -> EquilibriumResult:
        n, m = data["nodes"], data["members"]
        return cls(
            status=EquilibriumStatus(data["status"]),
            model_id=str(data["model_id"]),
            scenario_id=str(data["scenario_id"]),
            dimension=int(data["dimension"]),
            node_ids=tuple(n["id"]),
            constrained=tuple(n["constrained"]),
            positions_m=_vectors(n["position_m"]),
            displacements_m=_vectors(n["displacement_m"]),
            residuals_N=_vectors(n["residual_N"]),
            reactions_N=_vectors(n["reaction_N"]),
            member_ids=tuple(m["id"]),
            laws=tuple(m["law"]),
            lengths_m=tuple(m["length_m"]),
            extensions_m=tuple(m["extension_m"]),
            forces_N=tuple(m["signed_force_N"]),
            energies_J=tuple(m["energy_J"]),
            states=tuple(m["state"]),
            active_set=tuple(data["active_set"]),
            total_energy_J=data["total_energy_J"],
            potential_energy_J=data["potential_energy_J"],
            free_residual_inf_N=data["free_residual_inf_N"],
            reaction_sum_N=tuple(data["reaction_sum_N"]),
            external_sum_N=tuple(data["external_sum_N"]),
            diagnostics=dict(data["diagnostics"]),
            input_sha256=str(data["input_sha256"]),
            result_sha256=str(data["result_sha256"]),
            _raw=dict(data),
        )


def solve_equilibrium(model: NetworkModel, scenario: NetworkScenario) -> EquilibriumResult:
    """Static equilibrium of a network (1D, 2D or 3D) under nodal loads, supports and prescribed
    displacements. Never raises for a mechanical outcome: an unsupported part, a mechanism or an exhausted
    iteration budget is reported in ``status`` with the partial state and its residuals."""
    argument(model, (ElasticModel, Lattice), "model")
    argument(scenario, NetworkScenario, "scenario")
    request = {
        "model": converted("model", lambda: _model_dict(model)),
        "scenario": converted("scenario", lambda: scenario.to_dict(fracture=False)),
    }
    raw = call("solve_equilibrium", request)
    return EquilibriumResult.from_dict(raw)


@dataclass(frozen=True)
class NetworkRound:
    """One cascade round: the members reported, those removed and the equilibrium solve behind them."""

    round: int
    removed: tuple[str, ...]
    members: tuple[Mapping[str, Any], ...]
    equilibrium: Mapping[str, Any]
    reactions_N: Mapping[str, tuple[float, ...]]
    active: tuple[str, ...] | None = None
    overloaded_count: int | None = None
    pruned: tuple[Mapping[str, str], ...] = ()
    """Members taken out after this round's removals because they can carry no force, each with its
    ``reason`` (``dangling`` or ``unsupported_part``). They are not fractured and not surviving."""

    @classmethod
    @document_reader("network round")
    def from_dict(cls, r: Mapping[str, Any]) -> NetworkRound:
        active = r.get("active")
        return cls(
            round=int(r["round"]),
            removed=tuple(r["removed"]),
            members=tuple(r["members"]),
            equilibrium=dict(r["equilibrium"]),
            reactions_N={k: tuple(v) for k, v in r.get("reactions_N", {}).items()},
            active=None if active is None else tuple(active),
            overloaded_count=r.get("overloaded_count"),
            pruned=tuple(dict(p) for p in r.get("pruned", ())),
        )


@dataclass(frozen=True)
class NetworkFractureResult:
    """A sealed ``samya.network-fracture-result/1``."""

    state: str
    removed_batches: tuple[tuple[str, ...], ...]
    surviving: tuple[str, ...] | None
    protocol: Protocol
    overload_rule: OverloadRule
    record: Record
    rounds: tuple[NetworkRound, ...]
    reactions_N: Mapping[str, Any] | None
    ledger: Mapping[str, Any]
    diagnostics: Mapping[str, Any]
    model_id: str
    scenario_id: str
    input_sha256: str
    result_sha256: str
    _raw: Mapping[str, Any] = field(repr=False, compare=False)

    def to_dict(self) -> dict[str, Any]:
        return dict(self._raw)

    def to_json(self) -> str:
        return json.dumps(self._raw, sort_keys=True)

    @classmethod
    @document_reader("network fracture result")
    def from_dict(cls, data: Mapping[str, Any]) -> NetworkFractureResult:
        surviving = data.get("surviving")
        return cls(
            state=str(data["state"]),
            removed_batches=tuple(tuple(b) for b in data["removed_batches"]),
            surviving=None if surviving is None else tuple(surviving),
            protocol=Protocol(data["protocol"]),
            overload_rule=OverloadRule(data["overload_rule"]),
            record=Record(data["record"]),
            rounds=tuple(NetworkRound.from_dict(r) for r in data["rounds"]),
            reactions_N=data.get("reactions_N"),
            ledger=dict(data["ledger"]),
            diagnostics=dict(data["diagnostics"]),
            model_id=str(data["model_id"]),
            scenario_id=str(data["scenario_id"]),
            input_sha256=str(data["input_sha256"]),
            result_sha256=str(data["result_sha256"]),
            _raw=dict(data),
        )


def solve_network_fracture(model: NetworkModel, scenario: NetworkScenario) -> NetworkFractureResult:
    """The fracture cascade on a network: solve equilibrium, remove overloaded members by the protocol,
    re-solve, until no member is overloaded, no load path remains or the budget is spent. ``solve_fracture``
    calls this for a :class:`NetworkScenario`."""
    argument(model, (ElasticModel, Lattice), "model")
    request = {
        "model": converted("model", lambda: _model_dict(model)),
        "scenario": to_document(scenario, NetworkScenario, "scenario"),
    }
    raw = call("solve_fracture", request)
    return NetworkFractureResult.from_dict(raw)
