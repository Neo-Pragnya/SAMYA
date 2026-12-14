"""Several fallback routes behind one shared index.

Route A is lost and 30 reads/min need a new home. Mirrors B and C each have 10 reads/min spare. Both use a shared
index that has 12 calls/min to spare; a read on B makes one index call, a read on C makes two (it misses a
cache). The numbers are synthetic. This is the run behind docs/assets/figures/multi-route.svg.

    python several_routes.py
"""

import samya


def mirrors(index_headroom: int | None) -> samya.CapacityModel:
    return samya.CapacityModel(
        model_id="mirrors",
        unit="reads/min",
        routes=(
            samya.Route(id="B", capacity=10, used=0, uses=(samya.Use("index", amount=1),)),
            samya.Route(id="C", capacity=10, used=0, uses=(samya.Use("index", amount=2),)),
        ),
        resources=(samya.Resource(id="index", headroom=index_headroom, unit="index-calls/min"),),
    )


outage = samya.OutageScenario(
    scenario_id="a-lost",
    lost_route="A",
    demand=30,
    unit="reads/min",
    fallback_routes=("B", "C"),  # the order breaks ties between equally good answers
    eligibility={"B": True, "C": True},
)

result = samya.allocate_capacity(mirrors(12), outage)
print(f"status: {result.status.value} ({result.decided_by})")
print(f"recovered {result.recovered}, unmet {result.unmet}")
for report in result.routes:
    print(f"  route {report.route}: spare {report.spare}, takes {report.recovered}")
for c in result.constraints:
    flag = "binding" if c.binding else f"slack {c.slack}"
    print(f"  constraint {c.kind} {c.id!r}: used {c.used} of {c.capacity} {c.unit} ({flag})")

# The index headroom was not measured: the answer becomes a range.
unknown = samya.allocate_capacity(mirrors(None), outage)
print(f"status: {unknown.status.value} ({unknown.decided_by})")
for missing in unknown.missing_inputs:
    print(f"  missing: {missing.input} ({missing.reason})")
if unknown.bounds is None:
    raise SystemExit("an unknown answer carries bounds")
print(
    f"  recovered is at least {unknown.bounds.recovered_at_least}, at most {unknown.bounds.recovered_at_most}"
)
