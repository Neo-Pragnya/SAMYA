"""SAM-ELASTIC through the public API: the elastic data-space experiment."""

from __future__ import annotations

import dataclasses
import math

import pytest

import samya
from samya import ElasticExperiment, Lattice, LatticeKind, Prescribed, Tolerance


def experiment(pressure: float = 0.0, fracture: bool = True, **kw: object) -> ElasticExperiment:
    lattice = Lattice(
        "L",
        LatticeKind.TRIANGULATED,
        9,
        9,
        stiffness=100.0,
        strength=(2.0, 4.0, 3),
        supports="perimeter",
    )
    base = ElasticExperiment(
        experiment_id="E1",
        lattice=lattice,
        sample_count=400,
        seed=5,
        mean_m=(4.0, 3.5),
        std_m=(1.2, 1.0),
        tolerance=Tolerance(1e-9, 1e-9, 1.0),
        crowding_pressure_N=pressure,
        fracture=fracture,
    )
    return dataclasses.replace(base, **kw)  # type: ignore[arg-type]


def test_elastic_ac01_tracers_keep_identity_and_mass_across_a_tear() -> None:
    """SAM-ELASTIC-AC01: under crowding strong enough to tear bonds, every assigned tracer keeps one ID and
    one destination, and retained plus discarded mass is 1 (the two-tracer crack case is the Rust test
    crack_vertex_duplication_conserves_two_tracers).

    Not proven: that the two sides of a tear separate in the solve itself; the network solve keeps one
    position per node, so duplicated vertex copies start together and only reconstruction treats them apart.
    """
    run = samya.run_elastic_experiment(experiment(pressure=65.0))
    assert run.broken_bonds, "the fixture must tear"
    # A torn-off fragment still under crowding has no static equilibrium: the run says so instead of hiding it.
    assert run.status == "invalid" and run.equilibrium["state"] == "no_load_path"
    assert run.connected_components >= 2
    assert run.to_dict()["duplicated_vertices"], "a tear duplicates vertices"
    assert len(run.tracer_ids) == len(set(run.tracer_ids)) == len(run.transformed_m)
    assert abs(run.mass["retained"] + run.mass["discarded_mass"] - 1.0) < 1e-12
    assert run.mass["invalid_weights"] == 0


def test_elastic_ac02_zero_crowding_control() -> None:
    """SAM-ELASTIC-AC02: with zero crowding and an initially balanced mesh no bond ruptures and the geometry
    stays within the declared tolerance.

    Not proven: a pre-stressed initial mesh (the fixture starts at rest length, so balance is exact).
    """
    run = samya.run_elastic_experiment(experiment(pressure=0.0))
    assert run.status == "valid"
    assert run.broken_bonds == ()
    assert run.controls["zero_crowding"] is True
    assert run.geometry["within_tolerance"] is True
    assert run.connected_components == 1
    again = samya.run_elastic_experiment(experiment(pressure=0.0))
    assert again.run_id == run.run_id and again.result_sha256 == run.result_sha256


def test_elastic_ac03_bandwidth_changes_are_display_sensitivity() -> None:
    """SAM-ELASTIC-AC03: density estimates of the same saved run at different bandwidths keep the run ID and
    are labelled display-sensitivity results; the run is never re-solved and a tampered run is refused.

    Not proven: any rule for which bandwidth is "right"; the protocol only reports how mode counts move.
    """
    run = samya.run_elastic_experiment(experiment(pressure=1.0))
    narrow = samya.display_elastic_run(run, [0.15])
    wide = samya.display_elastic_run(run, [0.15, 0.6, 2.0], grid=48)
    for d in (narrow, wide):
        assert d.run_id == run.run_id
        assert d.result_kind == "display_sensitivity"
    assert narrow.display_sha256 != wide.display_sha256
    assert wide.modes[-1] <= wide.modes[0]
    tampered = run.to_dict()
    tampered["status"] = "valid_with_recovery"
    with pytest.raises(samya.SamyaError):
        samya.display_elastic_run(tampered, [0.5])


def test_elastic_ac04_inverted_triangles_invalidate_or_record_recovery() -> None:
    """SAM-ELASTIC-AC04: a step that inverts triangles marks the run invalid under ``invalidate``; under the
    pre-declared ``exclude_tracers`` rule the run is kept, the affected tracers are left out and the rule's use
    is recorded with the excluded mass.

    Not proven: inversions inside a cascade round between solves (only the final state is checked).
    """
    swap = (
        Prescribed(Lattice.node(4, 4), (2.0, 0.0)),
        Prescribed(Lattice.node(4, 5), (-2.0, 0.0)),
    )
    bad = samya.run_elastic_experiment(experiment(fracture=False, prescribed=swap))
    assert bad.status == "invalid"
    assert bad.inverted_triangles
    assert bad.recovery["applied"] is False
    kept = samya.run_elastic_experiment(
        experiment(fracture=False, prescribed=swap, inverted_triangle_rule="exclude_tracers")
    )
    assert kept.status == "valid_with_recovery"
    assert kept.recovery["applied"] is True
    assert kept.recovery["excluded_tracers"] == sum(not r for r in kept.retained) > 0
    assert kept.run_id != bad.run_id


def test_pruned_members_are_not_broken_bonds_and_do_not_tear_the_mesh() -> None:
    """Members the cascade prunes (they can carry no force) are listed in `pruned_bonds`, never in
    `broken_bonds`, and the mesh is split only along fractured bonds. In this case the same cascade run through
    `solve_fracture` on the run's crowding loads fractures 70 members and prunes 2 (review scan
    `elastic_pruned_scan.py`); the run used to report 72 broken bonds."""
    lattice = Lattice(
        "L",
        LatticeKind.TRIANGULATED,
        9,
        9,
        stiffness=100.0,
        strength=(0.05, 0.15, 3),
        supports="perimeter",
    )
    run = samya.run_elastic_experiment(
        ElasticExperiment(
            experiment_id="e",
            lattice=lattice,
            sample_count=400,
            seed=1,
            mean_m=(4.0, 3.5),
            std_m=(0.6, 0.6),
            tolerance=Tolerance(1e-9, 1e-9, 1.0),
            crowding_pressure_N=3.0,
            fracture=True,
            inverted_triangle_rule="exclude_tracers",
        )
    ).to_dict()
    pruned = set(run["pruned_bonds"])
    assert len(pruned) == 2
    assert not pruned & set(run["broken_bonds"])
    assert len(run["broken_bonds"]) == 70


def test_display_refuses_more_than_sixteen_bandwidths() -> None:
    """The display costs tracers x grid^2 per bandwidth, so the bandwidth list is capped at 16."""
    run = samya.run_elastic_experiment(experiment())
    samya.display_elastic_run(run, [0.1 * (i + 1) for i in range(16)], grid=8)
    with pytest.raises(samya.ValidationError) as exc:
        samya.display_elastic_run(run, [0.1 * (i + 1) for i in range(17)], grid=8)
    assert exc.value.code == "validation.domain"


def test_no_excluded_tracers_is_a_plain_zero_not_a_negative_zero() -> None:
    """With nothing excluded, ``recovery.excluded_mass`` is ``0.0``: the sum of no masses was written ``-0.0``
    (the floating-point sum of an empty list), a different spelling in the sealed text."""
    run = samya.run_elastic_experiment(experiment(pressure=0.0))
    mass = run.to_dict()["recovery"]["excluded_mass"]
    assert mass == 0.0 and math.copysign(1.0, mass) == 1.0
