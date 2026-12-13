# Python API

Everything is importable from `samya`. The package is typed (`py.typed`); dataclasses are frozen.

## Functions

```python
allocate_capacity(model: CapacityModel, scenario: OutageScenario) -> AllocationResult
solve_fracture(model: ElasticModel, scenario: LoadScenario) -> FractureResult
evaluate_members(model: ElasticModel, scenario: LoadScenario) -> MemberReport
compare(baseline: AllocationResult | FractureResult, candidate: AllocationResult | FractureResult) -> Comparison
digest(document: Any) -> str            # SHA-256 of the canonical JSON
run_conformance(operation: str, data: Any) -> dict[str, Any]
__version__: str
```

The functions release the GIL while the Rust core runs.

## Enums (`StrEnum`)

| Enum | Values |
|---|---|
| `AllocationStatus` | `COMPLETE`, `PARTIAL`, `UNKNOWN` |
| `FractureState` | `EQUILIBRIUM`, `NO_LOAD_PATH`, `RESOURCE_LIMITED` |
| `BalanceStatus` | `BALANCED`, `UNBALANCED` |
| `Protocol` | `BATCH`, `SEQUENTIAL_LARGEST_OVERLOAD` |
| `OverloadRule` | `STRICT`, `INCLUSIVE` |
| `Record` | `FULL`, `SUMMARY` |
| `ControlMode` | `FORCE`, `EXTENSION` |
| `MemberLaw` | `CABLE`, `STRUT`, `SPRING` |
| `Topology` | `PARALLEL`, `NETWORK` |

## Inputs

- Capacity: `CapacityModel`, `Route`, `Resource`, `Measurement`, `Window`, `OutageScenario`, `SourceRef`.
- Mechanics: `ElasticModel` (`ElasticModel.parallel(model_id, members)`), `Member`, `Node`, `Units`,
  `LoadScenario`, `Control` (`Control.force(value)`, `Control.extension(value)`), `Load`, `Tolerance`.

Exact quantities (`ExactNumber`) accept `int`, `fractions.Fraction` or decimal/fraction text such as `"10.5"`
or `"21/2"`. Floats are refused where the value must be exact. Each input has `to_dict()` and `from_dict()`.

## Results

- `AllocationResult`: `status`, `decided_by`, `demand`, `recovered`, `unmet`, `allocations`
  (`Allocation`), `limiting` (`LimitingConstraint`), `missing_inputs` (`MissingInput`), `assumptions`,
  `solver` (`Solver`), and the digests.
- `FractureResult`: `state`, `removed_batches`, `reaction_n`, `extension_m`, `surviving`, `rounds`
  (`FractureRound` with `MemberForce`), `ledger` and `diagnostics`; exact values are `Fraction`. Python attribute
  names are lower case (`reaction_n`, `force_n`); the JSON keys keep the unit suffix (`reaction_N`, `force_N`).
- `MemberReport`: `status`, `members` (`MemberState`), `nodes` (`NodeState`), `member(id)`, `node(id)`.
- `Comparison`: `kind`, both digests, `same_model`, `same_scenario`, `same_solver`, `changed`, `fields`,
  `deltas`.

Every result has `to_dict()`, `from_dict()` and `to_json()`; `to_dict()` returns the sealed document as the core
produced it.

## Errors

`SamyaError(code, message, path, details)` and its subclasses `ValidationError` (`validation.*`),
`UnsupportedVersionError` (`unsupported.schema_version`) and `UnsupportedFeatureError`
(`unsupported.feature`, `unsupported.operation`).

<!-- discrete (Stage B) -->
## Discrete solvers (Stage B)

`allocate_capacity_many`, `solve_logistics`, `component_counts`, `evaluate_benchmark`, the new capacity inputs
(`Use`, `LatencyComponent`, route costs, resource kinds) and result fields (`Constraint`, `Incidence`,
`RouteReport`, `Bounds`, `SearchStats`) are documented in the [discrete solvers reference](discrete.md).
`AllocationStatus` gains `RESOURCE_LIMITED`.
