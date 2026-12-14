# Schemas

Every document names its schema as `samya.<kind>/<major>`. 0.1 supports major 1. A newer major is refused
with `unsupported.schema_version` before any other field is read. From 0.1.1 the name is strict: only
`samya.<kind>/<major>` is read; forms such as `/1.4`, `/1.x` or `/01` are `validation.schema`, and any other
major is `unsupported.schema_version`. Unknown fields are refused.

Field names are lower-case words joined by `_` (a map keyed by your own IDs, such as `eligibility`, keeps your
IDs). A field name that carries a unit ends with the unit's SI symbol as it is written: `reaction_N`,
`total_energy_J`, `spacing_m`, `deadline_ms`. Some Python attribute names spell the symbol in lower case; the
[Python API reference](python-api.md#field-names) lists them.

| Schema | Role |
|---|---|
| `samya.capacity-model/1` | `model_id`, `unit`, routes (`id`, `capacity`, `used`, optional `resources`, `uses`, `cost`, `latency_ms`), shared `resources` (`id`, `headroom`, optional `unit`, `kind`), optional `window`, `sources`, `cost_unit` |
| `samya.outage-scenario/1` | `scenario_id`, `demand`, `unit`, `fallback_routes` (one or more), `eligibility`, optional `lost_route`, `as_of`, `eligibility_ref`, `deadline_ms`, `max_search_nodes`, `model_sha256` |
| `samya.allocation-result/1` | output of `allocate_capacity` |
| `samya.elastic-model/1` | `units` (`force: N`, `length: m`), `topology` (`parallel` or `network`), `members`; for networks also `dimension`, `nodes`, `supports` |
| `samya.load-scenario/1` | `control` (`mode`, `value`, `unit`) for fracture; `loads` and `tolerance` for a member check; optional `protocol`, `overload_rule`, `record`, `budget` (`max_equilibrium_solves`, `max_denominator_digits`, `max_scaled_digits`) |
| `samya.fracture-result/1` | output of `solve_fracture` |
| `samya.member-report/1` | output of `evaluate_members` |
| `samya.comparison/1` | output of `compare` |

The discrete solvers add `samya.logistics-model/1`, `samya.shipment-scenario/1`, `samya.logistics-result/1`,
`samya.allocation-batch/1`, `samya.distance-graph/1`, `samya.threshold-query/1`, `samya.component-result/1`,
`samya.benchmark-manifest/1`, `samya.benchmark-observations/1` and `samya.benchmark-report/1`
([discrete solvers reference](discrete.md)).

## Numbers

- Counts and capacity measurements are non-negative integers, or `null` for unknown.
- Exact mechanics quantities (stiffness, strength, control value) are integers or decimal/fraction text
  (`"10.5"`, `"21/2"`). JSON floats are refused there. Exponents and text length are capped.
- Geometry (positions, rest lengths) and tolerances are finite JSON numbers.
- Timestamps are `YYYY-MM-DDTHH:MM:SSZ` (UTC).

## Example: a capacity model and an outage

[`examples/cli/mirror-model.json`](../../examples/cli/mirror-model.json), the guide mirror:

<!-- include: examples/cli/mirror-model.json -->
```json
{
  "schema": "samya.capacity-model/1",
  "model_id": "guide-mirror",
  "unit": "reads/min",
  "routes": [
    {"id": "mirror", "capacity": 50, "used": 35}
  ]
}
```

[`examples/cli/outage.json`](../../examples/cli/outage.json):

<!-- include: examples/cli/outage.json -->
```json
{
  "schema": "samya.outage-scenario/1",
  "scenario_id": "primary-lost",
  "lost_route": "primary",
  "demand": 30,
  "unit": "reads/min",
  "fallback_routes": ["mirror"],
  "eligibility": {"mirror": true}
}
```

`samya capacity --model mirror-model.json --scenario outage.json` turns these into a
`samya.allocation-result/1`, saved in [`examples/cli/expected/capacity.txt`](../../examples/cli/expected/capacity.txt).
A model naming major 2 is refused with `unsupported.schema_version` ([`examples/cli/future.cmd`](../../examples/cli/future.cmd)).

## Example: an elastic model

```json
{
  "schema": "samya.elastic-model/1",
  "model_id": "three-cables",
  "units": {"force": "N", "length": "m"},
  "topology": "parallel",
  "members": [
    {"id": "A", "law": "cable", "stiffness": 10, "strength": 3},
    {"id": "B", "law": "cable", "stiffness": 10, "strength": 5},
    {"id": "C", "law": "cable", "stiffness": 10, "strength": 8}
  ]
}
```

More examples are in `acceptance/fixtures/projects/models/` and `conformance/vectors.json`.

## Mechanics schemas

| Schema | Role |
|---|---|
| `samya.lattice/1` | generated 2D lattice: `kind` (`grid` or `triangulated`), `nx`, `ny`, `spacing_m`, `diagonals` (grid: 0–2, default 2), `law`, `stiffness` (N/m for a bond one spacing long), `strength` (N, `{min, max, seed}` or omitted), `prestrain` in [-0.5, 0.5), `supports` (`none`, `bottom`, `left`, `perimeter`, `bottom_corners`) |
| `samya.load-scenario/1` (network form) | `loads` `[{node, force, unit: "N"}]`, `prescribed` `[{node, displacement, unit: "m"}]`, `tolerance` `{absolute_N, relative, reference_force_N}`, `solver` `{method: "newton_cg", max_iterations, max_linear_iterations}`; for fracture also `protocol`, `overload_rule`, `record`, `budget` `{max_equilibrium_solves}`, `threshold_band_N` |
| `samya.equilibrium-result/1` | `status`, columnar `nodes` and `members`, `active_set`, energies, `free_residual_inf_N`, `reaction_sum_N`, `external_sum_N`, `tolerance`, `diagnostics`, digests |
| `samya.network-fracture-result/1` | `state`, `removed_batches`, `surviving`, `rounds` (each with `pruned` when members were pruned), `reactions_N`, `ledger`, `diagnostics`, digests |
| `samya.elastic-experiment/1` | `experiment_id`, `lattice`, `samples` `{count, seed, mean_m, std_m}`, `crowding` `{pressure_N}`, `fracture` `{enabled, protocol?, overload_rule?, max_equilibrium_solves?}`, `prescribed?`, `tolerance`, `solver?`, `geometry_tolerance_m`, `inverted_triangle_rule` |
| `samya.elastic-run/1` | `run_id`, `status`, `controls`, `equilibrium`, `broken_bonds` (fractured only), `pruned_bonds`, `connected_components`, `geometry`, `duplicated_vertices`, `inverted_triangles`, `recovery`, `mass`, columnar `tracers` |
| `samya.elastic-display/1` | `run_id` (the run's), `result_kind: "display_sensitivity"`, `display_sha256`, `estimates` `[{bandwidth_m, modes, peak_density, density?}]`, `mode_count_varies` |
