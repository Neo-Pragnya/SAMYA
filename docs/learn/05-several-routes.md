# 5. Several routes and shared resources

With one fallback, the answer is the smallest limit. With several fallbacks that draw on the same shared
resource, there is a real choice: sending a unit of demand to one route uses up headroom another route could
have used. This page shows how SAMYA makes that choice, how to read the extra fields a multi-route result
carries, and what happens when the shared headroom is unknown. It takes about twenty minutes.

## The case

Route A is lost and 30 reads/min need a new home. Two mirrors, B and C, have 10 reads/min spare each. Both read
from one shared index, which has 12 calls/min left. A read on B makes one index call; a read on C makes two,
because C misses a cache. The picture is the real answer:

![Thirty reads/min leave lost route A. Mirror B takes 10 and mirror C takes 1. The shared index is full at 12 of 12 calls/min (10 calls from B, 2 from C) and binds. C still has 9 reads/min of its own spare. 19 reads/min are unmet. Status partial, decided by optimum.](../assets/figures/multi-route.svg)

Why not 10 on each mirror? Ten reads on C would need 20 index calls, and only 12 are left. A read on B uses one
index call and a read on C uses two, so the 12 calls buy the most reads when B is filled first: 10 reads on B use
10 calls, and the last 2 calls buy 1 read on C. That is 11 reads in all, and no other split recovers more. C keeps
9 reads/min of its own spare that it cannot use, because the index is full.

## The code

Each route lists what it uses with `uses=`: `samya.Use("index", amount=2)` means one read on C makes two index
calls. [`examples/several_routes.py`](../../examples/several_routes.py):

<!-- include: examples/several_routes.py -->
```python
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
```

<!-- include: examples/expected/several_routes.txt -->
```text
status: partial (optimum)
recovered 11, unmet 19
  route B: spare 10, takes 10
  route C: spare 10, takes 1
  constraint demand 'demand': used 11 of 30 reads/min (slack 19)
  constraint route_capacity 'B': used 10 of 10 reads/min (binding)
  constraint route_capacity 'C': used 1 of 10 reads/min (slack 9)
  constraint shared_resource 'index': used 12 of 12 index-calls/min (binding)
status: unknown (missing_measurement)
  missing: resources/index/headroom (unknown)
  recovered is at least 0, at most 20
```

## The extra fields of a multi-route result

| Field | What it holds |
|---|---|
| `routes` | One `RouteReport` per fallback: `spare` (capacity minus used), `recovered`, `eligible`, and `excluded_by` when a route was not used for a reason. |
| `constraints` | Every constraint with `used`, `capacity`, `slack` and `binding`. A constraint with slack 0 binds. The `demand` constraint's slack is the unmet demand. |
| `bounds` | `recovered_at_least` and `recovered_at_most`. Equal when the answer is exact. |
| `search` | `nodes`, `budget` and `exhausted`: how much searching it took. |
| `cost_total`, `cost_unit` | The total cost of the allocation, when routes declare a `cost`. |

In the run above the index constraint shows `used 12 of 12 index-calls/min (binding)`, and route C shows
`slack 9`. Each shared-resource constraint also lists its `incidences`: which routes use it and how much per unit.

## How SAMYA chooses

The multi-route solver looks for an integer split that, in this order:

1. recovers as much demand as possible;
2. then costs as little as possible, when routes declare a `cost` per unit;
3. then fills routes in the order you listed them in `fallback_routes`.

The third rule only breaks ties between splits that are equally good on the first two, so the answer is the same
on every run. The search is exact: `decided_by: optimum` means no other split recovers more. It counts the nodes
it explores, and stops at `max_search_nodes` (default 1,000,000) with status `resource_limited` if it runs out;
[page 7](07-when-not-ok.md) shows that case.

## When the shared headroom is unknown

The second half of the script sets the index headroom to `None`. With an unknown limit, SAMYA solves twice: once
as if the headroom were 0 (the worst case) and once as if it were unlimited (the best case). Here the worst case
recovers 0 and the best case recovers 20, the two mirrors' own spare. The two differ, so the status is `unknown`,
`recovered` is `None`, and `bounds` holds the range: at least 0, at most 20.

When the two cases agree, the unknown input cannot change the answer. Then the result is known, and the input is
listed in `unresolved_inputs` instead of `missing_inputs`. One exception: if the worst case leaves demand unmet,
the result stays `unknown` even when the best case agrees, because SAMYA never reports a shortfall that rests on
an unmeasured number.

## Where this applies

The same shape appears whenever several paths share one limit:

- API gateways in several regions behind one provider rate limit: [shared rate limit](../applications/shared-rate-limit.md).
- Worker pools sharing a database connection pool, where the limit is concurrency, not rate:
  [worker fleet](../applications/worker-fleet.md).

The [multi-route concept page](../concepts/multi-route-allocation.md) has the full rules, including deadlines,
latency and costs.

## What you learned

- `uses=(samya.Use(resource, amount=n),)` says how much of a shared resource one unit of demand uses on a route.
- SAMYA recovers as much as possible, then minimises cost, then follows your route order.
- `routes`, `constraints`, `bounds` and `search` show how the answer was reached.
- An unknown shared headroom gives a range in `bounds` unless the answer does not depend on it.

## Next

[6. Moving things over time](06-logistics.md): the logistics solver, where every trip has a departure, an arrival
and a deadline.
