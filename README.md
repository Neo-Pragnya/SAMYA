# SAMYA

[![PyPI](https://img.shields.io/pypi/v/samya)](https://pypi.org/project/samya/)
[![Python](https://img.shields.io/pypi/pyversions/samya)](https://pypi.org/project/samya/)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue)](LICENSE)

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

## What 0.1 does

| Capability | Entry point | Packet |
|---|---|---|
| Capacity allocation for one approved fallback, with optional shared headroom. Inputs are tri-state: not modeled, unknown (`None`) or measured (`0` is a binding limit). Conserves `recovered + unmet == demand` | `samya.allocate_capacity` | SAM-CAPACITY |
| Member laws (cable, strut, spring), signed axial force (tension positive), energy, free residual and support reactions; coincident nodes rejected | `samya.evaluate_members` | SAM-MEMBER |
| Rupture protocols: `batch` and `sequential_largest_overload` with stable ID tie-break; rounds recorded before removal; solve budget gives `resource_limited` | `samya.solve_fracture` | SAM-CASCADE |
| Quasi-static fracture of parallel members under force or extension control, exact rational arithmetic (`"48/5"`), strict overload | `samya.solve_fracture` | SAM-FRACTURE |
| Paired comparison of two results (digests verified first) | `samya.compare` | — |

Every result carries a `status`, the assumptions it made, `input_sha256` and `result_sha256`. Invalid input
(negative quantities, mixed or undeclared units, duplicate IDs, coincident nodes, an unsupported schema major)
raises `samya.ValidationError` or `samya.UnsupportedVersionError` with a stable `code`. A valid problem with a bad
outcome (unknown capacity, no load path, an exhausted budget) is a status, never an exception.

## Command line

```bash
samya capacity --model model.json --scenario outage.json
samya fracture --request request.json --indent 2
samya members --model network.json --scenario loads.json
samya compare --baseline before.json --candidate after.json
samya conformance-adapter < vector.json
samya --version
```

<!-- discrete (Stage B) -->
## Discrete solvers (Stage B)

| Capability | Entry point | Packet |
|---|---|---|
| Several fallback routes with shared resources by stable ID, per-route costs and units. Exact integer optimum (most units, then lowest cost, then declared route order) by branch and bound with a node budget (`resource_limited` when it runs out). Binding constraints reported | `samya.allocate_capacity` | SAM-RESOURCE, INT-ROUTES |
| Many single-route problems in one call, read column-wise; each row sealed on request, byte-identical to the single call | `samya.allocate_capacity_many` | SAM-CAPACITY |
| On-time delivery on a time-expanded network: integer min-cost max-flow, inclusive deadlines at seconds resolution, shared docks, conservation recorded | `samya.solve_logistics` | SAM-LOGISTICS |
| Component counts of a distance graph at inclusive or strict thresholds, 0-dimensional persistence, exact decimals | `samya.component_counts` | SAM-GEOMETRY |
| Paired comparison against a declared baseline: frozen population, temporal-leakage policy, coverage and negative results kept | `samya.evaluate_benchmark` | SAM-BENCH |

```bash
samya capacity-many --columns cols.json --options opts.json
samya logistics --model network.json --scenario shipment.json
samya components --graph graph.json --query thresholds.json
samya benchmark --manifest manifest.json --observations observations.json
```

See [docs/reference/discrete.md](docs/reference/discrete.md) and, for measured performance,
[benchmarks/discrete-results.md](benchmarks/discrete-results.md).

## Evidence

- Golden vectors: the specification's capacity (C01–C09) and fracture (F01–F06) suites pass through
  `conformance/adapter.py`, from the development environment and from a fresh venv holding only the built wheel.
- Every Stage A acceptance ID maps to a named test: see [docs/traceability.md](docs/traceability.md), which also
  says what each test does not prove.
- Speed: [benchmarks/results.md](benchmarks/results.md) holds measured numbers, including the cases where SAMYA is
  slower than the pure-Python reference.

Documentation: [docs/](docs/index.md). Changes: [CHANGELOG.md](CHANGELOG.md). Licence: MIT.

<!-- --- mechanics (Stage B) --- -->
## Mechanics additions (Stage B)

| Capability | Entry point | Packet |
|---|---|---|
| Static equilibrium of 1D/2D/3D networks with supports, prescribed displacements and nodal loads; cable, strut and spring active sets; statuses `converged`, `underdetermined`, `no_load_path`, `resource_limited` | `samya.solve_equilibrium` | SAM-MEMBER |
| Fracture cascade on networks with the same rupture protocols and event record | `samya.solve_fracture(model, NetworkScenario(...))` | SAM-CASCADE |
| Lattices generated in the core (grid or triangulated, seeded strengths) | `samya.Lattice`, `samya.build_lattice` | — |
| Elastic data-space experiment: seeded tracers, crack vertex duplication, run IDs, display sensitivity, inverted-triangle rules | `samya.run_elastic_experiment`, `samya.display_elastic_run` | SAM-ELASTIC |

```bash
samya equilibrium --model lattice.json --scenario loads.json
samya lattice --model lattice.json
samya elastic --manifest manifest.json > run.json
samya elastic-display --run run.json --display bandwidths.json
```

Timings: [benchmarks/mechanics-results.md](benchmarks/mechanics-results.md).
