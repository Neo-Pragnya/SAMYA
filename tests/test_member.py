"""SAM-MEMBER through the public API."""

from __future__ import annotations

import pytest
from hypothesis import given
from hypothesis import strategies as st

import samya
from samya import BalanceStatus, MemberLaw

TOL = 1e-9


def one_member(
    law: MemberLaw, x: float, *, reverse: bool = False, shift: float = 0.0
) -> samya.ElasticModel:
    a, b = ("N", "S") if reverse else ("S", "N")
    return samya.ElasticModel(
        model_id="one-member",
        topology=samya.Topology.NETWORK,
        dimension=1,
        nodes=(samya.Node("S", (0.0 + shift,)), samya.Node("N", (x + shift,))),
        supports=("S",),
        members=(
            samya.Member(id="m", law=law, from_node=a, to_node=b, rest_length=2.0, stiffness=100.0),
        ),
    )


def scenario(force: float | None = None) -> samya.LoadScenario:
    return samya.LoadScenario(
        scenario_id="static",
        loads=() if force is None else (samya.Load("N", (force,)),),
        tolerance=samya.Tolerance(absolute_n=1e-9, relative=1e-12, reference_force_n=10.0),
    )


def test_member_ac01_cable_tension_and_energy() -> None:
    """SAM-MEMBER-AC01: a cable at 2.1 m with L=2 m, k=100 N/m carries T=10 N and stores 0.5 J.

    Not proven: dynamic settling or convergence across time steps (this evaluates a given configuration;
    solve_equilibrium is tested in tests/test_equilibrium.py).
    """
    r = samya.evaluate_members(one_member(MemberLaw.CABLE, 2.1), scenario())
    m = r.member("m")
    assert m.signed_force_n == pytest.approx(10.0, abs=TOL)
    assert m.energy_j == pytest.approx(0.5, abs=TOL)
    assert m.extension_m == pytest.approx(0.1, abs=TOL)
    assert (m.state, m.active) == ("taut", True)
    assert r.total_energy_j == pytest.approx(0.5, abs=TOL)


def test_member_ac02_slack_cable_then_compressed_strut() -> None:
    """SAM-MEMBER-AC02: at 1.9 m the cable carries 0 N and a strut carries -10 N (tension positive).

    Not proven: buckling or any nonlinear strut behaviour.
    """
    cable = samya.evaluate_members(one_member(MemberLaw.CABLE, 1.9), scenario()).member("m")
    strut = samya.evaluate_members(one_member(MemberLaw.STRUT, 1.9), scenario()).member("m")
    assert cable.signed_force_n == 0.0
    assert (cable.state, cable.active, cable.energy_j) == ("slack", False, 0.0)
    assert strut.signed_force_n == pytest.approx(-10.0, abs=TOL)
    assert strut.state == "compressed"
    assert strut.energy_j == pytest.approx(0.5, abs=TOL)
    spring = samya.evaluate_members(one_member(MemberLaw.SPRING, 1.9), scenario()).member("m")
    assert spring.signed_force_n == pytest.approx(-10.0, abs=TOL)


def test_member_ac03_coincident_nodes_rejected_before_any_solve() -> None:
    """SAM-MEMBER-AC03: two nodes at the same position give a validation error naming the member.

    Not proven: detection of nearly coincident nodes (only exact zero length is rejected).
    """
    with pytest.raises(samya.ValidationError) as exc:
        samya.evaluate_members(one_member(MemberLaw.CABLE, 0.0), scenario())
    assert exc.value.code == "validation.coincident_nodes"
    assert exc.value.details == {"members": ["m"]}


def test_member_ac04_free_residual_zero_support_reaction_minus_ten() -> None:
    """SAM-MEMBER-AC04: +10 N at the free end balances the cable; the support keeps a -10 N reaction.

    Not proven: reactions for partially constrained supports (supports fix every axis).
    """
    r = samya.evaluate_members(one_member(MemberLaw.CABLE, 2.1), scenario(10.0))
    assert r.status is BalanceStatus.BALANCED
    free, support = r.node("N"), r.node("S")
    assert free.residual_n is not None and free.reaction_n is None
    assert free.residual_n[0] == pytest.approx(0.0, abs=TOL)
    assert free.internal_force_n[0] == pytest.approx(-10.0, abs=TOL)
    assert support.reaction_n is not None and support.residual_n is None
    assert support.reaction_n[0] == pytest.approx(-10.0, abs=TOL)
    assert support.internal_force_n[0] == pytest.approx(10.0, abs=TOL)
    assert r.reaction_sum_n[0] + r.external_sum_n[0] == pytest.approx(0.0, abs=TOL)
    assert r.free_residual_inf_n <= r.threshold_n


def test_member_ac04_unloaded_end_is_unbalanced() -> None:
    """SAM-MEMBER-AC04 (negative control): without the load the free residual is 10 N, above tolerance."""
    r = samya.evaluate_members(one_member(MemberLaw.CABLE, 2.1), scenario())
    assert r.status is BalanceStatus.UNBALANCED
    assert r.free_residual_inf_n == pytest.approx(10.0, abs=TOL)


@given(shift=st.floats(-1e4, 1e4), reverse=st.booleans(), x=st.floats(0.5, 4.0))
def test_translation_and_endpoint_reversal_keep_forces_per_node(
    shift: float, reverse: bool, x: float
) -> None:
    """Forces compared by physical node ID survive a rigid shift and a swap of endpoint order."""
    base = samya.evaluate_members(one_member(MemberLaw.SPRING, x), scenario())
    moved = samya.evaluate_members(
        one_member(MemberLaw.SPRING, x, reverse=reverse, shift=shift), scenario()
    )
    for node in ("S", "N"):
        assert moved.node(node).internal_force_n[0] == pytest.approx(
            base.node(node).internal_force_n[0], abs=1e-6
        )
    assert moved.member("m").signed_force_n == pytest.approx(
        base.member("m").signed_force_n, abs=1e-6
    )
    assert moved.total_energy_j == pytest.approx(base.total_energy_j, abs=1e-6)


def test_units_must_be_declared_si() -> None:
    model = one_member(MemberLaw.CABLE, 2.1)
    bad = samya.ElasticModel(**{**model.__dict__, "units": samya.Units(force="kN")})
    with pytest.raises(samya.ValidationError) as exc:
        samya.evaluate_members(bad, scenario())
    assert exc.value.code == "validation.units"


def test_member_documents_round_trip() -> None:
    model = one_member(MemberLaw.STRUT, 1.9)
    assert samya.ElasticModel.from_dict(model.to_dict()) == model
    s = scenario(10.0)
    assert samya.LoadScenario.from_dict(s.to_dict()) == s
    r = samya.evaluate_members(model, s)
    assert samya.MemberReport.from_dict(r.to_dict()) == r


def test_two_dimensional_triangle_balances_internally() -> None:
    model = samya.ElasticModel(
        model_id="tri",
        topology=samya.Topology.NETWORK,
        dimension=2,
        nodes=(
            samya.Node("A", (0.0, 0.0)),
            samya.Node("B", (3.0, 0.0)),
            samya.Node("C", (1.0, 2.0)),
        ),
        supports=("A",),
        members=(
            samya.Member(
                "ab", 40.0, law=MemberLaw.CABLE, from_node="A", to_node="B", rest_length=2.5
            ),
            samya.Member(
                "bc", 25.0, law=MemberLaw.STRUT, from_node="B", to_node="C", rest_length=3.5
            ),
            samya.Member(
                "ca", 10.0, law=MemberLaw.SPRING, from_node="C", to_node="A", rest_length=2.0
            ),
        ),
    )
    r = samya.evaluate_members(model, scenario())
    for axis in (0, 1):
        assert sum(n.internal_force_n[axis] for n in r.nodes) == pytest.approx(0.0, abs=1e-9)
    assert r.dimension == 2


@pytest.mark.parametrize("x", [1e200, 1e160])
def test_member_values_beyond_binary64_are_a_typed_error(x: float) -> None:
    """A configuration whose force or energy overflows binary64 is refused with a typed error; it used to come
    back `balanced` with null numbers and fail in Python with a bare TypeError."""
    with pytest.raises(samya.ValidationError) as exc:
        samya.evaluate_members(one_member(MemberLaw.SPRING, x), scenario())
    assert exc.value.code == "validation.domain"


def test_distances_beyond_1e154_do_not_overflow() -> None:
    """Coordinates whose squared difference overflows still give a finite length (scaled computation)."""
    model = samya.ElasticModel(
        model_id="far",
        topology=samya.Topology.NETWORK,
        dimension=2,
        nodes=(samya.Node("S", (0.0, 0.0)), samya.Node("N", (3e200, 4e200))),
        supports=("S",),
        members=(
            samya.Member(
                id="m",
                law=MemberLaw.SPRING,
                from_node="S",
                to_node="N",
                rest_length=5e200,
                stiffness=1e-300,
            ),
        ),
    )
    report = samya.evaluate_members(model, scenario())
    assert report.members[0].length_m == pytest.approx(5e200, rel=1e-15)
