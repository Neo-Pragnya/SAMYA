"""SAM-CAPACITY through the public API."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

from hypothesis import given
from hypothesis import strategies as st

import samya
from conftest import guide_model, outage
from samya import AllocationStatus

REPO = Path(__file__).resolve().parents[1]


def test_capacity_ac01_partial_fifteen_of_thirty() -> None:
    """SAM-CAPACITY-AC01: one eligible route, demand 30, capacity 50, load 35 gives partial 15/15.

    Not proven: allocation across several routes (covered by the SAM-RESOURCE tests).
    """
    r = samya.allocate_capacity(guide_model(), outage())
    assert r.status is AllocationStatus.PARTIAL
    assert (r.recovered, r.unmet) == (15, 15)
    assert r.limiting[0].kind == "route_capacity"
    assert r.limiting[0].available == 15
    assert r.decided_by == "capacity_bound"


def test_capacity_ac01_boundaries_full_overfull_and_complete() -> None:
    """SAM-CAPACITY-AC01: exhausted (50/50) and over-full (9/4) routes recover 0; demand 15 completes.

    Not proven: behaviour for quantities above 2^64-1 (rejected as invalid numbers).
    """
    assert samya.allocate_capacity(guide_model(50, 50), outage()).recovered == 0
    over = samya.allocate_capacity(guide_model(4, 9), outage(3))
    assert (over.status, over.recovered, over.unmet) == (AllocationStatus.PARTIAL, 0, 3)
    assert any("over capacity by 5" in a for a in over.assumptions)
    done = samya.allocate_capacity(guide_model(), outage(15))
    assert (done.status, done.recovered, done.unmet) == (AllocationStatus.COMPLETE, 15, 0)
    assert done.limiting == ()


def test_capacity_ac02_shared_headroom_six() -> None:
    """SAM-CAPACITY-AC02: a shared index with 6 spare limits recovery to 6, leaving 24 unmet.

    Not proven: several shared resources with per-route costs (covered by the SAM-RESOURCE tests).
    """
    r = samya.allocate_capacity(guide_model(headroom=6), outage())
    assert (r.status, r.recovered, r.unmet) == (AllocationStatus.PARTIAL, 6, 24)
    assert [(c.kind, c.id) for c in r.limiting] == [("shared_resource", "index")]


def test_capacity_ac03_ineligible_route_with_missing_capacity() -> None:
    """SAM-CAPACITY-AC03: an ineligible route recovers a known 0 even though its capacity is unknown.

    Not proven: how the caller decided eligibility (SAMYA accepts the mask; it never decides it).
    """
    r = samya.allocate_capacity(guide_model(capacity=None), outage(eligible=False))
    assert (r.status, r.recovered, r.unmet) == (AllocationStatus.PARTIAL, 0, 30)
    assert r.decided_by == "ineligible"
    assert r.missing_inputs == ()


def test_capacity_ac04_unknown_capacity_names_the_input_and_keeps_age() -> None:
    """SAM-CAPACITY-AC04: unknown endpoint capacity with positive demand gives unknown, null quantities and the
    missing input by name, with the expired observation's timestamp and age.

    Not proven: that the caller's staleness rule was right; SAMYA only reports the age it is given.
    """
    stale = samya.Measurement(None, observed_at="2026-12-13T09:00:00Z", note="expired")
    r = samya.allocate_capacity(guide_model(capacity=stale), outage(as_of="2026-12-13T09:05:00Z"))
    assert r.status is AllocationStatus.UNKNOWN
    assert r.recovered is None and r.unmet is None
    assert r.allocations[0].recovered is None
    (missing,) = r.missing_inputs
    assert missing.input == "routes/mirror/capacity"
    assert (missing.reason, missing.observed_at, missing.age_s) == (
        "expired",
        "2026-12-13T09:00:00Z",
        300,
    )


def test_capacity_ac04_unknown_shared_headroom() -> None:
    """SAM-CAPACITY-AC04: explicit null shared headroom (a known dependency with unknown headroom) is unknown.

    Not proven: anything about the dependency beyond what the model lists.
    """
    r = samya.allocate_capacity(guide_model(headroom=None), outage())
    assert r.status is AllocationStatus.UNKNOWN
    assert r.missing_inputs[0].input == "resources/index/headroom"
    assert r.missing_inputs[0].reason == "unknown"
    assert r.missing_inputs[0].age_s is None


def test_capacity_ac05_zero_demand_with_missing_readings() -> None:
    """SAM-CAPACITY-AC05: zero demand is complete with 0/0 even when every reading is missing.

    Not proven: nothing further; the case is fully determined by the inputs.
    """
    r = samya.allocate_capacity(guide_model(None, None, None), outage(0))
    assert (r.status, r.recovered, r.unmet) == (AllocationStatus.COMPLETE, 0, 0)
    assert r.decided_by == "zero_demand"


def test_omitted_unknown_and_zero_headroom_are_distinct() -> None:
    """Omitted headroom = not modeled; None = unknown; 0 = measured binding limit."""
    omitted = samya.allocate_capacity(guide_model(), outage())
    unknown = samya.allocate_capacity(guide_model(headroom=None), outage())
    zero = samya.allocate_capacity(guide_model(headroom=0), outage())
    assert (omitted.status, omitted.recovered) == (AllocationStatus.PARTIAL, 15)
    assert unknown.status is AllocationStatus.UNKNOWN
    assert (zero.status, zero.recovered, zero.unmet) == (AllocationStatus.PARTIAL, 0, 30)


@given(
    demand=st.integers(0, 10_000),
    capacity=st.integers(0, 10_000),
    used=st.integers(0, 10_000),
    headroom=st.one_of(st.none(), st.integers(0, 10_000)),
    eligible=st.booleans(),
)
def test_conservation_recovered_plus_unmet_is_demand(
    demand: int, capacity: int, used: int, headroom: int | None, eligible: bool
) -> None:
    """Every unit of displaced demand is either recovered or unmet; recovery never exceeds any bound."""
    model = (
        guide_model(capacity, used) if headroom is None else guide_model(capacity, used, headroom)
    )
    r = samya.allocate_capacity(model, outage(demand, eligible))
    assert r.recovered is not None and r.unmet is not None
    assert r.recovered + r.unmet == demand
    assert r.recovered <= max(0, capacity - used) or demand == 0
    if headroom is not None:
        assert r.recovered <= headroom


def test_results_are_byte_identical_and_digest_stamped() -> None:
    a = samya.allocate_capacity(guide_model(headroom=6), outage())
    b = samya.allocate_capacity(guide_model(headroom=6), outage())
    assert a.to_json() == b.to_json()
    assert len(a.result_sha256) == 64 and len(a.input_sha256) == 64
    assert a.model_sha256 == samya.digest(guide_model(headroom=6).to_dict())
    assert a.solver.version == samya.__version__


def test_model_digest_pin() -> None:
    model = guide_model()
    pinned = outage(model_sha256=samya.digest(model.to_dict()))
    assert samya.allocate_capacity(model, pinned).recovered == 15


def test_compare_shared_limit_against_baseline() -> None:
    """The shared limit moves the projection: 15 -> 6 recovered, a delta of -9."""
    baseline = samya.allocate_capacity(guide_model(), outage())
    candidate = samya.allocate_capacity(guide_model(headroom=6), outage())
    c = samya.compare(baseline, candidate)
    assert c.kind == "allocation-result"
    assert c.deltas == {"recovered": -9, "unmet": 9}
    assert not c.same_model and c.same_scenario and c.same_solver
    assert "recovered" in c.changed and "status" not in c.changed
    unknown = samya.allocate_capacity(guide_model(headroom=None), outage())
    assert samya.compare(baseline, unknown).deltas["recovered"] is None
    assert samya.Comparison.from_dict(c.to_dict()) == c


def test_round_trip_documents() -> None:
    model = samya.CapacityModel(
        model_id="m",
        unit="reads/min",
        routes=(
            samya.Route(
                "mirror",
                samya.Measurement(50, observed_at="2026-12-13T09:00:00Z"),
                35,
                ("index",),
            ),
        ),
        resources=(samya.Resource("index", samya.Measurement(None, note="probe down")),),
        window=samya.Window("2026-12-13T09:00:00Z", "2026-12-13T09:01:00Z"),
        sources=(samya.SourceRef("telemetry", "snapshot-42", note="sanitized"),),
    )
    assert samya.CapacityModel.from_dict(model.to_dict()) == model
    scenario = outage(eligibility_ref="GUIDE-17@r7", as_of="2026-12-13T09:02:00Z")
    assert samya.OutageScenario.from_dict(scenario.to_dict()) == scenario
    r = samya.allocate_capacity(model, scenario)
    assert samya.AllocationResult.from_dict(r.to_dict()) == r
    assert r.to_dict()["window"] == {"start": "2026-12-13T09:00:00Z", "end": "2026-12-13T09:01:00Z"}
    assert r.to_dict()["eligibility_ref"] == "GUIDE-17@r7"


def test_independent_consumer_imports_only_samya() -> None:
    """SAM-CAPACITY deliverable: an example consumer runs with samya and the standard library only."""
    proc = subprocess.run(
        [sys.executable, str(REPO / "examples" / "guide_mirror.py")],
        capture_output=True,
        text=True,
        check=True,
    )
    assert "recovered 6, unmet 24" in proc.stdout
    third_party = [
        line for line in proc.stdout.splitlines() if line.startswith("non-stdlib module:")
    ]
    assert third_party == []
