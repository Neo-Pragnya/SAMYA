"""Where this applies: worker pools that share a database connection limit.

A job system runs three worker pools. The central pool goes down, and its 90 jobs/min must move to east and west.
East has 50 jobs/min spare, west 30. Every job holds one database connection while it runs: 3 seconds on east, 6
seconds on west (west is further from the database). Only 4 connections are free. The numbers are synthetic.

A connection limit is a concurrency resource: its headroom is in slots, and each use says how many seconds a job
holds a slot (occupancy_s). 4 slots over a minute give 4 x 60 = 240 slot-seconds.

    python worker_fleet.py
"""

import samya

model = samya.CapacityModel(
    model_id="worker-fleet",
    unit="jobs/min",
    routes=(
        samya.Route(
            id="east", capacity=120, used=70, uses=(samya.Use("db", amount=1, occupancy_s=3),)
        ),
        samya.Route(
            id="west", capacity=80, used=50, uses=(samya.Use("db", amount=1, occupancy_s=6),)
        ),
    ),
    resources=(samya.Resource(id="db", headroom=4, unit="connections", kind="concurrency"),),
)
outage = samya.OutageScenario(
    scenario_id="central-down",
    lost_route="central",
    demand=90,
    unit="jobs/min",
    fallback_routes=("east", "west"),
    eligibility={"east": True, "west": True},
)

result = samya.allocate_capacity(model, outage)
print(f"status: {result.status.value} ({result.decided_by})")
print(f"recovered {result.recovered}, unmet {result.unmet} {result.unit}")
for report in result.routes:
    print(f"  {report.route}: spare {report.spare}, takes {report.recovered}")
for c in result.constraints:
    if c.kind == "shared_resource":
        print(f"  {c.id}: {c.used} of {c.capacity} {c.unit} used, binding {c.binding}")
        for inc in c.incidences:
            print(
                f"    a job on {inc.route} holds {inc.occupancy_s} s, so it uses {inc.coefficient} slot-seconds"
            )
assumption = [a for a in result.assumptions if a.startswith("concurrency")]
print("assumes:", assumption[0])

# If nobody knows how long a job on west holds its connection, say so with None.
unknown = samya.CapacityModel(
    model_id="worker-fleet",
    unit="jobs/min",
    routes=(
        model.routes[0],
        samya.Route(
            id="west", capacity=80, used=50, uses=(samya.Use("db", amount=1, occupancy_s=None),)
        ),
    ),
    resources=model.resources,
)
r = samya.allocate_capacity(unknown, outage)
if r.bounds is None:
    raise SystemExit("an unknown answer carries bounds")
print(f"occupancy unknown: {r.status.value}, missing {[m.input for m in r.missing_inputs]}")
print(f"  recovered between {r.bounds.recovered_at_least} and {r.bounds.recovered_at_most}")
