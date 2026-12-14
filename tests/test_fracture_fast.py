"""The default exact fracture engine against independent pure-Python references.

The Rust tests compare the engine byte for byte with the reference engine; these tests check the public API
against `fractions.Fraction` references written here, on inputs large enough to need many rounds, both
protocols, both control modes, both overload rules and machine-integer overflow.
"""

from __future__ import annotations

import dataclasses
import random
from fractions import Fraction
from typing import Any

import pytest

import samya
from conftest import load, three_cables
from samya import Control, OverloadRule, Protocol, Record


def _reference(
    members: list[tuple[str, Fraction, Fraction]],
    mode: str,
    value: Fraction,
    protocol: str,
    inclusive: bool,
) -> dict[str, Any]:
    """Plain re-solve-every-round reference (the obvious O(N) per round algorithm)."""
    active = sorted(members)
    batches: list[list[str]] = []
    reactions: list[Fraction] = []
    while active:
        total_k = sum(k for _, k, _ in active)
        e = value / total_k if mode == "force" else value
        reactions.append(total_k * e)
        over = [
            (k * e - s, mid) for mid, k, s in active if (k * e >= s if inclusive else k * e > s)
        ]
        if not over:
            return {
                "state": "equilibrium",
                "batches": batches,
                "reaction": total_k * e,
                "rounds": reactions,
            }
        if protocol == "batch":
            removed = sorted(mid for _, mid in over)
        else:
            best = max(o for o, _ in over)
            removed = [min(mid for o, mid in over if o == best)]
        batches.append(removed)
        active = [m for m in active if m[0] not in removed]
    return {
        "state": "no_load_path",
        "batches": batches,
        "reaction": Fraction(0),
        "rounds": reactions,
    }


def _random_members(rng: random.Random, n: int, big: bool) -> list[tuple[str, Fraction, Fraction]]:
    out = []
    for i in range(n):
        k = Fraction(rng.randint(1, 60), rng.choice([1, 1, 2, 4, 10]))
        s = Fraction(rng.randint(5, 900), rng.choice([1, 1, 3, 100]))
        if big and i % 7 == 0:
            k *= 10**25
            s *= 10**24
        out.append((f"m{i:04d}", k, s))
    return out


def _model(members: list[tuple[str, Fraction, Fraction]]) -> samya.ElasticModel:
    return samya.ElasticModel.parallel(
        "random", tuple(samya.Member(id=m, stiffness=k, strength=s) for m, k, s in members)
    )


@pytest.mark.parametrize("seed", range(6))
def test_default_engine_matches_fraction_reference(seed: int) -> None:
    """Both protocols, both control modes, both rules, with and without integers past 128 bits."""
    rng = random.Random(seed)
    members = _random_members(rng, rng.randint(150, 400), big=seed % 2 == 1)
    strength_total = sum(s for _, _, s in members)
    for mode in ("force", "extension"):
        for protocol in ("batch", "sequential_largest_overload"):
            for inclusive in (False, True):
                if mode == "force":
                    value = strength_total * Fraction(rng.randint(5, 40), 100)
                    control = Control.force(value)
                else:
                    value = Fraction(rng.randint(1, 400), 10)
                    control = Control.extension(value)
                scenario = samya.LoadScenario(
                    scenario_id="s",
                    control=control,
                    protocol=Protocol(protocol),
                    overload_rule=OverloadRule.INCLUSIVE if inclusive else OverloadRule.STRICT,
                    record=Record.EVENTS,
                )
                result = samya.solve_fracture(_model(members), scenario)
                expected = _reference(members, mode, value, protocol, inclusive)
                assert result.state.value == expected["state"]
                assert [list(b) for b in result.removed_batches] == expected["batches"]
                assert result.reaction_n == expected["reaction"]
                assert [r.reaction_n for r in result.rounds] == expected["rounds"]


def test_events_record_keeps_the_history_without_active_lists() -> None:
    """``events`` rounds carry the removed members and an overloaded count; the history equals ``summary``."""
    m = three_cables((3, 3, 8))
    events = samya.solve_fracture(
        m,
        samya.LoadScenario(scenario_id="load", control=Control.force("9.6"), record=Record.EVENTS),
    )
    summary = samya.solve_fracture(
        m,
        samya.LoadScenario(scenario_id="load", control=Control.force("9.6"), record=Record.SUMMARY),
    )
    assert events.removed_batches == summary.removed_batches == (("A", "B"), ("C",))
    assert events.record is Record.EVENTS
    first = events.rounds[0]
    assert first.active is None
    assert first.overloaded_count == 2
    assert [mf.id for mf in first.members] == ["A", "B"]
    assert summary.rounds[0].overloaded_count is None
    assert summary.rounds[0].active == ("A", "B", "C")


def test_rounds_are_lazy_and_the_seal_covers_them() -> None:
    """The result document rebuilt from lazily held rounds verifies against its own ``result_sha256``."""
    r = samya.solve_fracture(three_cables(), load(Control.force("10.5")))
    rounds = r.rounds
    assert len(rounds) == 3
    assert "LazyList" in repr(rounds)
    assert rounds.raw(1)["reaction_N"] == "21/2"  # type: ignore[attr-defined]
    assert rounds.text(0).startswith('{"active":')  # type: ignore[attr-defined]
    assert rounds[-1] is rounds[2]
    assert [x.round for x in rounds[0:2]] == [1, 2]
    with pytest.raises(IndexError):
        rounds[3]
    doc = r.to_dict()
    sealed = doc.pop("result_sha256")
    assert samya.digest(doc) == sealed == r.result_sha256
    again = samya.FractureResult.from_dict(r.to_dict())
    assert again == r
    assert again.rounds == r.rounds
    assert again.rounds == tuple(r.rounds)
    assert again.rounds.__eq__(3) is NotImplemented
    assert samya.compare(r, again).changed == ()


def test_model_wire_form_is_built_once() -> None:
    """A frozen model serializes once; repeated solves reuse the text."""
    m = three_cables()
    first = m.wire_json
    assert m.wire_json is first
    assert '"members":[' in first


def _long_denominators(count: int, digits: int, seed: int = 1) -> samya.ElasticModel:
    rng = random.Random(seed)
    low, high = 10 ** (digits - 1), 10**digits
    return samya.ElasticModel.parallel(
        "long",
        tuple(
            samya.Member(f"m{i}", f"1/{rng.randrange(low, high)}", f"1/{rng.randrange(low, high)}")
            for i in range(count)
        ),
    )


def test_long_denominators_stop_at_the_default_digit_budget() -> None:
    """Review #15: common denominators past 20,000 digits end ``resource_limited`` at once, naming what was
    reached, instead of a run that grows with members times digits (50 members x 4000 digits took 115 s)."""
    scenario = samya.LoadScenario("s", control=Control.force("1"), record=Record.SUMMARY)
    r = samya.solve_fracture(_long_denominators(6, 4000), scenario)
    assert r.state is samya.FractureState.RESOURCE_LIMITED
    assert r.removed_batches == ()
    assert r.surviving is None
    assert r.reaction_n is None
    assert len(r.rounds) == 0
    budget = r.diagnostics["digit_budget"]
    assert budget["limit"] == "max_denominator_digits"
    assert budget["max_denominator_digits"] == 20000
    assert budget["max_scaled_digits"] == 100_000_000
    assert budget["reached"]["denominator_digits"]["stiffness"] > 20000
    assert budget["reached"]["scaled_digits"] is None
    assert r.diagnostics["equilibrium_solves"] == 0
    assert r.diagnostics["pending_active"] == [f"m{i}" for i in range(6)]
    assert "digit budget" in r.diagnostics["reason"]
    doc = r.to_dict()
    assert samya.digest({k: v for k, v in doc.items() if k != "result_sha256"}) == r.result_sha256
    # Five such members stay inside the default and solve as before.
    five = samya.solve_fracture(_long_denominators(5, 4000), scenario)
    assert five.state is samya.FractureState.NO_LOAD_PATH
    assert "digit_budget" not in five.diagnostics


def test_caller_sets_the_digit_budgets() -> None:
    """Both digit budgets are set per scenario; within them the history is the unbudgeted one."""
    model = _long_denominators(3, 45)
    plain = samya.LoadScenario("s", control=Control.force("1"))
    unbudgeted = samya.solve_fracture(model, plain)
    tight = dataclasses.replace(plain, max_denominator_digits=100)
    r = samya.solve_fracture(model, tight)
    assert r.state is samya.FractureState.RESOURCE_LIMITED
    reached = r.diagnostics["digit_budget"]["reached"]["denominator_digits"]
    assert r.diagnostics["digit_budget"]["limit"] == "max_denominator_digits"
    assert reached["stiffness"] > 100
    roomy = samya.solve_fracture(model, dataclasses.replace(plain, max_denominator_digits=1000))
    assert roomy.state == unbudgeted.state
    assert roomy.removed_batches == unbudgeted.removed_batches
    assert roomy.reaction_n == unbudgeted.reaction_n
    # Members x (stiffness digits + strength digits): 3 x (135 + 135) at most, more than 500.
    scaled = samya.solve_fracture(model, dataclasses.replace(plain, max_scaled_digits=500))
    assert scaled.state is samya.FractureState.RESOURCE_LIMITED
    budget = scaled.diagnostics["digit_budget"]
    assert budget["limit"] == "max_scaled_digits"
    assert budget["max_scaled_digits"] == 500
    digits = budget["reached"]["denominator_digits"]
    assert (
        budget["reached"]["scaled_digits"] == 3 * (digits["stiffness"] + digits["strength"]) > 500
    )
    again = samya.LoadScenario.from_dict(dataclasses.replace(tight, max_scaled_digits=7).to_dict())
    assert (again.max_denominator_digits, again.max_scaled_digits) == (100, 7)


@pytest.mark.parametrize("key", ["max_denominator_digits", "max_scaled_digits"])
def test_digit_budgets_must_be_positive(key: str) -> None:
    base = samya.LoadScenario("s", control=Control.force("1"))
    if key == "max_denominator_digits":
        scenario = dataclasses.replace(base, max_denominator_digits=0)
    else:
        scenario = dataclasses.replace(base, max_scaled_digits=0)
    with pytest.raises(samya.ValidationError) as exc:
        samya.solve_fracture(three_cables(), scenario)
    assert exc.value.code == "validation.domain"
    assert exc.value.path == f"/scenario/budget/{key}"
