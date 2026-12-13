"""The default exact fracture engine (Stage B performance work) against independent pure-Python references.

The Rust tests compare the engine byte for byte with the Stage A engine; these tests check the public API
against `fractions.Fraction` references written here, on inputs large enough to need many rounds, both
protocols, both control modes, both overload rules and machine-integer overflow.
"""

from __future__ import annotations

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
