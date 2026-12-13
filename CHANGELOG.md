# Changelog

All notable changes to SAMYA are documented here.

Format: [Keep a Changelog](https://keepachangelog.com/en/1.1.0/). Versioning: [SemVer](https://semver.org/).

## [0.1.0] - 2026-12-13

First release.

### Added

#### Core and packaging

- **Rust core with a thin Python package.** `samya-core` holds all domain logic (`forbid(unsafe_code)`); the PyO3
  module `samya._native` exposes JSON-text entry points with the GIL released. Python 3.11+ (abi3), no runtime
  dependencies. The decision to start in Rust is recorded in `docs/adr/0001-rust-core.md`.
- **Sealed results.** Every result is canonical JSON with `input_sha256` and `result_sha256`. JSON floats are
  parsed with correct rounding and written in one spelling everywhere, so a float result read back verifies
  against its seal; `docs/concepts/architecture.md` gives the canonical form, floats included, precisely
  enough to recompute a seal without SAMYA.
- **Typed errors only.** Input that JSON cannot carry exactly (NaN, infinities, integers outside 64 bits given
  to `digest`, unknown enum strings, unencodable values) raises `ValidationError` with a stable code. The CLI
  and the conformance adapter parse files as strictly as the core (UTF-8, no repeated keys, no `NaN`, at most 128 levels of nesting on every Python version), and exit
  2 with a JSON error otherwise.
- **Size limits.** A graph given as columns has at most 2^25 vertices; logistics quantities and total supply
  are at most 2^53 - 1, with supply times the arc-cost sum below 2^120; a lattice specification expands to at
  most 580,400 bonds (2 GiB at the measured 3.7 KB per bond); an elastic display takes at most 16 bandwidths.
  `docs/concepts/resource-use.md` lists the enforced limits and the measured costs of the paths that have no
  budget, which callers handling untrusted input must limit themselves.
- **Finite numbers only.** An equilibrium is never `converged` unless every reported number is finite: values
  beyond binary64 end it `resource_limited` with stop reason `non_finite_values`, and `evaluate_members`
  refuses such a configuration with `validation.domain`.
- **Line search at the floating-point floor.** Where the Armijo decrease is below the energy's rounding error,
  Newton steps are judged by the free residual, so tolerances near that floor no longer stall trivial solves;
  parallel bundles written as networks agree with the exact cascade on 1,600 random cases.
- **Elastic runs keep pruned and broken apart.** `broken_bonds` holds fractured bonds only, only they tear the
  mesh, and members the cascade pruned are listed in `pruned_bonds`.
- **Unknowns under an exhausted search budget.** A `resource_limited` multi-route result that falls short of
  demand lists its unknowns in `missing_inputs`; they are `unresolved_inputs` only when the incumbent meets the
  demand.
- **Releases come from CI-built artifacts only.** `make publish-pypi` refuses a wheel that contains the local
  home directory (`scripts/check_release_paths.py`), and local wheel builds remap build paths out of the
  native module.
- **One thread pool** of `min(cores, 8)` threads for every parallel pass, overridable with `SAMYA_THREADS`.
  Results do not depend on the thread count (`docs/concepts/architecture.md`).
- **Command line** `samya` with `capacity`, `capacity-many`, `logistics`, `components`, `benchmark`, `members`,
  `equilibrium`, `fracture`, `lattice`, `elastic`, `elastic-display`, `compare`, `conformance-adapter` and
  `--version`.
- **Conformance kit**: vendored vectors, the reference oracle, a runner and `conformance/adapter.py`. Golden
  vectors C01–C09 and F01–F06 pass.
- **Acceptance gate** against the built wheel (`make acceptance-wheel`), including a virtual environment that
  holds only the wheel and runs both conformance suites offline (INT-RELEASE-AC01).

#### Capacity and allocation

- **Capacity allocation (SAM-CAPACITY).** `samya.allocate_capacity` for one approved fallback route with optional
  shared resources, tri-state measurements with observation time and age, the fixed evaluation order zero
  demand → eligibility → missing measurement → bounds, limiting constraints and conservation.
- **Several fallback routes with shared resources (SAM-RESOURCE, INT-ROUTES).** `allocate_capacity` accepts
  several fallbacks, routes with `uses` (amount per unit of each resource, by stable ID), `cost` with the model's
  `cost_unit`, and rate or concurrency resources. Concurrency resources need an `occupancy_s`; without one the
  call fails with `validation.units`, and a null one is unknown. The answer is the exact integer optimum (most
  units, then lowest cost, then declared route order) by branch and bound with `max_search_nodes`, an LP bound,
  dominance between routes and a greedy starting point. An exhausted budget gives the status
  `resource_limited` with bounds. Results report every constraint with its incidences, the binding ones, and
  per-route eligibility and timeliness. A `deadline_ms` excludes routes whose declared latency upper bounds
  exceed it. With one fallback and no multi-route feature, the single-route path answers. Zero spare capacity
  with unknown shared headroom is `unknown` on both paths.
- **`allocate_capacity_many`**: many single-route problems in one call, from lists or packed int64 columns.
  Results are read column-wise through memoryviews. Rows are sealed in parallel on request, byte-identical to
  the single call.
- **`solve_logistics` (SAM-LOGISTICS)**: on-time delivery on a time-expanded network, solved exactly as
  integer min-cost max-flow (successive shortest paths). Deadlines are inclusive at whole seconds. Vertex
  capacities model shared docks. Ties go by volume, then cost, then `tie_order`. Results record flow
  conservation, on-time and unmet-by-cutoff totals, late arcs and the minimum cut.

#### Geometry and benchmarking

- **`component_counts` (SAM-GEOMETRY)**: components of a distance graph at inclusive or strict thresholds,
  with exact decimals, 0-dimensional persistence and a topology digest that ignores mechanical fields.
- **`component_counts_columns`**: the same result from integer edge columns (NumPy arrays, `array('q')` or
  lists) and scaled-integer or decimal-text distances, without building a graph document.
- **`evaluate_benchmark` (SAM-BENCH)**: paired comparison against a declared baseline. It uses a frozen
  population, a temporal-leakage policy (`reject` gives the error `validation.temporal_leakage`, `exclude`
  turns the unit into an abstention), and coverage and win rate with abstentions kept in the denominator.
  Negative results and the adoption verdict are retained in the report.
- **`samya.compare`** for two allocation or two fracture results, after verifying each `result_sha256`.

#### Mechanics

- **Member mechanics (SAM-MEMBER).** `samya.evaluate_members` evaluates cable, strut and spring laws in 1–3
  dimensions: signed axial force, energy, nodal forces, free residual against a declared tolerance, and support
  reactions. Coincident member endpoints are rejected before any force is computed.
- **Network equilibrium.** `samya.solve_equilibrium` for 1D/2D/3D pin-jointed networks with supports,
  prescribed displacements and nodal loads; cable, strut and spring active sets; statuses `converged`,
  `underdetermined`, `no_load_path` and `resource_limited` (partial state and residuals, never a new fracture).
  Newton on the potential energy with incomplete-Cholesky preconditioned CG (`docs/adr/0002-network-solver.md`).
  Result schema `samya.equilibrium-result/1`.
- **Rupture protocols (SAM-CASCADE)** and **exact parallel fracture (SAM-FRACTURE).** `samya.solve_fracture` with
  batch and sequential-largest-overload protocols, strict or inclusive thresholds, force or extension control,
  exact rational arithmetic, rounds persisted before removal, a load ledger, and an equilibrium-solve budget
  that yields `resource_limited` without asserting new fracture. `record: "events"` keeps only the removed
  members per round.
- **Network fracture cascade.** `samya.solve_fracture(model, NetworkScenario(...))` runs the same protocols on
  networks and lattices (`samya.network-fracture-result/1`) and reproduces the exact engine on F01–F06 written
  as networks. Between rounds, members that can carry no force (dangling members and unloaded parts with no
  support) are pruned and recorded per round with a reason; they are not counted as fractured.
- **Generated lattices.** `samya.lattice/1` (grid or triangulated, seeded strengths), accepted wherever a network
  model is; `samya.build_lattice` and `samya lattice` export the explicit model.
- **Elastic data-space experiment (SAM-ELASTIC).** `samya.run_elastic_experiment` and
  `samya.display_elastic_run`: seeded tracers with conserved weights across duplicated crack vertices, manifest
  run IDs, a zero-crowding control, display-sensitivity results under the same run ID, and an
  inverted-triangle rule (`invalidate` or recorded `exclude_tracers`).

#### Documentation and measurements

- Concepts, guides, reference pages and ADRs under `docs/`; acceptance IDs mapped to tests in
  `docs/traceability.md`; open questions in `docs/open-questions.md`.
- Benchmark scripts and their committed results under `benchmarks/`, summarized in `benchmarks/README.md`,
  including every case where SAMYA is slower than a pure-Python implementation of the same algorithm.

[0.1.0]: https://github.com/Neo-Pragnya/SAMYA/releases/tag/v0.1.0
