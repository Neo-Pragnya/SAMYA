# 10. From a script or a service

The earlier pages asked one question at a time. Real use looks different: a nightly job that checks a thousand
services, or a web handler that answers a request in milliseconds. This page covers the three things that change
when SAMYA runs inside a program: asking many questions at once, turning statuses and errors into actions, and
keeping results. It takes about twenty minutes.

## Many questions in one call

`samya.allocate_capacity_many` answers many independent single-route questions in one call. You pass
**columns**, one list per field, with one entry per row. [`examples/batch.py`](../../examples/batch.py):

<!-- include: examples/batch.py -->
```python
"""Many single-route capacity questions in one call, given as columns.

Four rows, one per service that lost its primary route. Row 2's current load was not measured (None) and row 3's
fallback is not approved. The numbers are synthetic.

    python batch.py
"""

import samya

batch = samya.allocate_capacity_many(
    demand=[30, 10, 30, 30],
    capacity=[50, 50, 50, 50],
    used=[35, 35, None, 35],
    eligible=[True, True, True, False],
)

print("rows:", len(batch))
for i in range(len(batch)):
    print(f"row {i}: {batch.row(i)}")
print("counts:", {status.value: n for status, n in batch.counts().items() if n})

# Every row is sealed by default. Any row can be opened as a full result.
first = batch.result(0)
print("row 0 limited by:", [(c.kind, c.available) for c in first.limiting])
print("row 0 result_sha256:", first.result_sha256)

# One bad value refuses the whole call and names the row.
try:
    samya.allocate_capacity_many(
        demand=[30, -1], capacity=[50, 50], used=[35, 35], eligible=[True, True]
    )
except samya.ValidationError as error:
    print("refused:", error.code, "at", error.path)
```

<!-- include: examples/expected/batch.txt -->
```text
rows: 4
row 0: {'status': 'partial', 'recovered': 15, 'unmet': 15}
row 1: {'status': 'complete', 'recovered': 10, 'unmet': 0}
row 2: {'status': 'unknown', 'recovered': None, 'unmet': None}
row 3: {'status': 'partial', 'recovered': 0, 'unmet': 30}
counts: {'complete': 1, 'partial': 2, 'unknown': 1}
row 0 limited by: [('route_capacity', 15)]
row 0 result_sha256: 78a0be03e29d002ff71495c5429190b5d0920329e7687e47f677e1dffda6bdf3
refused: validation.negative_quantity at /columns/demand/1
```

- Row 0 is the guide mirror: `partial`, 15 and 15.
- Row 2's load is `None`, so it is `unknown`; `recovered_at(2)` and `unmet_at(2)` return `None` (the packed
  columns hold -1 for unknown).
- Row 3's fallback is not approved: `partial`, 0 recovered.
- `batch.result(i)` opens one row as a full `AllocationResult`, sealed exactly as `allocate_capacity` would seal
  it.
- One bad value anywhere refuses the whole call, and the path names the column and the row:
  `/columns/demand/1`.

Columns may be Python lists or packed arrays (`array('q')`, or bytes). Results are read through `memoryview`s,
so a million rows do not become a million Python objects. Sealing every row costs memory: the
[resource-use page](../concepts/resource-use.md) measured 3.7 GB peak for 10^6 sealed rows with 0.1.0 (1.27 GB
from 0.1.1) and about 140 MB with `seal=False`. Pass `seal=False` when you only need the numbers; `batch.result(i)` still seals that row on demand.

### How long it takes

From the committed benchmark ([`benchmarks/discrete-results.md`](../../benchmarks/discrete-results.md), Apple M3
Ultra, Python 3.12, 100,000 problems, microseconds per problem). The pure-Python loop computes only status,
recovered and unmet; SAMYA's single call also builds every assumption, constraint and digest, which is why it is
far slower per problem:

| Implementation | µs per problem | Against the Python loop |
|---|---:|---:|
| pure-Python loop (three fields only) | 0.417 | 1.00x |
| `allocate_capacity`, one call per problem | 37.940 | 0.01x (slower) |
| `allocate_capacity_many`, lists, unsealed | 0.098 | 4.25x |
| `allocate_capacity_many`, packed arrays, unsealed | 0.039 | 10.67x |
| `allocate_capacity_many`, lists, sealed | 1.642 | 0.25x (slower) |
| `allocate_capacity_many`, packed arrays, sealed | 1.677 | 0.25x (slower) |

So: for many rows where you need only the numbers, use the batch with packed arrays and `seal=False`. Seal the
rows you keep.

## A service handler

A service turns each status into an action and each refused input into an error reply.
[`examples/service.py`](../../examples/service.py) is the core of such a handler. It reads a JSON request,
answers it, and returns a JSON reply; a web framework or a queue worker would call `handle`:

<!-- include: examples/service.py -->
```python
"""SAMYA inside a service: one function takes a JSON request and returns a JSON reply.

The function is what a web handler or a queue worker would call. It never guesses: each status maps to one action,
and a refused input becomes an error reply with the error's code and path. Three requests are sent below, with
synthetic numbers; no network is used.

    python service.py
"""

import json

import samya

ACTION = {
    "complete": "move all of it",
    "partial": "move what fits, shed or queue the rest",
    "unknown": "measure the missing inputs, then ask again",
    "resource_limited": "use the allocation found, or raise max_search_nodes",
}


def handle(request_text: str) -> str:
    """Answer one {"model": ..., "scenario": ...} request."""
    try:
        request = json.loads(request_text)
        model = samya.CapacityModel.from_dict(request["model"])
        scenario = samya.OutageScenario.from_dict(request["scenario"])
        result = samya.allocate_capacity(model, scenario)
    except samya.SamyaError as error:
        return json.dumps({"ok": False, "code": error.code, "path": error.path})
    reply = {
        "ok": True,
        "status": result.status.value,
        "recovered": result.recovered,
        "unmet": result.unmet,
        "action": ACTION[result.status.value],
        "result_sha256": result.result_sha256,  # store this with the decision
    }
    return json.dumps(reply)


def request(used: object, capacity: object = 50) -> str:
    return json.dumps(
        {
            "model": {
                "model_id": "guide-mirror",
                "unit": "reads/min",
                "routes": [{"id": "mirror", "capacity": capacity, "used": used}],
            },
            "scenario": {
                "scenario_id": "primary-lost",
                "lost_route": "primary",
                "demand": 30,
                "unit": "reads/min",
                "fallback_routes": ["mirror"],
                "eligibility": {"mirror": True},
            },
        }
    )


print(handle(request(used=35)))
print(handle(request(used=None)))
print(handle(request(used=35, capacity=-50)))
```

<!-- include: examples/expected/service.txt -->
```text
{"ok": true, "status": "partial", "recovered": 15, "unmet": 15, "action": "move what fits, shed or queue the rest", "result_sha256": "5568ea7294032fd79accf37e1a71e45c00b40ac6f7f2e6f5233843997dd324bc"}
{"ok": true, "status": "unknown", "recovered": null, "unmet": null, "action": "measure the missing inputs, then ask again", "result_sha256": "1103796c346b0a1d9a89fbf76047425c36aef5f6ccb73de6471280fc6140f6ec"}
{"ok": false, "code": "validation.negative_quantity", "path": "/model/routes/0/capacity"}
```

Three things to copy from it:

- **Map every status to an action.** The `ACTION` table follows [page 7](07-when-not-ok.md#what-your-code-should-do-with-each-status).
  A new status in a future version would raise `KeyError` here instead of passing silently.
- **Catch `samya.SamyaError`, not `Exception`.** Refused inputs are expected and carry a `code` and a `path`
  your client can show. Any other exception is a bug and should reach your error tracking.
- **Return the seal.** `result_sha256` lets anyone later check that the stored decision is the one SAMYA made
  ([page 8](08-checking-a-seal.md)).

The first reply has the same `result_sha256` as the Python example on page 2: building the model from a JSON
dictionary with `from_dict` gives the same inputs, so it gives the same sealed result.

## Running SAMYA in a program

- **The core runs outside the GIL.** `allocate_capacity` crosses into the Rust core once per call and releases
  Python's global interpreter lock while the core works, so several Python threads can solve at once.
- **Threads inside the core.** A few steps (the batch pass, writing long results) use a worker pool of
  `min(cores, 8)` threads. Set `SAMYA_THREADS=1` to make every solve serial. Results never depend on the number
  of threads.
- **Same inputs, same bytes.** A result depends only on the inputs and the SAMYA version. You can cache results
  by `input_sha256`, and you can test your code against stored results.
- **Store the JSON.** `result.to_json()` gives text you can store; `samya.AllocationResult.from_dict(json.loads(text))`
  reads it back, and `samya.compare` checks the seal.
- **The version is in the result.** `result.solver.version` is part of what is sealed, so upgrading SAMYA changes
  every `result_sha256` even when the numbers stay the same. Compare numbers across versions, not digests.
- **Set your own limits for untrusted input.** SAMYA validates every input and caps a few sizes. From 0.1.1 the
  solvers whose work can grow faster than their input have work budgets (a spent budget gives
  `resource_limited`), but the budgets bound work per request, not the size of the request. The [resource-use page](../concepts/resource-use.md) lists what is
  capped and what is not.

## Where this applies

Three worked examples with checked scripts:

- [API gateways that share a rate limit](../applications/shared-rate-limit.md)
- [Worker pools that share a connection pool](../applications/worker-fleet.md)
- [Getting stock to a store before it opens](../applications/stock-before-deadline.md)

## What you learned

- `allocate_capacity_many` answers many single-route questions from columns; one bad value refuses the call.
- A service maps each status to an action, catches `SamyaError`, and keeps the seal.
- Results depend only on inputs and version, so they can be cached, stored and compared.

## Next

[11. Where to go next](11-where-next.md).
