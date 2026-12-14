# Python API

Everything is importable from `samya`. The package is typed (`py.typed`); dataclasses are frozen.

## Functions

```python
allocate_capacity(model: CapacityModel, scenario: OutageScenario) -> AllocationResult
allocate_capacity_many(demand, capacity, used, eligible, shared_headroom=None, shared_modeled=None, *,
                       unit="reads/min", model_id="capacity-batch", scenario_prefix="row-", seal=True) -> CapacityBatch
solve_logistics(model: LogisticsModel, scenario: ShipmentScenario) -> LogisticsResult
solve_fracture(model: ElasticModel, scenario: LoadScenario) -> FractureResult
evaluate_members(model: ElasticModel, scenario: LoadScenario) -> MemberReport
compare(baseline: AllocationResult | FractureResult, candidate: AllocationResult | FractureResult) -> Comparison
digest(document: JSONDict) -> str  # SHA-256 of the canonical JSON; ints outside [-2**63, 2**64) are refused
run_conformance(operation: str, data: Any) -> dict[str, Any]
__version__: str
```

The functions release the GIL while the Rust core runs.

## Enums (`StrEnum`)

| Enum | Values |
|---|---|
| `AllocationStatus` | `COMPLETE`, `PARTIAL`, `UNKNOWN`, `RESOURCE_LIMITED` |
| `FractureState` | `EQUILIBRIUM`, `NO_LOAD_PATH`, `RESOURCE_LIMITED` |
| `BalanceStatus` | `BALANCED`, `UNBALANCED` |
| `Protocol` | `BATCH`, `SEQUENTIAL_LARGEST_OVERLOAD` |
| `OverloadRule` | `STRICT`, `INCLUSIVE` |
| `Record` | `FULL`, `SUMMARY` |
| `ControlMode` | `FORCE`, `EXTENSION` |
| `MemberLaw` | `CABLE`, `STRUT`, `SPRING` |
| `Topology` | `PARALLEL`, `NETWORK` |

## Inputs

- Capacity: `CapacityModel`, `Route`, `Resource`, `Use`, `LatencyComponent`, `Measurement`, `Window`,
  `OutageScenario`, `SourceRef`. `Route(id, capacity, used, ...)` has no default for `capacity` or `used`: pass
  an integer, `None` (unknown) or a `Measurement`.
- Logistics: `LogisticsModel`, `Facility`, `Arc`, `VertexCapacity`, `ShipmentScenario`, `Supply`, `Delivery`.
- Mechanics: `ElasticModel` (`ElasticModel.parallel(model_id, members)`), `Member`, `Node`, `Units`,
  `LoadScenario`, `Control` (`Control.force(value)`, `Control.extension(value)`), `Load`, `Tolerance`.

Exact quantities (`ExactNumber`) accept `int`, `fractions.Fraction` or decimal/fraction text such as `"10.5"`
or `"21/2"`. Floats are refused where the value must be exact. Each input has `to_dict()` and `from_dict()`.

## Results

- `AllocationResult`: `status`, `decided_by`, `unit`, `demand`, `recovered`, `unmet`, `allocations`
  (`Allocation`), `limiting` (`LimitingConstraint`), `missing_inputs` (`MissingInput`), `assumptions`,
  `model_id`, `scenario_id`, `solver` (`Solver`), and the digests; multi-route results also fill
  `unresolved_inputs`, `constraints`, `routes`, `bounds`, `search`, `cost_total` and `cost_unit`.
  [`examples/read_result.py`](../../examples/read_result.py) prints each field.
- `CapacityBatch` (from `allocate_capacity_many`) and `LogisticsResult`: see the
  [discrete solvers reference](discrete.md).
- `FractureResult`: `state`, `removed_batches`, `reaction_n`, `extension_m`, `surviving`, `rounds`
  (`FractureRound` with `MemberForce`), `ledger` and `diagnostics`; exact values are `Fraction`. These attribute
  names spell the unit in lower case (`reaction_n`, `force_n`); the JSON keys write the SI symbol (`reaction_N`,
  `force_N`). See [field names](#field-names).
- `MemberReport`: `status`, `members` (`MemberState`), `nodes` (`NodeState`), `member(id)`, `node(id)`.
- `Comparison`: `kind`, both digests, `same_model`, `same_scenario`, `same_solver`, `changed`, `fields`,
  `deltas`.

Every result has `to_dict()`, `from_dict()` and `to_json()`; `to_dict()` returns the sealed document as the core
produced it.

## Errors

[`examples/errors.py`](../../examples/errors.py) shows three refused inputs with their `code`, `path` and
`message`. `SamyaError(code, message, path, details)` and its subclasses `ValidationError` (`validation.*`),
`UnsupportedVersionError` (`unsupported.schema_version`) and `UnsupportedFeatureError`
(`unsupported.feature`, `unsupported.operation`).

The rule for malformed input (0.1.1): every public function and every `from_dict()` raises `ValidationError`
when a document or an argument is malformed: a missing key, a value of the wrong type, an unknown enum value,
or an argument that is not of the documented class. The code is `validation.field` unless a more specific code
applies; `path` names the argument (`/model`, `/scenario`, `/columns/demand`) and `details.exception` the
Python exception that was replaced. Python's own `TypeError` remains only where the interpreter raises it
before SAMYA's code runs: a call with missing or unexpected arguments, or a dataclass constructed without its
required fields. Dataclass constructors do not check field types; a field of the wrong type is reported as
`ValidationError` when the object is solved or written. `repr()` of every SAMYA object never raises:
integers and fractions too long for Python's integer-to-text limit (4300 digits by default) are shown by their
approximate digit count.

## Discrete solvers

`allocate_capacity_many`, `solve_logistics`, `component_counts`, `component_counts_columns`,
`evaluate_benchmark`, the multi-route capacity inputs
(`Use`, `LatencyComponent`, route costs, resource kinds) and result fields (`Constraint`, `Incidence`,
`RouteReport`, `Bounds`, `SearchStats`) are documented in the [discrete solvers reference](discrete.md).
`AllocationStatus` includes `RESOURCE_LIMITED` for an exhausted multi-route search.

## Mechanics

- `solve_equilibrium(model, scenario) -> EquilibriumResult`: `model` is an `ElasticModel` with
  `topology=NETWORK` or a `Lattice`; `scenario` a `NetworkScenario(scenario_id, tolerance, loads=(NetworkLoad,
  ...), prescribed=(Prescribed, ...), solver=SolverSettings(...))`. `EquilibriumResult.status` is an
  `EquilibriumStatus` (`converged`, `underdetermined`, `no_load_path`, `resource_limited`); node and member data
  are parallel tuples (`node_ids`, `reactions_N`, `member_ids`, `forces_N`, `energies_J`, `states`, ...), with
  `force(id)`, `reaction(id)` and `position(id)` lookups, plus `active_set`, energies and `diagnostics`.
- `solve_fracture(model, NetworkScenario)` (or `solve_network_fracture`) returns a `NetworkFractureResult`:
  `state`, `removed_batches`, `surviving`, `rounds` (`NetworkRound`, whose `pruned` lists members taken out
  because they can carry no force, each with a `reason`), `ledger`, `diagnostics`. The scenario's
  `protocol`, `overload_rule`, `record`, `max_equilibrium_solves` and `threshold_band_N` set the cascade. A
  `LoadScenario` on a network model raises `ValidationError`.
- `Lattice(model_id, kind, nx, ny, spacing_m=1.0, law="spring", stiffness=1000.0, strength=None | N | (min, max,
  seed), diagonals=None, prestrain=0.0, supports="bottom")`; `Lattice.node(row, col)` gives node IDs;
  `build_lattice(lattice) -> ElasticModel` expands it.
- `run_elastic_experiment(ElasticExperiment | dict) -> ElasticRun` and
  `display_elastic_run(run, bandwidths_m, grid=64, space="transformed") -> ElasticDisplay`
  (see `docs/guides/elastic-experiment.md`).
- `Record.EVENTS` (exact engine and network cascade): rounds list only the members removed, plus
  `overloaded_count`. `FractureResult.rounds` decodes rounds lazily on access.

## Field names

The convention: a name that carries a unit ends with the unit's SI symbol, written as the symbol is written:
`_N` (newtons), `_J` (joules), `_m` (metres), `_s` (seconds), `_ms` (milliseconds). Every key of every JSON
document follows it (`reaction_N`, `total_energy_J`, `spacing_m`, `occupancy_s`, `deadline_ms`), and so do the
Python names of the network, lattice and elastic-experiment classes (`EquilibriumResult.reactions_N`,
`NetworkScenario.threshold_band_N`, `ElasticExperiment.crowding_pressure_N`).

The exact-engine and member-check classes depart from it: they spell newtons and joules in lower case. These are
all the public Python names that do, with the JSON key each one reads or writes:

| Class | Python name | JSON key |
|---|---|---|
| `FractureResult` | `reaction_n` | `reaction_N` |
| `FractureRound` | `reaction_n` | `reaction_N` |
| `MemberForce` | `force_n`, `strength_n` | `force_N`, `strength_N` |
| `MemberReport` | `external_sum_n`, `free_residual_inf_n`, `reaction_sum_n`, `threshold_n`, `total_energy_j` | `external_sum_N`, `free_residual_inf_N`, `reaction_sum_N`, `threshold_N`, `total_energy_J` |
| `MemberState` | `energy_j`, `signed_force_n` | `energy_J`, `signed_force_N` |
| `NodeState` | `external_force_n`, `internal_force_n`, `reaction_n`, `residual_n` | `external_force_N`, `internal_force_N`, `reaction_N`, `residual_N` |
| `Tolerance` | `absolute_n`, `reference_force_n` | `absolute_N`, `reference_force_N` |

So `NetworkScenario.threshold_band_N` and `Tolerance.absolute_n` sit side by side in one solve. 0.1 keeps both
spellings: renaming a public name breaks callers. The rename to the JSON key's spelling is recorded as work for
the next major version ([open questions](../open-questions.md#future-work-for-the-next-schema-major)).
