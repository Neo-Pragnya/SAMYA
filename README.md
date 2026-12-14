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

## How it works, in one minute

1. **Describe what exists**: a model of routes, what each can carry and already carries, and shared limits. A
   number nobody measured is `None`, never 0.
2. **Say what happened**: a scenario naming the lost route, the demand that moved, and the fallbacks you approve.
3. **Read a sealed answer**: a status, what was recovered and what is unmet, the limit that decided it, and
   SHA-256 digests of the inputs and the result.

![A terminal installs samya with pip, prints its version, then runs python first_run.py in the examples folder: status partial, decided by capacity_bound, recovered 15 reads/min, unmet 15 reads/min, limited by route_capacity 'mirror' with 15 available, and the input and result digests.](https://raw.githubusercontent.com/Neo-Pragnya/SAMYA/main/docs/assets/flows/first-run.svg)

Every command and output line in that animation is real; `make docs-figures-check` re-runs them.

## Quick start

```bash
pip install samya
```

Python 3.11 or later; one wheel per platform, no runtime dependencies. This is
[`examples/readme_quickstart.py`](https://github.com/Neo-Pragnya/SAMYA/blob/main/examples/readme_quickstart.py):

<!-- include: examples/readme_quickstart.py lines=9-27 -->
```python
import samya

model = samya.CapacityModel(
    model_id="guide-mirror",
    unit="reads/min",
    routes=(samya.Route(id="mirror", capacity=50, used=35, resources=("index",)),),
    resources=(samya.Resource(id="index", headroom=6),),
)
outage = samya.OutageScenario(
    scenario_id="primary-lost",
    demand=30,
    unit="reads/min",
    fallback_routes=("mirror",),
    eligibility={"mirror": True},
)
result = samya.allocate_capacity(model, outage)
print(result.status, result.recovered, result.unmet)
print(result.limiting[0])
print(result.result_sha256)
```

It prints:

<!-- include: examples/expected/readme_quickstart.txt -->
```text
partial 6 24
LimitingConstraint(kind='shared_resource', id='index', available=6)
9ea0d5286658504f09c5be85e79cf4b5a25b19d2ac49ba5010f053f30d53407d
```

The mirror has 15 reads/min spare, but the shared index has only 6, so 6 are recovered and the index is named as
the limit. Set the index headroom to `None` and the answer becomes `unknown`, naming
`resources/index/headroom`: SAMYA does not guess.

## Where to start

| You are | Start with |
|---|---|
| new to SAMYA | the [learning track](https://neo-pragnya.github.io/SAMYA/docs/learn/01-what-samya-is/): eleven short pages, every example checked |
| deciding whether it fits | worked cases: a [shared rate limit](https://neo-pragnya.github.io/SAMYA/docs/applications/shared-rate-limit/), a [worker fleet](https://neo-pragnya.github.io/SAMYA/docs/applications/worker-fleet/), [stock before a deadline](https://neo-pragnya.github.io/SAMYA/docs/applications/stock-before-deadline/), [parallel supports when one fails](https://neo-pragnya.github.io/SAMYA/docs/applications/load-redistribution/) |
| working on load, fracture or networks | the [mechanics track](https://neo-pragnya.github.io/SAMYA/docs/mechanics/01-a-rope-of-strands/): nine pages from a bundle of strands to network cascades, the elastic experiment and the limits |
| integrating it | the [Python API](https://neo-pragnya.github.io/SAMYA/docs/reference/python-api/), the [discrete solvers reference](https://neo-pragnya.github.io/SAMYA/docs/reference/discrete/) and the [command line](https://neo-pragnya.github.io/SAMYA/docs/reference/cli/) |

## In pictures

Each picture is drawn from a real run of the released package.

**One fallback route**: the same mirror asked twice. 30 reads/min: 15 recovered, 15 unmet. 10 reads/min: all fit.

![The mirror serves 50 reads/min at most and already carries 35. With 30 reads/min of new demand, 15 are recovered and 15 are unmet: partial. With 10, all 10 are recovered: complete.](https://raw.githubusercontent.com/Neo-Pragnya/SAMYA/main/docs/assets/figures/capacity-fill.svg)

**Several routes sharing a limit**: two mirrors with 10 spare each, one shared index with 12 calls left. 11 reads
fit, not 20.

![Thirty reads/min leave lost route A. Mirror B takes 10 and mirror C takes 1; the shared index is full at 12 of 12 calls/min and binds; 19 reads/min are unmet. Status partial, decided by optimum.](https://raw.githubusercontent.com/Neo-Pragnya/SAMYA/main/docs/assets/figures/multi-route.svg)

**Goods against a deadline**: 30 pallets, three trips, a noon deadline that accepts 12:00:00 but not 12:15.

![Ground carries 8 pallets from 08:00 to 12:00:00, on time; 12 pallets wait at ORIGIN until the early flight at 09:00, which lands at 11:30; the late flight lands at 12:15 and is excluded. 20 on time, 10 unmet by the cutoff, cost 680 usd, status partial.](https://raw.githubusercontent.com/Neo-Pragnya/SAMYA/main/docs/assets/figures/logistics-timeline.svg)

**Every status, and what decides it**:

![The capacity decision map. Checks in order: demand zero, fallback approved, every needed number measured, search finished within its budget, all demand fits. Each leaf is a real run: complete zero_demand, partial ineligible, unknown missing_measurement, resource_limited budget_exhausted, complete capacity_bound, partial capacity_bound.](https://raw.githubusercontent.com/Neo-Pragnya/SAMYA/main/docs/assets/figures/status-map.svg)

**A sealed result**: canonical JSON, SHA-256, and a comparison that refuses an edited result.

![The guide-mirror result without its result_sha256 field is written as canonical JSON, 993 bytes; its SHA-256 equals the result_sha256 it carries. Changing recovered from 15 to 16 makes samya.compare refuse the result with validation.result_digest_mismatch.](https://raw.githubusercontent.com/Neo-Pragnya/SAMYA/main/docs/assets/figures/seal.svg)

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

## Next steps

| To | Read |
|---|---|
| run your first example and read every line | [Install and first run](https://neo-pragnya.github.io/SAMYA/docs/learn/02-first-run/) |
| ask your own capacity question | [Your first capacity question](https://neo-pragnya.github.io/SAMYA/docs/learn/04-first-capacity-question/) |
| act on `partial`, `unknown` and `resource_limited` | [When the answer is not "ok"](https://neo-pragnya.github.io/SAMYA/docs/learn/07-when-not-ok/) |
| check a stored result | [Checking a seal](https://neo-pragnya.github.io/SAMYA/docs/learn/08-checking-a-seal/) |
| use SAMYA from a shell or a service | [The command line](https://neo-pragnya.github.io/SAMYA/docs/learn/09-command-line/), [From a script or a service](https://neo-pragnya.github.io/SAMYA/docs/learn/10-scripts-and-services/) |
| break a bundle, solve a truss, follow a cascade | the [mechanics track](https://neo-pragnya.github.io/SAMYA/docs/mechanics/01-a-rope-of-strands/), starting with [A rope made of strands](https://neo-pragnya.github.io/SAMYA/docs/mechanics/01-a-rope-of-strands/) |
| look up a term | [Glossary](https://neo-pragnya.github.io/SAMYA/docs/learn/glossary/), [Mechanics words](https://neo-pragnya.github.io/SAMYA/docs/mechanics/glossary/) |

The documentation site is at <https://neo-pragnya.github.io/SAMYA/>; it renders the same files as `docs/`.

Documentation: [docs/](https://github.com/Neo-Pragnya/SAMYA/blob/main/docs/index.md). Changes: [CHANGELOG.md](https://github.com/Neo-Pragnya/SAMYA/blob/main/CHANGELOG.md). Plans:
[ROADMAP.md](https://github.com/Neo-Pragnya/SAMYA/blob/main/ROADMAP.md). Licence: MIT.
