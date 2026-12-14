# Where this applies: worker pools that share a connection limit

A job system runs several worker pools, and every job holds a database connection while it runs. When a pool
goes down, its jobs can move to the others, but the database still accepts only so many connections at once.
That limit is about **how many at the same time**, not how many per minute, so SAMYA models it as a
**concurrency resource**. The numbers are synthetic; the script and its output are checked.

## The situation

The central pool goes down, and its 90 jobs/min must move to east and west.

- East can run 120 jobs/min and runs 70: **50 spare**.
- West can run 80 and runs 50: **30 spare**.
- Every job holds one database connection while it runs: **3 seconds** on east, **6 seconds** on west (west is
  further from the database).
- Only **4 connections** are free.

## Slots and seconds

A rate limit counts uses per minute. A connection limit counts uses at the same time. To compare them, SAMYA
counts **slot-seconds**: 4 free connections over one minute give 4 × 60 = 240 slot-seconds per minute. A job on
east uses 3 of them, a job on west 6.

| Real thing | SAMYA input |
|---|---|
| a worker pool | a `Route` with `capacity` and `used` in jobs/min |
| free database connections | `Resource(id="db", headroom=4, unit="connections", kind="concurrency")` |
| one connection per job, held for 3 s | `uses=(samya.Use("db", amount=1, occupancy_s=3),)` |

[`examples/applications/worker_fleet.py`](../../examples/applications/worker_fleet.py):

<!-- include: examples/applications/worker_fleet.py -->
```python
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
```

<!-- include: examples/applications/expected/worker_fleet.txt -->
```text
status: partial (optimum)
recovered 65, unmet 25 jobs/min
  east: spare 50, takes 50
  west: spare 30, takes 15
  db: 240 of 240 connections*s per min used, binding True
    a job on east holds 3 s, so it uses 3 slot-seconds
    a job on west holds 6 s, so it uses 6 slot-seconds
assumes: concurrency resource `db`: a request holds `amount` slots for occupancy_s seconds with no stalls; capacity is slots times the unit period
occupancy unknown: unknown, missing ['routes/west/uses/db/occupancy_s']
  recovered between 50 and 80
```

## Reading the answer

- **65 of 90 jobs/min are recovered; 25 are unmet.**
- **East takes all 50 it has spare.** Its jobs hold a connection for half as long, so they get more work out of
  the same connections: 50 × 3 = 150 slot-seconds.
- **West takes 15.** That uses the remaining 90 slot-seconds (15 × 6). West still has 15 jobs/min of spare it
  cannot use: the connections are full.
- **The `db` constraint is binding**: 240 of 240 slot-seconds per minute. Its unit is shown as
  `connections*s per min`.
- **The assumption matters**: a job holds its slot for `occupancy_s` with no stalls. If jobs queue for a
  connection, real occupancy is longer than the measured run time.

## When the hold time is unknown

The second half of the script sets west's `occupancy_s` to `None`. West's jobs could then use anywhere from no
slot-seconds to unlimited ones. The status is `unknown`, `missing_inputs` names
`routes/west/uses/db/occupancy_s`, and `bounds` says the answer lies between 50 (east alone) and 80 (both pools'
spare). Measure the hold time to get one number.

## Units are checked

A concurrency resource without `occupancy_s` is refused with `validation.units`: a count of slots is not a rate,
and SAMYA will not guess how long each use lasts. Giving `occupancy_s` for a rate resource is refused for the same
reason.

## Related

- [5. Several routes and shared resources](../learn/05-several-routes.md).
- [Multi-route allocation](../concepts/multi-route-allocation.md): the table of resource kinds and their units.
