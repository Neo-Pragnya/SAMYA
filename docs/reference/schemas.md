# Schemas

Every document names its schema as `samya.<kind>/<major>`. 0.1 supports major 1. A newer major is refused
with `unsupported.schema_version` before any other field is read. Unknown fields are refused.

| Schema | Role |
|---|---|
| `samya.capacity-model/1` | routes (`id`, `capacity`, `used`, optional `resources`), shared `resources` (`id`, `headroom`), `unit` |
| `samya.outage-scenario/1` | `lost_route`, `demand`, `unit`, `fallback_routes` (exactly one in 0.1), `eligibility`, optional `as_of`, `eligibility_ref`, `window`, `model_sha256` |
| `samya.allocation-result/1` | output of `allocate_capacity` |
| `samya.elastic-model/1` | `units` (`force: N`, `length: m`), `topology` (`parallel` or `network`), `members`; for networks also `dimension`, `nodes`, `supports` |
| `samya.load-scenario/1` | `control` (`mode`, `value`, `unit`) for fracture; `loads` and `tolerance` for a member check; optional `protocol`, `overload_rule`, `record`, `budget` |
| `samya.fracture-result/1` | output of `solve_fracture` |
| `samya.member-report/1` | output of `evaluate_members` |
| `samya.comparison/1` | output of `compare` |

## Numbers

- Counts and capacity measurements are non-negative integers, or `null` for unknown.
- Exact mechanics quantities (stiffness, strength, control value) are integers or decimal/fraction text
  (`"10.5"`, `"21/2"`). JSON floats are refused there. Exponents and text length are capped.
- Geometry (positions, rest lengths) and tolerances are finite JSON numbers.
- Timestamps are `YYYY-MM-DDTHH:MM:SSZ` (UTC).

## Example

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
