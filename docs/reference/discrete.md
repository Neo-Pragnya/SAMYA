# Discrete solvers: reference

The functions, types, statuses, schemas and commands of the discrete solvers. Every result is sealed: it carries
`input_sha256` and its own `result_sha256` over canonical JSON (sorted keys, compact separators, ASCII
escapes). All numbers are exact: integers, or decimal strings where noted.

## Functions

```python
samya.allocate_capacity(model: CapacityModel, scenario: OutageScenario) -> AllocationResult
samya.allocate_capacity_many(
    demand, capacity, used, eligible, shared_headroom=None, shared_modeled=None, *,
    unit="reads/min", model_id="capacity-batch", scenario_prefix="row-", seal=True,
) -> CapacityBatch
samya.solve_logistics(model: LogisticsModel, scenario: ShipmentScenario) -> LogisticsResult
samya.component_counts(graph: DistanceGraph, query: ThresholdQuery) -> ComponentResult
samya.component_counts_columns(a, b, distance, vertices, query, *, distance_scale=0, graph_id="graph",
    distance_unit="dimensionless") -> ComponentResult
samya.evaluate_benchmark(manifest: BenchmarkManifest, observations: BenchmarkObservations) -> BenchmarkReport
```

The JSON operations behind them, through `samya._native.execute`, are
`allocate_capacity`, `allocate_capacity_many`, `solve_logistics`, `component_counts` and
`evaluate_benchmark`. `samya._native.execute_parts` returns the same envelope as `execute`, except that sealed results
are written once as canonical text (and a fracture result's `rounds` come back detached).

## Capacity: new inputs

| Type | Fields added for multi-route allocation |
|---|---|
| `Route` | `uses: tuple[Use, ...] = ()`, `cost: int \| None`, `latency_ms: tuple[LatencyComponent, ...] \| None` |
| `Use` | `resource: str`, `amount: int = 1`, `occupancy_s: int \| None \| ABSENT = ABSENT` (`None` = unknown) |
| `Resource` | `unit: str \| None`, `kind: "rate" \| "concurrency" = "rate"` |
| `LatencyComponent` | `component: str`, `value: int` (ms), `kind: "upper_bound" \| "mean" \| "distribution"` |
| `CapacityModel` | `cost_unit: str \| None` |
| `OutageScenario` | `deadline_ms: int \| None`, `max_search_nodes: int \| None` (default 1,000,000; ≥ 1) |

Several entries in `fallback_routes` are allowed. Each needs an explicit entry in `eligibility`, and
`lost_route` may not be a fallback.

## Capacity: new result fields

`AllocationResult` gains optional `unresolved_inputs`, `constraints: tuple[Constraint, ...]`,
`routes: tuple[RouteReport, ...]`, `bounds: Bounds`, `search: SearchStats`, `cost_total` and `cost_unit`. On the
single-route path the three tuples are empty (`()`) and `bounds`, `search`, `cost_total` and `cost_unit` are
`None`; the JSON result has none of these keys.

- `Constraint(kind, id, unit, capacity, used, slack, binding, incidences)`. `kind` is `demand`,
  `route_capacity` or `shared_resource`.
- `Incidence(route, amount, coefficient, active, occupancy_s)`.
- `RouteReport(route, eligible, timeliness, excluded_by, spare, recovered, latency_upper_ms, cost_per_unit)`.
  `timeliness` is `not_assessed`, `guaranteed`, `exceeds_deadline`, `not_bounded` or `unknown`.
- `Bounds(recovered_at_least, recovered_at_most)`, and `SearchStats(nodes, budget, exhausted)`.

The solver name is `samya.capacity.multi-route`, and `decided_by` is one of `zero_demand`, `no_eligible_route`,
`missing_measurement`, `budget_exhausted`, `optimum` or `proved_by_bounds` (the budget ran out after the search
reached an allocation its bounds prove optimal; since 0.1.1).

## Statuses

| Status | Produced by | Meaning |
|---|---|---|
| `complete` | all | everything recovered (capacity), or every unit of supply delivered on time (logistics) |
| `partial` | all | a known part; the rest is unmet, and `limiting` says why |
| `unknown` | capacity, logistics | the answer depends on a missing input; `bounds` brackets it (multi-route capacity and logistics; a single-route result has no `bounds`) |
| `resource_limited` | capacity (multi-route), logistics | the search or flow work budget ran out before optimality was proved; `bounds` brackets the answer |

`infeasible` and `underdetermined` are not produced. See
[multi-route allocation](../concepts/multi-route-allocation.md#statuses) for the reasons.

## `allocate_capacity_many`

[`examples/batch.py`](../../examples/batch.py) runs four rows (one unknown, one not approved) and a refused
call; [learn 10](../learn/10-scripts-and-services.md) explains it and lists the measured cost per row:

<!-- include: examples/expected/batch.txt -->
```text
rows: 4
row 0: {'status': 'partial', 'recovered': 15, 'unmet': 15}
row 1: {'status': 'complete', 'recovered': 10, 'unmet': 0}
row 2: {'status': 'unknown', 'recovered': None, 'unmet': None}
row 3: {'status': 'partial', 'recovered': 0, 'unmet': 30}
counts: {'complete': 1, 'partial': 2, 'unknown': 1}
row 0 limited by: [('route_capacity', 15)]
row 0 result_sha256: be4d1f7feff40fadb36b4857000bc409923fcf7905f72889423b1f2cdd1073ad
refused: validation.negative_quantity at /columns/demand/1
```

Columns hold one value per row. Integer columns are Python lists of `int | None`, or packed little-endian
int64 (`array('q')`, `bytes`, `bytearray`, `memoryview`) where `-1` (`samya.batch.NULL`) means unknown.
Boolean columns are lists of `bool`, or bytes of 0/1. `demand` is never unknown. `shared_modeled` says per row
whether the shared resource exists (default: every row, when `shared_headroom` is given). Invalid input raises
`ValidationError` naming the first bad row, for example `/columns/demand/1`. Floats, bools in integer columns,
negative numbers and values above 2^63 are all refused.

`CapacityBatch`:

- `status_codes`, `recovered` and `unmet` are `memoryview` columns (`recovered` and `unmet` use `NULL` for
  unknown); `STATUS` maps codes to `AllocationStatus`;
- `status(i)`, `recovered_at(i)`, `unmet_at(i)`, `row(i)` (the conformance projection) and `counts()`;
- `documents(i)` gives the `(CapacityModel, OutageScenario)` the row stands for;
- `sealed_json(i)` gives the row's canonical sealed result, byte-identical to `allocate_capacity(*documents(i))`,
  and `result(i)` gives it as an `AllocationResult`. Both work on an unsealed batch too (they seal on request);
- `sealed` is true when the batch was sealed in bulk.

Sealing in bulk costs memory: 10^6 rows hold about 1.1 GB of sealed text and peak at 1.27 GB of process memory
(3.73 GB before 0.1.1, measured with `/usr/bin/time -l`); `seal=False` peaks at 143 MB and seals a row only when
`sealed_json(i)` or `result(i)` asks for it.

Schema of the JSON operation's result: `samya.allocation-batch/1`, with `count`, `status`, `recovered`,
`unmet`, `status_codes`, `null`, `unit`, `model_id`, `scenario_prefix`, `sealed`, `solver`, and `results` when
sealed.

## Logistics

Inputs: `LogisticsModel(model_id, quantity_unit, cost_unit, facilities, arcs, vertex_capacities=())`,
`Facility(id, storage=ABSENT)`, `Arc(id, source, depart, target, arrive, capacity, cost=0, kind="transport")`
(JSON keys `from` and `to`), `VertexCapacity(facility, at, capacity)`,
`ShipmentScenario(scenario_id, quantity_unit, supply, deliveries, tie_order=None, as_of=None, model_sha256=None, schema=..., max_flow_work=None)`,
`Supply(id, facility, at, quantity)` and `Delivery(id, facility, deadline, quantity=None)`. Times are UTC
`YYYY-MM-DDTHH:MM:SSZ`. Capacities are integers, or `None` for unknown.

`LogisticsResult(status, on_time, unmet_by_cutoff, supply, cost_total, cost_unit, flows, conservation, limiting,
excluded_late, missing_inputs, unresolved_inputs, solver, input_sha256, result_sha256)`.

Schemas: `samya.logistics-model/1`, `samya.shipment-scenario/1` and `samya.logistics-result/1`. The solver is
`samya.logistics.successive-shortest-paths`.

`flows` and `conservation` are typed (`ArcFlow`, `Conservation`); `limiting` and `excluded_late` entries are
mappings (`kind`, `id`, `capacity`; `arc`, `arrives`, `deadline`, `delivery`, `late_by_s`). `decided_by`,
`bounds`, `deliveries`, `holdovers`, `network` and `tie_rule` have no attribute: read them from
`result.to_dict()`. Worked examples:
[`examples/logistics_flight.py`](../../examples/logistics_flight.py) and
[`examples/applications/stock_before_deadline.py`](../../examples/applications/stock_before_deadline.py).

## Component counts

Inputs: `DistanceGraph(graph_id, vertices, edges, distance_unit="dimensionless")`,
`Edge(a, b, distance, id=None, stiffness=None, strength=None)` and
`ThresholdQuery(thresholds, comparison="inclusive", partitions=True, query_id=None)`. Distances and thresholds
are `int`, `Decimal` or decimal strings; floats are refused.

`ComponentResult(status, comparison, thresholds, levels, persistence, essential, topology_sha256, ...)`.
`counts()` gives the counts in query order.

Schemas: `samya.distance-graph/1`, `samya.threshold-query/1` and `samya.component-result/1`.

## Benchmark

Inputs: `BenchmarkManifest(benchmark_id, frozen_at, population, cutoff, baseline_id, candidate_id, metric,
metric_unit, direction, decision_unit, missing_data_rule, leakage_policy, adoption_rule, ...)`,
`AdoptionRule(min_aggregate_change, min_win_fraction, max_unit_loss, min_coverage)`,
`BenchmarkObservations(benchmark_id, units, evaluated_at)`,
`UnitObservation(id, baseline, candidate, abstain_reason=None, cutoff=None, features=())` and
`Feature(id, observed_at)`.

`BenchmarkReport(population, compared, wins, losses, ties, abstained, missing, win_fraction, coverage,
aggregate_change, worst_unit_change, verdict, candidate_underperforms_baseline, units, negative_results,
excluded_features, ...)`, with `UnitOutcome(unit, outcome, baseline, candidate, improvement, reason)`.

Schemas: `samya.benchmark-manifest/1`, `samya.benchmark-observations/1` and `samya.benchmark-report/1`. The new
error code is `validation.temporal_leakage`.

## Command line

```bash
samya capacity-many --columns cols.json --options opts.json   # {"demand": [...], ...}; {"unit", "seal", ...}
samya logistics     --model model.json --scenario scenario.json
samya components    --graph graph.json --query query.json
samya benchmark     --manifest manifest.json --observations observations.json
```

As with the other commands: JSON on stdout, exit 0; a validation error goes to stderr as
`{"error": {"code", "message", "path"}}`, exit 2.
