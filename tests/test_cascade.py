"""SAM-CASCADE through the public API."""

from __future__ import annotations

import random
from fractions import Fraction

import pytest
from hypothesis import given
from hypothesis import strategies as st

import samya
from conftest import load, three_cables
from samya import Control, FractureState, Protocol


def test_cascade_ac01_batch_removes_simultaneous_overloads_together() -> None:
    """SAM-CASCADE-AC01: batch protocol at 9.6 N with limits 3,3,8 fails {A,B} then {C}.

    Not proven: protocols for networks where load paths are not parallel (covered by the network cascade tests
    in tests/test_equilibrium.py).
    """
    r = samya.solve_fracture(three_cables((3, 3, 8)), load(Control.force("9.6")))
    assert r.removed_batches == (("A", "B"), ("C",))
    assert r.state is FractureState.NO_LOAD_PATH
    first = r.rounds[0]
    assert first.active == ("A", "B", "C")
    assert [m.force_n for m in first.members] == [Fraction(16, 5)] * 3
    assert [m.overloaded for m in first.members] == [True, True, False]
    assert r.rounds[1].members[0].force_n == Fraction(48, 5)


def test_cascade_ac02_sequential_largest_overload_alphabetical_ties() -> None:
    """SAM-CASCADE-AC02: sequential largest-overload, alphabetical tie break, removes A, B, C in three rounds.

    Not proven: cascades under a ratio rule (T / T_max); absolute overload (T - T_max) is the decided measure
    (docs/open-questions.md, decided on 2026-12-14).
    """
    r = samya.solve_fracture(
        three_cables((3, 3, 8)), load(Control.force("9.6"), Protocol.SEQUENTIAL_LARGEST_OVERLOAD)
    )
    assert r.removed_batches == (("A",), ("B",), ("C",))
    assert [rd.removed for rd in r.rounds] == [("A",), ("B",), ("C",)]
    # B and C equilibrate at 4.8 N after A goes; B then exceeds 3 N.
    assert [m.force_n for m in r.rounds[1].members] == [Fraction(24, 5), Fraction(24, 5)]
    assert r.protocol is Protocol.SEQUENTIAL_LARGEST_OVERLOAD
    assert r.diagnostics["equilibrium_solves"] == 3
    batch = samya.solve_fracture(three_cables((3, 3, 8)), load(Control.force("9.6")))
    assert batch.diagnostics["equilibrium_solves"] == 2


def test_cascade_ac03_input_order_does_not_change_history() -> None:
    """SAM-CASCADE-AC03: reordering the members leaves the normalized event history identical.

    Not proven: invariance under renaming IDs (ties are broken by ID, so renaming may legitimately change order).
    """
    for protocol in Protocol:
        reference = samya.solve_fracture(three_cables(), load(Control.force("10.5"), protocol))
        rng = random.Random(7)
        for _ in range(5):
            members = list(three_cables().members)
            rng.shuffle(members)
            shuffled = samya.ElasticModel.parallel("three-cables", tuple(members))
            r = samya.solve_fracture(shuffled, load(Control.force("10.5"), protocol))
            assert r.rounds == reference.rounds
            assert r.removed_batches == reference.removed_batches == (("A",), ("B",), ("C",))


def test_cascade_ac04_budget_exhausted_is_resource_limited_without_new_fracture() -> None:
    """SAM-CASCADE-AC04: when the equilibrium budget runs out, the result is resource_limited, keeps the rounds
    already established, names the pending set, and asserts no fracture for the unsolved state.

    The iterative network backend's own iteration limit is tested separately
    (test_cascade_ac04_network_iteration_limit_is_resource_limited_without_new_fracture).
    """
    r = samya.solve_fracture(three_cables(), load(Control.force("10.5"), budget=2))
    assert r.state is FractureState.RESOURCE_LIMITED
    assert r.removed_batches == (("A",), ("B",))
    assert r.reaction_n is None and r.extension_m is None and r.surviving is None
    assert r.diagnostics["pending_active"] == ["C"]
    assert r.diagnostics["equilibrium_solves"] == 2
    assert r.ledger["carried_N"] is None and r.ledger["unmet_N"] is None
    enough = samya.solve_fracture(three_cables(), load(Control.force("10.5"), budget=4))
    assert enough.state is FractureState.NO_LOAD_PATH


def test_force_control_conserves_load_every_round() -> None:
    r = samya.solve_fracture(three_cables(), load(Control.force("10.5")))
    assert all(rd.reaction_n == Fraction(21, 2) for rd in r.rounds)
    # Independent of the core's own ledger: the member forces of every round add up to the applied load.
    assert all(sum(m.force_n for m in rd.members) == Fraction(21, 2) for rd in r.rounds)
    assert r.ledger["rounds_conserve_load"] is True
    assert r.ledger["unmet_N"] == "21/2"


@given(
    members=st.lists(st.tuples(st.integers(1, 40), st.integers(1, 60)), min_size=1, max_size=7),
    load_n=st.integers(0, 300),
)
def test_protocols_reach_the_same_survivors(members: list[tuple[int, int]], load_n: int) -> None:
    """Under force control both protocols end with the same survivors; only the history differs."""
    model = samya.ElasticModel.parallel(
        "random",
        tuple(samya.Member(f"m{i}", k, s) for i, (k, s) in enumerate(members)),
    )
    batch = samya.solve_fracture(model, load(Control.force(load_n)))
    seq = samya.solve_fracture(
        model, load(Control.force(load_n), Protocol.SEQUENTIAL_LARGEST_OVERLOAD)
    )
    assert batch.surviving == seq.surviving
    assert batch.state == seq.state


def test_enum_fields_given_as_their_text_are_read_and_wrong_text_is_a_validation_error() -> None:
    """Enum fields are ``StrEnum``: their wire text (``record="events"``) works like the member when the scenario
    is written or solved, and an unknown text raises ``ValidationError`` (in 0.1.0 ``to_dict()`` raised a bare
    ``AttributeError``)."""
    import dataclasses

    from samya.errors import ValidationError

    as_text = dataclasses.replace(
        load(Control.force("10.5")),
        record="events",  # type: ignore[arg-type]
        protocol="batch",  # type: ignore[arg-type]
        overload_rule="strict",  # type: ignore[arg-type]
    )
    as_enum = dataclasses.replace(
        load(Control.force("10.5")),
        record=samya.Record.EVENTS,
        protocol=samya.Protocol.BATCH,
        overload_rule=samya.OverloadRule.STRICT,
    )
    assert as_text.to_dict() == as_enum.to_dict()
    assert samya.solve_fracture(three_cables(), as_text) == samya.solve_fracture(
        three_cables(), as_enum
    )
    bad = dataclasses.replace(load(Control.force("10.5")), record="every-round")  # type: ignore[arg-type]
    with pytest.raises(ValidationError) as exc:
        bad.to_dict()
    assert (exc.value.code, exc.value.path) == ("validation.field", "/scenario/record")
