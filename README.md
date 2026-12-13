# SAMYA

[![PyPI](https://img.shields.io/pypi/v/samya)](https://pypi.org/project/samya/)
[![Python](https://img.shields.io/pypi/pyversions/samya)](https://pypi.org/project/samya/)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue)](https://github.com/Neo-Pragnya/SAMYA/blob/main/LICENSE)

**Simulation and Analysis of Mesh Yield and Adaptation.** A modeling kernel for equilibrium, fracture and load
redistribution in connected systems. It answers one question: *what can the remaining structure carry, and which
constraints determine the answer?*

SAMYA validates a versioned model, runs a solver on a frozen scenario, and returns a portable result with its
assumptions, event history and SHA-256 digests. The numerical core is Rust; the Python package is a thin typed
layer with no runtime dependencies. It never touches a live system, holds no credentials and runs offline.

```bash
pip install samya
```

```python
import samya

model = samya.CapacityModel(
    model_id="guide-mirror",
    unit="reads/min",
    routes=(samya.Route(id="mirror", capacity=50, used=35, resources=("index",)),),
    resources=(samya.Resource(id="index", headroom=6),),
)
outage = samya.OutageScenario(
    scenario_id="primary-lost", demand=30, unit="reads/min",
    fallback_routes=("mirror",), eligibility={"mirror": True},
)
result = samya.allocate_capacity(model, outage)
print(result.status, result.recovered, result.unmet)   # partial 6 24
print(result.limiting[0])                              # the shared index is the binding constraint
```

## What it does

Each row names the Python entry point and the specification ID its tests trace to.

### Capacity and allocation

| Capability | Entry point | Specification ID |
|---|---|---|
| Capacity allocation for one approved fallback, with optional shared headroom. Inputs are tri-state: not modeled, unknown (`None`) or measured (`0` is a binding limit). Conserves `recovered + unmet == demand` | `samya.allocate_capacity` | SAM-CAPACITY |
| Several fallback routes with shared resources by stable ID, per-route costs and units. Exact integer optimum (most units, then lowest cost, then declared route order) by branch and bound with a node budget (`resource_limited` when it runs out). Binding constraints reported | `samya.allocate_capacity` | SAM-RESOURCE, INT-ROUTES |
| Many single-route problems in one call, read column-wise; each row sealed on request, byte-identical to the single call | `samya.allocate_capacity_many` | SAM-CAPACITY |
| On-time delivery on a time-expanded network: integer min-cost max-flow, inclusive deadlines at seconds resolution, shared docks, conservation recorded | `samya.solve_logistics` | SAM-LOGISTICS |

### Geometry and benchmarking

| Capability | Entry point | Specification ID |
|---|---|---|
| Component counts of a distance graph at inclusive or strict thresholds, 0-dimensional persistence, exact decimals | `samya.component_counts` | SAM-GEOMETRY |
| The same counts from integer edge columns (NumPy arrays, `array('q')` or lists), without building a graph document | `samya.component_counts_columns` | SAM-GEOMETRY |
| Paired comparison against a declared baseline: frozen population, temporal-leakage policy, coverage and negative results kept | `samya.evaluate_benchmark` | SAM-BENCH |

### Mechanics

| Capability | Entry point | Specification ID |
|---|---|---|
| Member laws (cable, strut, spring), signed axial force (tension positive), energy, free residual and support reactions; coincident nodes rejected | `samya.evaluate_members` | SAM-MEMBER |
| Static equilibrium of 1D/2D/3D networks with supports, prescribed displacements and nodal loads; cable, strut and spring active sets; statuses `converged`, `underdetermined`, `no_load_path`, `resource_limited` | `samya.solve_equilibrium` | SAM-MEMBER |
| Quasi-static fracture of parallel members under force or extension control, exact rational arithmetic (`"48/5"`), strict overload | `samya.solve_fracture` | SAM-FRACTURE |
| Rupture protocols `batch` and `sequential_largest_overload` with stable ID tie-break; rounds recorded before removal; a solve budget gives `resource_limited` | `samya.solve_fracture` | SAM-CASCADE |
| The same cascade on networks; members that can carry no force after a round are pruned and recorded apart from fractured ones | `samya.solve_fracture(model, NetworkScenario(...))` | SAM-CASCADE |
| Lattices generated in the core (grid or triangulated, seeded strengths) | `samya.Lattice`, `samya.build_lattice` | — |
| Elastic data-space experiment: seeded tracers, crack vertex duplication, run IDs, display sensitivity, inverted-triangle rules | `samya.run_elastic_experiment`, `samya.display_elastic_run` | SAM-ELASTIC |
| Paired comparison of two allocation results or two fracture results (digests verified first) | `samya.compare` | — |

Every solver result carries a `status`, the assumptions it made, `input_sha256` and `result_sha256` (an elastic
run carries its `run_id` and `manifest_sha256` instead of `input_sha256`). An elastic display and a comparison
have no status or assumptions; they carry the digests of what they read (`run_id` and `display_sha256`;
`baseline_sha256` and `candidate_sha256`) and their own `result_sha256`. Invalid input
(negative quantities, mixed or undeclared units, duplicate IDs, coincident nodes, an unsupported schema major)
raises `samya.ValidationError` or `samya.UnsupportedVersionError` with a stable `code`. A valid problem with a bad
outcome (unknown capacity, no load path, an exhausted budget) is a status, never an exception.

The core runs parallel passes on its own thread pool of `min(cores, 8)` threads; set `SAMYA_THREADS` to change
it. Results do not depend on the thread count.

## Command line

```bash
samya capacity --model model.json --scenario outage.json
samya capacity-many --columns cols.json --options opts.json
samya logistics --model network.json --scenario shipment.json
samya components --graph graph.json --query thresholds.json
samya benchmark --manifest manifest.json --observations observations.json
samya members --model network.json --scenario loads.json
samya equilibrium --model lattice.json --scenario loads.json
samya fracture --request request.json --indent 2
samya lattice --model lattice.json
samya elastic --manifest manifest.json > run.json
samya elastic-display --run run.json --display bandwidths.json
samya compare --baseline before.json --candidate after.json
samya conformance-adapter < vector.json
samya --version
```

## Performance

[benchmarks/README.md](https://github.com/Neo-Pragnya/SAMYA/blob/main/benchmarks/README.md) summarizes every measured case, including each case where SAMYA is
slower than a pure-Python implementation of the same algorithm, and why. The numbers come from the scripts in
`benchmarks/` and are committed beside them.

## Evidence

- Golden vectors: the specification's capacity (C01–C09) and fracture (F01–F06) suites pass through
  `conformance/adapter.py`, from the development environment and from a fresh virtual environment holding only
  the built wheel.
- Every acceptance ID maps to a named test: see [docs/traceability.md](https://github.com/Neo-Pragnya/SAMYA/blob/main/docs/traceability.md), which also
  says what each test does not prove.

The documentation site is at <https://neo-pragnya.github.io/SAMYA/>; it renders the same files as `docs/`.

Documentation: [docs/](https://github.com/Neo-Pragnya/SAMYA/blob/main/docs/index.md). Changes: [CHANGELOG.md](https://github.com/Neo-Pragnya/SAMYA/blob/main/CHANGELOG.md). Plans:
[ROADMAP.md](https://github.com/Neo-Pragnya/SAMYA/blob/main/ROADMAP.md). Licence: MIT.
