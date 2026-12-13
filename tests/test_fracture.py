"""SAM-FRACTURE through the public API."""

from __future__ import annotations

from fractions import Fraction

import samya
from conftest import load, three_cables
from samya import Control, FractureState


def test_fracture_ac01_equal_to_strength_survives() -> None:
    """SAM-FRACTURE-AC01: at 9 N every cable carries exactly 3 N; A survives under strict overload.

    Not proven: rounding behaviour of a floating-point backend near the threshold (exact arithmetic only).
    """
    r = samya.solve_fracture(three_cables(), load(Control.force("9")))
    assert r.state is FractureState.EQUILIBRIUM
    assert r.removed_batches == ()
    assert r.reaction_n == 9
    assert r.surviving == ("A", "B", "C")
    assert [m.force_n for m in r.rounds[0].members] == [3, 3, 3]
    assert r.overload_rule is samya.OverloadRule.STRICT


def test_fracture_ac02_only_a_breaks_then_four_point_eight_each() -> None:
    """SAM-FRACTURE-AC02: at 9.6 N only A breaks; B and C equilibrate at 4.8 N each; reaction 48/5.

    Not proven: dynamic recoil when A snaps (quasi-static model).
    """
    r = samya.solve_fracture(three_cables(), load(Control.force("9.6")))
    assert r.removed_batches == (("A",),)
    assert r.reaction_n == Fraction(48, 5)
    assert r.to_dict()["reaction_N"] == "48/5"
    assert [(m.id, m.force_n) for m in r.rounds[-1].members] == [
        ("B", Fraction(24, 5)),
        ("C", Fraction(24, 5)),
    ]
    assert r.extension_m == Fraction(12, 25)


def test_fracture_ac03_ordered_batches_and_no_load_path() -> None:
    """SAM-FRACTURE-AC03: at 10.5 N the batches are [A], [B], [C] and no load path remains.

    Not proven: what happens to the plate after collapse (the model stops at no_load_path).
    """
    r = samya.solve_fracture(three_cables(), load(Control.force("10.5")))
    assert r.state is FractureState.NO_LOAD_PATH
    assert r.removed_batches == (("A",), ("B",), ("C",))
    assert r.reaction_n == 0
    assert r.surviving == ()
    assert [m.force_n for m in r.rounds[1].members] == [Fraction(21, 4)] * 2


def test_fracture_ac04_extension_control_holds_survivors_at_three_point_five() -> None:
    """SAM-FRACTURE-AC04: at a fixed 0.35 m only A breaks and the support reaction drops from 10.5 N to 7 N.

    Not proven: actuator compliance (the extension is held perfectly).
    """
    r = samya.solve_fracture(three_cables(), load(Control.extension("0.35")))
    assert r.state is FractureState.EQUILIBRIUM
    assert r.removed_batches == (("A",),)
    assert r.reaction_n == 7
    assert r.rounds[0].reaction_n == Fraction(21, 2)
    assert [m.force_n for m in r.rounds[-1].members] == [Fraction(7, 2)] * 2
    assert r.ledger["mode"] == "extension"


def test_force_and_extension_side_by_side() -> None:
    """Same initial state (3.5 N each), different actuator: force control collapses, extension control holds."""
    force = samya.solve_fracture(three_cables(), load(Control.force("10.5")))
    ext = samya.solve_fracture(three_cables(), load(Control.extension("0.35")))
    assert force.rounds[0].members == ext.rounds[0].members
    assert force.state is FractureState.NO_LOAD_PATH
    assert ext.state is FractureState.EQUILIBRIUM


def test_scaling_everything_keeps_extensions_and_order() -> None:
    base = samya.solve_fracture(three_cables(), load(Control.force("10.5")))
    scaled_model = samya.ElasticModel.parallel(
        "scaled",
        tuple(samya.Member(m.id, 70, int(str(m.strength)) * 7) for m in three_cables().members),
    )
    scaled = samya.solve_fracture(scaled_model, load(Control.force("73.5")))
    assert scaled.removed_batches == base.removed_batches
    assert [r.extension_m for r in scaled.rounds] == [r.extension_m for r in base.rounds]


def test_inclusive_rule_breaks_at_equality() -> None:
    s = samya.LoadScenario(
        scenario_id="incl", control=Control.force(9), overload_rule=samya.OverloadRule.INCLUSIVE
    )
    r = samya.solve_fracture(three_cables(), s)
    assert r.removed_batches[0] == ("A",)


def test_fraction_and_decimal_inputs_are_exact() -> None:
    a = samya.solve_fracture(three_cables(), load(Control.force(Fraction(48, 5))))
    b = samya.solve_fracture(three_cables(), load(Control.force("9.6")))
    assert a.rounds == b.rounds
    model = samya.ElasticModel.parallel(
        "exact", (samya.Member("A", "0.1", Fraction(1, 3)), samya.Member("B", 1, "1e-1"))
    )
    r = samya.solve_fracture(model, load(Control.force("0.11")))
    assert r.rounds[0].extension_m == Fraction(1, 10)


def test_fracture_round_trip_and_compare() -> None:
    a = samya.solve_fracture(three_cables(), load(Control.force("9.6")))
    assert samya.FractureResult.from_dict(a.to_dict()) == a
    b = samya.solve_fracture(three_cables(), load(Control.extension("0.35")))
    c = samya.compare(a, b)
    assert c.kind == "fracture-result"
    assert c.deltas["reaction_N"] == "-13/5"
    assert c.same_model and not c.same_scenario
    assert samya.ElasticModel.from_dict(three_cables().to_dict()) == three_cables()
    s = load(Control.extension("0.35"), budget=3)
    assert samya.LoadScenario.from_dict(s.to_dict()) == s


def test_summary_record_keeps_only_overloaded_rows() -> None:
    """``Record.SUMMARY`` keeps the full event history but only the overloaded members' forces."""
    s = samya.LoadScenario(
        scenario_id="summary", control=Control.force("10.5"), record=samya.Record.SUMMARY
    )
    summary = samya.solve_fracture(three_cables(), s)
    full = samya.solve_fracture(three_cables(), load(Control.force("10.5")))
    assert summary.record is samya.Record.SUMMARY and full.record is samya.Record.FULL
    assert summary.removed_batches == full.removed_batches
    assert [rd.active for rd in summary.rounds] == [rd.active for rd in full.rounds]
    assert [[m.id for m in rd.members] for rd in summary.rounds] == [["A"], ["B"], ["C"]]
    assert samya.LoadScenario.from_dict(s.to_dict()) == s
