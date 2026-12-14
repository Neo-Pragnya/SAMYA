# Troubleshooting

Problems beginners meet, grouped by when they happen. Every SAMYA error in a code block is real output of
the SAMYA version these pages were generated with (`samya --version` on [page 2](02-first-run.md#step-2-check-that-it-works)).

## Installing

**`samya: command not found` after `pip install samya`.**
The folder where pip puts commands is not on your PATH. Run `python -m samya --version` instead; it is the same
program. If that works, add pip's script folder to your PATH, or use a virtual environment
([page 2](02-first-run.md#step-1-install)).

**pip says no matching distribution was found.**
Check `python --version`. SAMYA needs Python 3.11 or newer. With an older Python, pip finds no wheel to install.

**`ModuleNotFoundError: No module named 'samya'`.**
The `python` you run is not the one you installed into. Install with `python -m pip install samya`, using the
same `python` command you run your script with.

## Refused inputs

A refused input raises `samya.ValidationError` in Python, or exits with status 2 on the command line. Read the
`code` first, then the `path`.

**`validation.invalid_number`: a float where an integer belongs.**
Write `50`, not `50.0`. Capacities, loads and demands are whole numbers.

**`validation.units`: the demand and the model use different units.**
Convert the demand to the model's unit before you ask. SAMYA never converts.

**`validation.field` at `/scenario/eligibility`: an approval is missing.**
Give `True` or `False` for every fallback route.

These three come from [`examples/first_run_mistakes.py`](../../examples/first_run_mistakes.py):

<!-- include: examples/expected/first_run_mistakes.txt -->
```text
a float where an integer belongs
  code:    validation.invalid_number
  path:    /model/routes/0/capacity
  message: must be an integer that fits in 64 bits, found 50.0
demand in another unit
  code:    validation.units
  path:    /scenario/unit
  message: demand is in `reads/s` but the model is in `reads/min`; convert before allocating
eligibility left out
  code:    validation.field
  path:    /scenario/eligibility
  message: eligibility of fallback route `mirror` must be stated explicitly
```

**`validation.negative_quantity`, `validation.unknown_reference`.**
A negative capacity, or a fallback route that is not in the model. From
[`examples/errors.py`](../../examples/errors.py):

<!-- include: examples/expected/errors.txt -->
```text
negative capacity
  code:    validation.negative_quantity
  path:    /model/routes/0/capacity
  message: must be a nonnegative integer, found -50
units differ
  code:    validation.units
  path:    /scenario/unit
  message: demand is in `reads/min` but the model is in `reads/s`; convert before allocating
fallback route not in the model
  code:    validation.unknown_reference
  path:    /scenario/fallback_routes/0
  message: fallback route `mirror` is not in the model
```

**`validation.schema`: a document is in the wrong place.**
On the command line, the model file was given as the scenario:

<!-- include: examples/cli/swapped.cmd lines=2-2 -->
```bash
samya capacity --model mirror-model.json --scenario mirror-model.json
```

<!-- include: examples/cli/expected/swapped.txt -->
```text
{"error": {"code": "validation.schema", "message": "expected `samya.outage-scenario/1`, found `samya.capacity-model/1`", "path": "/scenario/schema"}}
```

**`unsupported.schema_version`: a document from a newer SAMYA.**
The `schema` field names a major version this release does not read. From 0.1.1 the name must be exactly `samya.<kind>/<major>`:
forms such as `samya.capacity-model/1.4` are `validation.schema`, not `unsupported.schema_version`. Upgrade SAMYA, or ask whoever wrote the
document for the version 1 form:

<!-- include: examples/cli/future.cmd lines=2-2 -->
```bash
samya capacity --model future-model.json --scenario outage.json
```

<!-- include: examples/cli/expected/future.txt -->
```text
{"error": {"code": "unsupported.schema_version", "message": "`samya.capacity-model/2` is not supported; this release reads major 1", "path": "/model/schema"}}
```

**`io`: a file could not be read.**
The path is wrong, or relative to a different folder than you think. The message names the file; `path` is empty:

<!-- include: examples/cli/missing_file.cmd lines=2-2 -->
```bash
samya capacity --model no-such-file.json --scenario outage.json
```

<!-- include: examples/cli/expected/missing_file.txt -->
```text
{"error": {"code": "io", "message": "cannot read 'no-such-file.json': No such file or directory", "path": ""}}
```

## Surprising answers

**The status is `unknown`, but I gave every number.**
Look at `missing_inputs`. A `None` can hide in a place you did not expect: a route's `used`, a resource's
`headroom`, or a concurrency resource's `occupancy_s`. A `Measurement` with value `None` counts too.

**`partial` with 0 recovered.**
Check `decided_by`. `ineligible` or `no_eligible_route` means you did not approve the fallback. `capacity_bound`
or `optimum` means a limit is 0; `limiting` names it.

**`recovered` is smaller than the sum of the routes' spare.**
A shared resource binds. Look for a `shared_resource` entry in `limiting`, and at its `incidences`: a route that
uses the resource more than once per unit fills it faster ([page 5](05-several-routes.md)).

**`resource_limited`.**
The multi-route search hit `max_search_nodes` before it could prove the best split. The allocation is valid.
Raise the budget if you need the proved best (a search that ran out after proving it reports `partial` or
`complete` with `decided_by: "proved_by_bounds"` instead) ([page 7](07-when-not-ok.md#3-the-search-ran-out-of-budget)). From 0.1.1 a logistics result can be
`resource_limited` too (`decided_by: "work_budget"`): the plan fields are `null` and `budget` shows the work done
against `max_flow_work`; raise it, or split the network ([page 7](07-when-not-ok.md#4-logistics-the-flow-work-budget-ran-out-from-011)).

**A logistics result is `partial` although the delivery got everything it asked for.**
`complete` means every unit of supply arrived on time. Supply left at the origins counts as unmet by the cutoff
([stock before a deadline](../applications/stock-before-deadline.md)).

**A trip arriving at the deadline was not used.**
Check the seconds. A noon deadline accepts 12:00:00 but not 12:00:01. Late arcs are listed in `excluded_late`
with `late_by_s` ([page 6](06-logistics.md)).

**My digests differ from the documentation.**
Check `samya --version`. The digests in these pages are for the version shown on [page 2](02-first-run.md#step-2-check-that-it-works); every release changes them because the
solver version is sealed. If the version matches, your inputs differ: compare `model_sha256` and
`scenario_sha256` to find which one.

## Still stuck

Search the [FAQ](faq.md) and the [glossary](glossary.md). The concept page for your solver lists every rule:
[capacity](../concepts/results-and-statuses.md), [several routes](../concepts/multi-route-allocation.md),
[logistics](../concepts/logistics.md).
