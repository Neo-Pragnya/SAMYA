"""The elastic data-space experiment (packet SAM-ELASTIC): seeded samples carried by a deforming lattice.

An :class:`ElasticExperiment` freezes every choice of a run. :func:`run_elastic_experiment` returns a sealed
:class:`ElasticRun` whose ``run_id`` names the manifest and solver version. :func:`display_elastic_run`
re-estimates density from a saved run at any bandwidths; the result keeps the same ``run_id`` and is labelled a
display-sensitivity result, never new evidence. See ``docs/guides/elastic-experiment.md``.
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from samya._bridge import call
from samya._common import argument, converted, document_reader, enum_value
from samya.mechanics import OverloadRule, Protocol, Tolerance
from samya.network import Lattice, Prescribed, SolverSettings

__all__ = [
    "ElasticDisplay",
    "ElasticExperiment",
    "ElasticRun",
    "display_elastic_run",
    "run_elastic_experiment",
]

EXPERIMENT_SCHEMA = "samya.elastic-experiment/1"


@dataclass(frozen=True)
class ElasticExperiment:
    """A frozen experiment manifest. ``inverted_triangle_rule`` is ``invalidate`` (the run is marked invalid)
    or ``exclude_tracers`` (a pre-declared recovery: tracers of inverted triangles are left out and the use of
    the rule is recorded)."""

    experiment_id: str
    lattice: Lattice
    sample_count: int
    seed: int
    mean_m: tuple[float, float]
    std_m: tuple[float, float]
    tolerance: Tolerance
    crowding_pressure_N: float = 0.0
    fracture: bool = True
    protocol: Protocol = Protocol.BATCH
    overload_rule: OverloadRule = OverloadRule.STRICT
    max_equilibrium_solves: int | None = None
    geometry_tolerance_m: float = 1e-9
    inverted_triangle_rule: str = "invalidate"
    prescribed: tuple[Prescribed, ...] = ()
    solver: SolverSettings = field(default_factory=SolverSettings)

    def to_dict(self) -> dict[str, Any]:
        fracture: dict[str, Any] = {"enabled": self.fracture}
        if self.fracture:
            fracture["protocol"] = enum_value(
                Protocol, self.protocol, "/manifest/fracture/protocol"
            )
            fracture["overload_rule"] = enum_value(
                OverloadRule, self.overload_rule, "/manifest/fracture/overload_rule"
            )
            if self.max_equilibrium_solves is not None:
                fracture["max_equilibrium_solves"] = self.max_equilibrium_solves
        out: dict[str, Any] = {
            "schema": EXPERIMENT_SCHEMA,
            "experiment_id": self.experiment_id,
            "lattice": self.lattice.to_dict(),
            "samples": {
                "count": self.sample_count,
                "seed": self.seed,
                "mean_m": list(self.mean_m),
                "std_m": list(self.std_m),
            },
            "crowding": {"pressure_N": self.crowding_pressure_N},
            "fracture": fracture,
            "tolerance": self.tolerance.to_dict(),
            "solver": {
                "method": "newton_cg",
                "max_iterations": self.solver.max_iterations,
                "max_linear_iterations": self.solver.max_linear_iterations,
            },
            "geometry_tolerance_m": self.geometry_tolerance_m,
            "inverted_triangle_rule": self.inverted_triangle_rule,
        }
        if self.prescribed:
            out["prescribed"] = [
                {"node": p.node, "displacement": list(p.displacement), "unit": "m"}
                for p in self.prescribed
            ]
        return out


@dataclass(frozen=True)
class ElasticRun:
    """A sealed ``samya.elastic-run/1``. ``status`` is ``valid``, ``valid_with_recovery`` or ``invalid``."""

    run_id: str
    experiment_id: str
    status: str
    invalid_reasons: tuple[str, ...]
    broken_bonds: tuple[str, ...]
    connected_components: int
    pruned_bonds: tuple[str, ...]
    inverted_triangles: tuple[int, ...]
    recovery: Mapping[str, Any]
    mass: Mapping[str, Any]
    geometry: Mapping[str, Any]
    equilibrium: Mapping[str, Any]
    controls: Mapping[str, Any]
    tracer_ids: tuple[str, ...]
    initial_m: tuple[tuple[float, float], ...]
    transformed_m: tuple[tuple[float, float], ...]
    retained: tuple[bool, ...]
    manifest_sha256: str
    result_sha256: str
    _raw: Mapping[str, Any] = field(repr=False, compare=False)

    def to_dict(self) -> dict[str, Any]:
        return dict(self._raw)

    def to_json(self) -> str:
        return json.dumps(self._raw, sort_keys=True)

    @classmethod
    @document_reader("elastic run")
    def from_dict(cls, data: Mapping[str, Any]) -> ElasticRun:
        t = data["tracers"]
        return cls(
            run_id=str(data["run_id"]),
            experiment_id=str(data["experiment_id"]),
            status=str(data["status"]),
            invalid_reasons=tuple(data["invalid_reasons"]),
            broken_bonds=tuple(data["broken_bonds"]),
            connected_components=int(data["connected_components"]),
            pruned_bonds=tuple(data.get("pruned_bonds", ())),
            inverted_triangles=tuple(data["inverted_triangles"]),
            recovery=dict(data["recovery"]),
            mass=dict(data["mass"]),
            geometry=dict(data["geometry"]),
            equilibrium=dict(data["equilibrium"]),
            controls=dict(data["controls"]),
            tracer_ids=tuple(t["id"]),
            initial_m=tuple((p[0], p[1]) for p in t["initial_m"]),
            transformed_m=tuple((p[0], p[1]) for p in t["transformed_m"]),
            retained=tuple(t["retained"]),
            manifest_sha256=str(data["manifest_sha256"]),
            result_sha256=str(data["result_sha256"]),
            _raw=dict(data),
        )


@dataclass(frozen=True)
class ElasticDisplay:
    """A sealed ``samya.elastic-display/1``: density estimates of one saved run. ``result_kind`` is always
    ``display_sensitivity``."""

    run_id: str
    result_kind: str
    display_sha256: str
    bandwidths_m: tuple[float, ...]
    modes: tuple[int, ...]
    mode_count_varies: bool
    result_sha256: str
    _raw: Mapping[str, Any] = field(repr=False, compare=False)

    def to_dict(self) -> dict[str, Any]:
        return dict(self._raw)

    @classmethod
    @document_reader("elastic display")
    def from_dict(cls, data: Mapping[str, Any]) -> ElasticDisplay:
        est = data["estimates"]
        return cls(
            run_id=str(data["run_id"]),
            result_kind=str(data["result_kind"]),
            display_sha256=str(data["display_sha256"]),
            bandwidths_m=tuple(float(e["bandwidth_m"]) for e in est),
            modes=tuple(int(e["modes"]) for e in est),
            mode_count_varies=bool(data["mode_count_varies"]),
            result_sha256=str(data["result_sha256"]),
            _raw=dict(data),
        )


def run_elastic_experiment(manifest: ElasticExperiment | Mapping[str, Any]) -> ElasticRun:
    """Run one frozen experiment manifest."""
    argument(manifest, (ElasticExperiment, Mapping), "manifest")
    doc = converted(
        "manifest",
        lambda: manifest.to_dict() if isinstance(manifest, ElasticExperiment) else dict(manifest),
    )
    return ElasticRun.from_dict(call("run_elastic_experiment", {"manifest": doc}))


def display_elastic_run(
    run: ElasticRun | Mapping[str, Any],
    bandwidths_m: Sequence[float],
    *,
    grid: int = 64,
    space: str = "transformed",
    include_density: bool = False,
) -> ElasticDisplay:
    """Gaussian density estimates of a saved run's retained tracers at each bandwidth. The run is checked
    against its seal and never re-solved."""
    argument(run, (ElasticRun, Mapping), "run")
    doc = converted("run", lambda: run.to_dict() if isinstance(run, ElasticRun) else dict(run))
    argument(bandwidths_m, (list, tuple, range), "bandwidths_m")
    display = {
        "bandwidths_m": list(bandwidths_m),
        "grid": grid,
        "space": space,
        "include_density": include_density,
    }
    return ElasticDisplay.from_dict(call("elastic_display", {"run": doc, "display": display}))
