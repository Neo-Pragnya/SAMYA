"""The real mechanics inputs the figures and explainers share, and helpers that run them.

Each builder is the same input as a checked example under examples/mechanics/, so a page can quote the example
and show the figure side by side. Nothing here computes a mechanical answer: every number a figure draws comes
from the package's result. This module registers no figure itself (build.py imports every ``mech_*`` module).

Floating-point results (network solves, the elastic experiment) are drawn with a fixed, small number of
decimals so that the committed bytes are the same on every platform the CI runs on.
"""

from __future__ import annotations

import math
import re
from fractions import Fraction
from pathlib import Path

from samya_run import REPO

import samya

__all__ = [
    "HANGER_POSITIONS",
    "TRUSS_LOADS",
    "bench_cell",
    "elastic_lattice",
    "elastic_manifest",
    "frac",
    "hanger",
    "hanger_scenario",
    "rope",
    "rope_scenario",
    "truss",
    "truss_scenario",
    "two_triangles",
]

# --- the three-strand rope (examples/mechanics/rope_three_strands.py, first_fracture.py) ---------------------


def rope(limits: tuple[int, int, int] = (3, 5, 8)) -> samya.ElasticModel:
    """Three strands A, B, C side by side: stiffness 10 N/m each, strengths ``limits`` in N."""
    name = "three-cables" if limits == (3, 5, 8) else "three-cables-weak"
    return samya.ElasticModel.parallel(
        name,
        tuple(
            samya.Member(id=m, stiffness=10, strength=s) for m, s in zip("ABC", limits, strict=True)
        ),
    )


def rope_scenario(
    control: samya.Control, protocol: samya.Protocol = samya.Protocol.BATCH
) -> samya.LoadScenario:
    return samya.LoadScenario(
        scenario_id=f"{control.mode.value}-{control.value}", control=control, protocol=protocol
    )


def frac(value: Fraction | None) -> str:
    """An exact value as the core writes it: ``21/4``, ``3``; ``None`` as ``none``."""
    if value is None:
        return "none"
    return (
        str(value.numerator) if value.denominator == 1 else f"{value.numerator}/{value.denominator}"
    )


# --- the two-bar truss (examples/mechanics/two_bar_truss.py) --------------------------------------------------

TRUSS_LOADS: tuple[tuple[str, tuple[float, float]], ...] = (
    ("down", (0.0, -120.0)),
    ("down-right", (90.0, -120.0)),
    ("up", (0.0, 120.0)),
)
TRUSS_TOL = samya.Tolerance(absolute_n=1e-9, relative=1e-9, reference_force_n=100.0)


def truss(supports: tuple[str, ...] = ("L", "R")) -> samya.ElasticModel:
    def bar(name: str, start: str) -> samya.Member:
        return samya.Member(
            name,
            stiffness=20000.0,
            law=samya.MemberLaw.SPRING,
            from_node=start,
            to_node="T",
            rest_length=2.5,
        )

    return samya.ElasticModel(
        model_id="two-bar",
        topology=samya.Topology.NETWORK,
        dimension=2,
        nodes=(
            samya.Node("L", (0.0, 0.0)),
            samya.Node("R", (4.0, 0.0)),
            samya.Node("T", (2.0, 1.5)),
        ),
        supports=supports,
        members=(bar("a", "L"), bar("b", "R")),
    )


def truss_scenario(
    name: str, force: tuple[float, float], max_iterations: int = 200
) -> samya.NetworkScenario:
    return samya.NetworkScenario(
        name,
        TRUSS_TOL,
        loads=(samya.NetworkLoad("T", force),),
        solver=samya.SolverSettings(max_iterations=max_iterations),
    )


# --- the hanger network (examples/mechanics/network_fracture.py) ---------------------------------------------

HANGER_POSITIONS: dict[str, tuple[float, float]] = {
    "S1": (0.0, 3.0),
    "S2": (4.0, 3.0),
    "S3": (2.0, 3.0),
    "X": (2.0, 1.5),
    "A": (2.0, 0.0),
}
HANGER_CABLES = (
    ("a", "S1", "A", 65.0),
    ("b", "S2", "A", 65.0),
    ("c", "S3", "X", 25.0),
    ("d", "X", "A", 200.0),
)


def hanger() -> samya.ElasticModel:
    p = HANGER_POSITIONS
    return samya.ElasticModel(
        model_id="hanger",
        topology=samya.Topology.NETWORK,
        dimension=2,
        nodes=tuple(samya.Node(name, xy) for name, xy in p.items()),
        supports=("S1", "S2", "S3"),
        members=tuple(
            samya.Member(
                name,
                stiffness=5000.0,
                strength=strength,
                law=samya.MemberLaw.CABLE,
                from_node=a,
                to_node=b,
                rest_length=math.dist(p[a], p[b]),
            )
            for name, a, b, strength in HANGER_CABLES
        ),
    )


def hanger_scenario(weight: float) -> samya.NetworkScenario:
    return samya.NetworkScenario(
        f"hang-{weight:g}", TRUSS_TOL, loads=(samya.NetworkLoad("A", (0.0, -weight)),)
    )


# --- the elastic experiment (examples/mechanics/elastic_experiment.py) ----------------------------------------


def elastic_lattice() -> samya.Lattice:
    return samya.Lattice(
        "mesh-10",
        samya.LatticeKind.TRIANGULATED,
        10,
        10,
        stiffness=100.0,
        strength=(1.0, 8.0, 11),
        supports="perimeter",
    )


def elastic_manifest(pressure: float, fracture: bool) -> samya.ElasticExperiment:
    return samya.ElasticExperiment(
        experiment_id="crowding-50",
        lattice=elastic_lattice(),
        sample_count=400,
        seed=5,
        mean_m=(4.5, 4.5),
        std_m=(1.2, 1.0),
        tolerance=samya.Tolerance(1e-9, 1e-9, 1.0),
        crowding_pressure_N=pressure,
        fracture=fracture,
        inverted_triangle_rule="invalidate",
    )


# --- component counts (examples/mechanics/component_counts.py) -----------------------------------------------


def two_triangles() -> samya.DistanceGraph:
    edges = (
        samya.Edge("p1", "p2", 1),
        samya.Edge("p2", "p3", 1),
        samya.Edge("p1", "p3", 1),
        samya.Edge("p4", "p5", 1),
        samya.Edge("p5", "p6", 1),
        samya.Edge("p4", "p6", 1),
        samya.Edge("p3", "p4", 4),
    )
    return samya.DistanceGraph("two-triangles", ("p1", "p2", "p3", "p4", "p5", "p6"), edges)


# --- committed benchmark tables (benchmarks/*.md) -------------------------------------------------------------


def bench_cell(file: str, row_start: str, column: str, *, section: str | None = None) -> str:
    """The text of one cell of a committed benchmark table, exactly as written.

    ``row_start`` is the start of the row's first cells joined by ``|`` (for example ``"50,000 | batch |
    summary"``); ``column`` is the header text. ``section`` limits the search to the part after that heading.
    Stops the build if the table or the row is not found exactly once.
    """
    text = Path(REPO / "benchmarks" / file).read_text(encoding="utf-8")
    if section is not None:
        if section not in text:
            raise SystemExit(f"benchmark table check failed: {file}: no section {section!r}")
        text = text.split(section, 1)[1]
    header: list[str] | None = None
    hits: list[str] = []
    for line in text.splitlines():
        if not line.startswith("|"):
            header = None
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if header is None:
            header = cells
            continue
        if all(re.fullmatch(r":?-+:?", c) for c in cells):
            continue
        if " | ".join(cells).startswith(row_start) and column in header:
            hits.append(cells[header.index(column)])
    if len(hits) != 1:
        raise SystemExit(
            f"benchmark table check failed: {file}: row {row_start!r} / {column!r} found {len(hits)} times"
        )
    return hits[0]
