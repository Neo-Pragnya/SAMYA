# Where this applies: API gateways that share one rate limit

A service runs in several regions, and every region calls the same outside provider under one contract limit.
When a region fails, its traffic can move to the others, but the provider limit does not grow. This page models
that case with SAMYA's multi-route allocation. The numbers are synthetic; the script and its output are checked.

## The situation

A payments service runs a gateway in three regions: east, west and south. East fails, and its 300 requests/min
must move.

- West can serve 400 requests/min and serves 250: **150 spare**.
- South can serve 300 and serves 120: **180 spare**.
- Every request, wherever it runs, makes one call to the same card-network provider. The provider has **240
  calls/min** left under the service's contract.
- A request served in west costs 3 cents of transit; in south, 1 cent.

Adding the two regions' spare gives 330, more than the 300 needed. The provider limit says otherwise.

## The model

| Real thing | SAMYA input |
|---|---|
| a region's gateway | a `Route` with `capacity` and `used` |
| the provider's contract limit | a `Resource` with `headroom=240`, unit `calls/min` |
| one provider call per request | `uses=(samya.Use("provider"),)` on each route |
| transit cost | `cost` on each route, and `cost_unit` on the model |
| the failed region's traffic | the scenario's `demand=300`, `lost_route="east"` |

[`examples/applications/shared_rate_limit.py`](../../examples/applications/shared_rate_limit.py):

<!-- include: examples/applications/shared_rate_limit.py -->
```python
"""Where this applies: API gateways that share one upstream rate limit.

A payments service runs a gateway in three regions. The east gateway fails, and its 300 requests/min must move to
west and south. West has 150 requests/min spare, south 180. Every request, wherever it runs, makes one call to the
same card-network provider, and the provider has only 240 calls/min left under the service's contract. A request
served in west costs 3 (cents of transit), in south 1. The numbers are synthetic.

    python shared_rate_limit.py
"""

import samya

model = samya.CapacityModel(
    model_id="payment-gateways",
    unit="requests/min",
    cost_unit="cents",
    routes=(
        samya.Route(id="west", capacity=400, used=250, cost=3, uses=(samya.Use("provider"),)),
        samya.Route(id="south", capacity=300, used=120, cost=1, uses=(samya.Use("provider"),)),
    ),
    resources=(samya.Resource(id="provider", headroom=240, unit="calls/min"),),
)
outage = samya.OutageScenario(
    scenario_id="east-down",
    lost_route="east",
    demand=300,
    unit="requests/min",
    fallback_routes=("west", "south"),
    eligibility={"west": True, "south": True},
)

result = samya.allocate_capacity(model, outage)
print(f"status: {result.status.value} ({result.decided_by})")
print(f"recovered {result.recovered}, unmet {result.unmet} {result.unit}")
for report in result.routes:
    print(
        f"  {report.route}: spare {report.spare}, takes {report.recovered}, cost {report.cost_per_unit} each"
    )
print(f"cost: {result.cost_total} {result.cost_unit}")
for limit in result.limiting:
    print(f"limited by: {limit.kind} {limit.id!r}, {limit.available} available")

# What would raising the provider limit buy? Ask again with 330 calls/min left.
raised = samya.CapacityModel(
    model_id="payment-gateways",
    unit="requests/min",
    cost_unit="cents",
    routes=model.routes,
    resources=(samya.Resource(id="provider", headroom=330, unit="calls/min"),),
)
again = samya.allocate_capacity(raised, outage)
print(f"with 330 calls/min: {again.status.value}, recovered {again.recovered}, unmet {again.unmet}")
print("changed:", samya.compare(result, again).changed)
```

<!-- include: examples/applications/expected/shared_rate_limit.txt -->
```text
status: partial (optimum)
recovered 240, unmet 60 requests/min
  west: spare 150, takes 60, cost 3 each
  south: spare 180, takes 180, cost 1 each
cost: 360 cents
limited by: route_capacity 'south', 180 available
limited by: shared_resource 'provider', 240 available
with 330 calls/min: complete, recovered 300, unmet 0
changed: ('status', 'recovered', 'unmet', 'limiting')
```

## Reading the answer

- **240 of 300 requests/min are recovered; 60 are unmet.** The provider limit binds: it is in `limiting` with
  240 available.
- **South takes all 180 it has, west takes 60.** Any split that recovers 240 is equally good on the first rule,
  so the second rule, lowest cost, decides: south costs 1 cent, west 3. Total cost 180 × 1 + 60 × 3 = 360 cents.
- **South's own capacity is also in `limiting`**: it is full. West still has 90 requests/min of spare it cannot
  use.
- **With 330 calls/min left**, everything fits: `complete`, 300 recovered. `samya.compare` lists what changed
  between the two answers.

## What to do with it

The 60 unmet requests/min have to be shed, queued or served some other way, and the answer says the provider
contract, not the regions, is the reason. That tells you which conversation to have: raising the provider limit
by 90 calls/min would make this outage fully recoverable; adding regional capacity would not help at all.

## Questions to ask before you trust it

- **Is the provider limit really shared?** If each region has its own contract, model one resource per region.
- **Does every request make exactly one provider call?** Retries count. If a request makes 1.2 calls on average,
  pick a unit where that is a whole number, or use `amount=2` for the worst case.
- **Are the `used` numbers current?** If one is unknown, use `None`; the answer becomes a range.

## Related

- [5. Several routes and shared resources](../learn/05-several-routes.md) explains the rules.
- [Multi-route allocation](../concepts/multi-route-allocation.md) has the full objective and the search.
