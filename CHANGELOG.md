# Changelog

All notable changes to SAMYA are documented here.

Format: [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) — [SemVer](https://semver.org/).

---

## [Unreleased]

<!-- --- mechanics (Stage B) --- -->
### Added

- **Network equilibrium.** `samya.solve_equilibrium` (CLI `samya equilibrium`) for 1D/2D/3D pin-jointed networks
  with supports, prescribed displacements and nodal loads; cable, strut and spring active sets; statuses
  `converged`, `underdetermined`, `no_load_path` and `resource_limited` (partial state and residuals, never a
  new fracture). Newton on the potential energy with incomplete-Cholesky preconditioned CG
  (`docs/adr/0002-network-solver.md`). Result schema `samya.equilibrium-result/1`.
- **Network fracture cascade.** `samya.solve_fracture(model, NetworkScenario(...))` runs batch or sequential
  protocols on networks and lattices (`samya.network-fracture-result/1`); it reproduces the exact engine on
  F01–F06 written as networks. SAM-CASCADE-AC04 is now also exercised through the public API with the network
  solver's own iteration limit.
- **Generated lattices.** `samya.lattice/1` (grid or triangulated, seeded strengths), accepted wherever a network
  model is; `samya.build_lattice` / `samya lattice` export the explicit model.
- **Elastic data-space experiment (SAM-ELASTIC AC01–AC04).** `samya.run_elastic_experiment` /
  `samya elastic` and `samya.display_elastic_run` / `samya elastic-display`: seeded tracers with conserved
  weights across duplicated crack vertices, manifest run IDs, a zero-crowding control, display-sensitivity
  results under the same run ID, and an inverted-triangle rule (`invalidate` or recorded `exclude_tracers`).
- **`record: "events"`** for fracture results: only removed members per round.
- `benchmarks/mechanics.py` and `benchmarks/mechanics-results.md`.

### Changed

- **Exact parallel fracture is faster** with byte-identical results: scaled machine integers with a big-integer
  fallback, a sorted threshold order (pointer for batch, tournament tree for sequential), records rendered once
  in parallel, hardware SHA-256 on arm64, and lazily decoded rounds in Python
  (`docs/concepts/exact-fracture-performance.md`).
- JSON floats are parsed with correct rounding, so a float result read back verifies against its seal.

---

## [0.1.0] — unreleased

### Added

- **Rust core with a thin Python package.** `samya-core` holds all domain logic (`forbid(unsafe_code)`); the PyO3
  module `samya._native` exposes one JSON-text function with the GIL released. Python 3.11+ (abi3), no runtime
  dependencies. The decision to start in Rust is recorded in `docs/adr/0001-rust-core.md`.
- **Capacity allocation (SAM-CAPACITY).** `samya.allocate_capacity` for one approved fallback route with optional
  shared resources, tri-state measurements with observation time and age, the fixed evaluation order zero
  demand → eligibility → missing measurement → bounds, limiting constraints and conservation. Golden vectors
  C01–C09 pass (`tests/test_oracle.py`, `conformance/run.py`).
- **Member mechanics (SAM-MEMBER).** `samya.evaluate_members` evaluates cable, strut and spring laws in 1–3
  dimensions: signed axial force, energy, nodal forces, free residual against a declared tolerance, and support
  reactions. Coincident member endpoints are rejected before any force is computed.
- **Rupture protocols (SAM-CASCADE)** and **exact parallel fracture (SAM-FRACTURE).** `samya.solve_fracture` with
  batch and sequential-largest-overload protocols, strict or inclusive thresholds, force or extension control,
  rounds persisted before removal, a load ledger, and an equilibrium-solve budget that yields `resource_limited`
  without asserting new fracture. Golden vectors F01–F06 pass.
- **`samya.compare`** for two allocation or two fracture results, after verifying each `result_sha256`.
- **`samya` command line** (`capacity`, `fracture`, `members`, `compare`, `conformance-adapter`, `--version`).
- **Conformance kit**: vendored vectors, the reference oracle, a runner and `conformance/adapter.py`.
- **Acceptance gate** against the built wheel (`make acceptance-wheel`), including a venv that holds only the wheel
  and runs both conformance suites offline (INT-RELEASE-AC01).
- **Benchmarks** comparing the Rust core with the pure-Python reference (`benchmarks/results.md`).

<!-- discrete (Stage B) -->
### Added: discrete solvers (Stage B)

- **Several fallback routes with shared resources (SAM-RESOURCE, INT-ROUTES).** `allocate_capacity` accepts
  several fallbacks, routes with `uses` (amount per unit of each resource, by stable ID), `cost` with the model's
  `cost_unit`, and rate or concurrency resources. Concurrency resources need an `occupancy_s`; without one the
  call fails with `validation.units`, and a null one is unknown. The answer is the exact integer optimum (most
  units, then lowest cost, then declared route order) by branch and bound with `max_search_nodes`. An
  exhausted budget gives the new status `resource_limited` with bounds. Results report every constraint with
  its incidences, the binding ones, and per-route eligibility and timeliness. Ineligible routes have no
  variable. A `deadline_ms` excludes routes whose declared latency upper bounds exceed it. With one fallback and
  no new feature, the Stage A path and its results are unchanged.
- **`allocate_capacity_many`**: many single-route problems in one call, from lists or packed int64 columns.
  Results are read column-wise through memoryviews. Rows are sealed in parallel on request, byte-identical to
  the single call.
- **`solve_logistics` (SAM-LOGISTICS)**: on-time delivery on a time-expanded network, solved exactly as
  integer min-cost max-flow (successive shortest paths). Deadlines are inclusive at whole seconds. Vertex
  capacities model shared docks. Ties go by volume, then cost, then `tie_order`. Results record flow
  conservation, on-time and unmet-by-cutoff totals, late arcs and the minimum cut.
- **`component_counts` (SAM-GEOMETRY)**: components of a distance graph at inclusive or strict thresholds,
  with exact decimals, 0-dimensional persistence and a topology digest that ignores mechanical fields.
- **`evaluate_benchmark` (SAM-BENCH)**: paired comparison against a declared baseline. It uses a frozen
  population, a temporal-leakage policy (`reject` gives the new error `validation.temporal_leakage`, `exclude`
  turns the unit into an abstention), and coverage and win rate with abstentions kept in the denominator.
  Negative results and the adoption verdict are retained in the report.
- **Command line**: `samya capacity-many`, `samya logistics`, `samya components` and `samya benchmark`.
- **Faster single capacity call**: canonical JSON and the seal are written in one pass. In
  `benchmarks/discrete-results.md`, `run_conformance` went from 22.8 to 18.4 µs per problem and the typed
  `allocate_capacity` from 72.6 to 37.9 µs, at 10^5 problems. The same file records the targets this misses.

### Changed: discrete solvers (Stage B)

- Two or more `fallback_routes` no longer raise `unsupported.feature`; they use the multi-route solver.
