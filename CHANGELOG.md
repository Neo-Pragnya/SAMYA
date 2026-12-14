# Changelog

All notable changes to SAMYA are documented here.

Format: [Keep a Changelog](https://keepachangelog.com/en/1.1.0/). Versioning: [SemVer](https://semver.org/).

## [0.1.2] - 2026-12-14

The owner's decisions on the open questions, and the command line's memory on very large results. Every answer is
unchanged: all golden vectors and existing tests pass as they were. As in every release, `solver.version` in each
result now reads `0.1.2`, so result digests (`result_sha256`, and the elastic `run_id`) differ from 0.1.1's for the
same input; `input_sha256` and the other input digests do not.

### Fixed

- **The command line holds about one copy of a large result.** Before: every subcommand parsed the whole result into
  Python objects and wrote it again, 17 to 27 times the output in peak memory for outputs of 100 MB and more
  (`samya fracture` printing 520 MB took 13.2 GB; `samya capacity-many` printing 500 MB took 8.4 GB). After: the
  command line writes the core's own text a piece at a time, and the core hands over the exact engine's rounds and
  a sealed batch's rows without parsing them again: 0.84 GB and 1.08 GB for the same two runs, and faster
  (4.2 s instead of 8.7 s, 3.5 s instead of 7.4 s); ordinary outputs of 1 kB to 1 MB take as long as before or less. The printed bytes are the same, with and without `--indent`.
  `samya lattice`, `elastic`, `elastic-display`, `members` and `compare` gain less: the core still builds those
  results as a JSON tree (`samya lattice` printing 104 MB: 1.99 GB before, 1.49 GB after). Measurements:
  `docs/concepts/resource-use.md`.
- **The command line and the conformance adapter read strings with escapes.** Before: their nesting check counted
  characters inside strings, so valid input whose strings held an escape (`\t`, `\n`, `\"`, `\\`, `\uXXXX`, such
  as a `model_id` of "café" written by `json.dumps`) could be refused with `validation.invalid_json`, "nested more
  than 128 deep". A string holding `[` or `{` could also count as depth. After: strings are set aside first and
  only arrays and objects count, so that input reaches the core and is answered for what it is. The check also
  undercounted documents that alternate arrays and objects, by two levels per pass: a document 200 levels deep got
  past it and was refused by the core's parser with a different message ("recursion limit exceeded"). Now every
  level counts, and every document deeper than 128 levels gets "nested more than 128 deep". The Python API never
  used this check: it writes the request with `json.dumps` and hands the text to the core, whose parser counts
  arrays and objects only.

### Changed

- **`execute_parts` in the core also splits a sealed `allocate_capacity_many` result.** Before: it returned the
  batch whole. After: the envelope's result lacks `results`, and the second item holds the sealed rows as texts
  of whole rows joined by commas; `"[" + texts.join(",") + "]"` is the `results` member. Only the command line
  uses this path for batches; `samya.allocate_capacity_many` is unchanged.

### Documentation

- **Seven questions for the specification owner are decided (2026-12-14)** and moved to a "Decided" section of
  `docs/open-questions.md`, each with its reason. All seven confirm 0.1's behaviour: "largest overload" is
  absolute (`force − strength`); zero spare capacity is `partial`; the threshold band for floating-point network
  forces stays; a digest is taken over the document as written; `win_rate` stays on the compared units;
  logistics accounting stays against the supply; and for logistics unknowns that cannot change the on-time total
  the plan stays the one that works whatever the unknowns are.
- **One digest per meaning**: `examples/mechanics/digests_as_written.py` now also writes the defaults out before
  hashing and shows two such documents with the same digest and the same `input_sha256`.
- **Rates over the population**: `docs/concepts/benchmark-protocol.md` and the new checked example
  `examples/mechanics/population_rates.py` show `win_rate` beside `counts.wins / counts.population` and
  `counts.abstained / counts.population`.
- **Field names**: the naming convention (a unit suffix is the unit's SI symbol, `reaction_N`) is stated in
  `docs/reference/schemas.md` and `docs/reference/python-api.md`, with every Python name that departs from it
  (17 names on 7 classes, such as `Tolerance.absolute_n` beside `NetworkScenario.threshold_band_N`). No name
  changes in 0.1; the renames and a logistics delivery with its own demand are listed as work for the next
  schema major (`docs/open-questions.md`, `ROADMAP.md`).
- **SAMYA inside Ananke Plexus**: the recorded Plexus output is from `ananke-plexus 0.3.47` with `samya 0.1.2`.

## [0.1.1] - 2026-12-14

A patch release from the 0.1.0 review. Every result inside 0.1.0's limits keeps its bytes: all golden vectors
and existing tests pass unchanged, except the deliberate changes listed under Changed.

### Added

- **Work budgets on three paths that had none.** The exact fracture run reads `budget.max_denominator_digits`
  (default 20,000) and `budget.max_scaled_digits` (default 100,000,000) from the load scenario
  (`LoadScenario(max_denominator_digits=..., max_scaled_digits=...)`); when the big-integer run would exceed
  either, it stops `resource_limited` before the first equilibrium solve with `diagnostics.digit_budget`
  naming the limit and the digits reached. Logistics reads `max_flow_work` (default 100,000,000;
  `ShipmentScenario(max_flow_work=...)`), shared by the pessimistic and optimistic flow solves. A value of 0
  for any of these keys is `validation.domain`. The costed multi-route search already had `max_search_nodes`;
  a test now pins it on a search that grows with demand. Measured: 50 members with long denominators took
  115 s and now stop in 0.05 s; 20,000 logistics arcs took 52 s and now stop in 3.1 s.
- **`.github/workflows/wheels.yml`** (reusable, and runnable by hand) builds the sdist and the five abi3 wheels
  from the lock file. It installs each wheel into a clean environment on its own platform (Linux aarch64 on a
  native arm64 runner), then runs `scripts/py_compat.py --wheel` on Python 3.11 and the conformance vectors
  on 3.12. A wheel that does not import fails the build. `release-pypi.yml` and `release-testpypi.yml` call it.
- **Dependabot holds `num-bigint` below 0.5.** num-rational 0.4.2, the latest release, still requires
  num-bigint 0.4.

### Changed

- **Schema names take only `samya.<kind>/<major>`.** Before: `/1.4`, `/1.x`, `/1.` and `/01` were read as
  major 1 and accepted, and a major too large for 64 bits was `validation.schema`. After: those spellings are
  `validation.schema`, and any decimal major other than 1, however large, is `unsupported.schema_version`.
- **Logistics can now return `resource_limited`.** Before: every solve ran to the end, whatever it cost. After:
  a solve that exceeds `max_flow_work` returns `status: "resource_limited"`, `decided_by: "work_budget"`, null
  plan fields, `bounds` with the flow reached and the total supply, a top-level
  `budget: {max_flow_work, work_done}` (present only on a limited result) and the unknowns in
  `missing_inputs`. Results that finish within the default budget are byte-identical.
- **Exact fracture can stop on its digit budget.** Before: the big-integer run had no limit. After: a run
  past either digit budget is `resource_limited` (see Added). In every fracture result's `diagnostics`, the
  key `digit_budget` sits between `backend` and `equilibrium_solves` and is written only on a digit stop.
  `pending_active` and `reason` are now written for both kinds of stop.
- **Malformed documents and arguments raise `ValidationError`.** Before: `from_dict()` on a malformed
  document, or a public function given an argument of the wrong type, raised a bare `KeyError`, `TypeError`,
  `ValueError` or `AttributeError` (207 such cases in the review probe). After: `ValidationError`, code
  `validation.field` unless a more specific code applies, with `path` naming the argument (`/model`,
  `/scenario`, `/columns/<name>`) and `details.exception` naming the exception replaced.
  `docs/reference/python-api.md` states the rule.
- **`repr()` never raises.** Before: `repr()` of an object that held an integer longer than Python's
  integer-to-text limit raised `ValueError`. After: such integers and fractions are shown as
  `<integer of about N digits>`; every other `repr()` is unchanged.
- **The native batch call returns the sealed text in pieces.** Before: `_native.capacity_batch` returned
  `sealed` as one `bytes`. After: it returns a `list[bytes]` of pieces of at most 8,192 rows. `CapacityBatch`
  joins them on demand, so its public behaviour and every sealed row are byte-identical. Peak memory for
  10^6 sealed rows fell from 3.73 GB to 1.27 GB (`/usr/bin/time -l`).
- **A tighter multi-route upper bound.** Before: a route whose capacity was known but whose `used` was unknown
  counted as able to carry the whole demand in `bounds.recovered_at_most`. After: it counts as carrying at most
  its capacity (`used` is never negative). This changes `bounds.recovered_at_most`, and `search.nodes`, which
  adds the optimistic solve's nodes, in `unknown` and `resource_limited` multi-route results with such a route.
  Statuses are unchanged. A brute-force comparison over 4,000 random cases found no difference from the exact
  optimum with every unknown at its most.
- **The development tools are a dependency group.** Before: `pyproject.toml` declared them as the `dev` extra,
  so the published metadata listed `Provides-Extra: dev` and its `Requires-Dist` lines. After:
  `[dependency-groups] dev`, so the wheel and sdist metadata list no extra and no `Requires-Dist`.
  `make install` runs `uv sync`, which installs the group.
- **A multi-route search whose bounds prove its answer is decided.** Before: whenever `max_search_nodes` ran
  out the status was `resource_limited`, even when the search had already reached an allocation whose total
  equalled the upper bound (for example two routes with spare 14 and 10, demand 30, budget 2: bounds 24 to 24).
  After: if the search itself reached the incumbent, its total equals the root upper bound, and its cost equals
  the least cost of that total within the routes' own limits, the incumbent is the optimum, ties included, and
  the status is `complete` or `partial` with `decided_by: "proved_by_bounds"` (a new value) and
  `search.exhausted: true`. With unknown inputs, the optimistic solve then counts as finished when its own total
  equals its bound, so such a result can be `unknown` instead of `resource_limited`. Equal bounds alone do not
  qualify: they prove the total, not the cost or the route order. Only results that were `resource_limited` can
  change. A brute-force comparison found no difference in 48,000 budget-limited runs (2,779 of them proved by
  bounds), nor against the full-budget answer for budgets 1 to 6 on 4,000 random cases with unknown inputs.
- **`search.nodes` stops at the budget.** Before: the node that found the budget spent was counted, so an
  exhausted search reported `max_search_nodes + 1` nodes for that solve. After: the search stops before that
  node and reports at most `max_search_nodes` per solve. The budget applies to each solve: with an unknown input
  there are two, and `nodes` is their sum (at most twice the budget). Only results whose search ran out change
  (`resource_limited`, and the results above that are now proved by bounds): `search.nodes` is one lower per
  exhausted solve. Which nodes run, and every other field, are unchanged.
- **The command-line error object follows its documented shape.** Before: `message` repeated the code and the
  path (`"validation.negative_quantity: must be a nonnegative integer, found -50 (at /model/routes/0/capacity)"`),
  an unreadable file's message was the operating system's text with its errno (`"[Errno 2] No such file or
  directory: 'x.json'"`), and `--indent` was ignored. After: `message` is the same sentence as the Python
  exception's `message` (`"must be a nonnegative integer, found -50"`), an unreadable file gives
  `"cannot read 'x.json': No such file or directory"` (code `io`, empty `path`), and `--indent` applies to the
  error object too. `code`, `path` and the exit status 2 are unchanged.
- **A benchmark abstention cannot turn the verdict to `adopt` by itself.** Before: under the default
  `missing_data_rule: abstain` with no `min_coverage`, the checks were judged on the compared units only, so a
  candidate that abstained on its one losing unit (nine gains of 1, the tenth abstained instead of losing 20)
  was adopted (aggregate 9), while the same candidate with the loss was not (aggregate −11). After: such a rule
  needs every unit compared; while a unit abstains or is missing, `adoption.checks` ends with an implied
  `{"rule": "min_coverage", "required": "1/1", "observed": "9/10", "met": false, "declared": false}` and the
  verdict is `retain_baseline`. Only reports with abstained or missing units, under `abstain`, without a
  declared `min_coverage` change. A declared `min_coverage`, and `fall_back_to_baseline` (abstained units count
  as improvement 0), behave as before.

### Fixed

- **Geometry vertex index.** It used a fixed, invertible hash, so crafted vertex names made lookups quadratic
  (10,000 names: 1.12 s, against 43 ms for ordinary names). It now uses the standard library's keyed hasher.
  Output is unchanged.
- **Elastic experiment.** A sample point far outside the mesh overflowed an integer in the cell lookup, which
  panicked in a debug build. Such a point is now discarded like any other point outside the mesh. Output is
  unchanged for every point 0.1.0 handled.
- **`CapacityBatch.sealed_json` on an unsealed batch** wrote the row with Python's `json.dumps`. It now returns
  the core's canonical text, the same writer as a sealed batch and `allocate_capacity`, so the two cannot drift
  apart. The bytes are the same as before (capacity results hold no floats).
- **Documentation of three behaviours that read as wrong** (behaviour unchanged, now pinned by tests):
  logistics `complete` means every unit of supply arrived on time, and a delivery's `quantity` is a cap, not a
  demand, so a filled order with stock left at its origin is `partial`; a logistics result with unresolved
  unknowns reports the plan and cost that work with every unknown at 0, not the least cost; a route with `used`
  above `capacity` has spare 0 and an assumption saying so. See `docs/concepts/logistics.md`,
  `docs/concepts/results-and-statuses.md` and `docs/open-questions.md` (decisions 10 to 12, and two questions
  for the specification owner).
- **Elastic run: `recovery.excluded_mass` is `0.0`, not `-0.0`, when nothing is excluded.** The empty
  floating-point sum is `-0.0`, which the sealed text spelled with its sign. Changed bytes: every elastic run
  that excludes no tracer (`"excluded_mass":-0.0` → `"excluded_mass":0.0`; its `result_sha256` changes, and so
  does `run_result_sha256` in a display of it; `run_id` does not). Runs saved by 0.1.0 still verify (the canonical writer is unchanged), and no golden
  vector holds a float. Other float fields can still be `-0.0` where arithmetic gives it (for example the
  reaction at an unloaded support); it equals 0.
- **Exact-engine enum fields written as text.** `LoadScenario(record="events")` (and a text `protocol`,
  `overload_rule`, control `mode`, member `law` or model `topology`) raised a bare `AttributeError` from
  `to_dict()`; solving already raised `ValidationError` in 0.1.1. These fields now accept their wire text like
  the enum member, as the network classes already did, and an unknown text raises `ValidationError`
  (`validation.field`, path such as `/scenario/record`), as `docs/reference/python-api.md` states.
- **`docs/open-questions.md` records the mechanics and benchmark behaviours that surprised readers**: the
  benchmark win rate's denominator, floating-point mass sums and `-0.0`, what `active_set` means, the two
  engines' different `state` types and `unmet` signs, an `underdetermined` round inside an `equilibrium`
  cascade, the missing `ElasticExperiment.from_dict`, cables pressed against their supports, and digests of
  documents with defaults written out (a question for the specification owner).
- **Release downloads.** The release workflows downloaded every artifact of the run into `dist/`, acceptance
  and scan reports included. They now download only the `wheels-*` artifacts.

### Documentation

- **A mechanics track** (`docs/mechanics/`, nine pages and a glossary of mechanics words) from a rope of strands
  to network fracture, elastic experiments, piece counting, measured speed and every budget. New concept pages
  for network fracture and exact fracture, and a worked case of load redistribution across parallel supports.
- **Figures, terminal walkthroughs and explainer data are generated from real runs** of the package
  (`scripts/docs_figures/`). On the learn, mechanics and applications pages every code and output block is
  quoted from a script under `examples/` whose output is committed, or marked `not-run` with the reason. `make docs-figures-check` and
  `make examples-check` regenerate in memory and fail on any difference; `make docs-regen` regenerates
  everything after a code change and carries changed digests into the prose. A digest shown in the docs must
  appear in a generated file, so a digest typed by hand fails the check.
- **The site shows the version from `Cargo.toml`**, and `make docs-check` fails if the landing page shows another.
  The landing page figures are recounted by `tests/test_docs_site.py`.
- **The 0.1.1 behaviour is described with checked examples**: the digit, flow-work and search budgets,
  `proved_by_bounds`, the bare CLI error message, the implied `min_coverage` check, `record` given as text, and
  the measured size of fracture records, with a warning that the command line needs far more memory than the
  result for very large cascades.
- **README images use absolute URLs** so they render on PyPI as well as on GitHub. The first-run page installs
  with `pip install --quiet samya`, so its captured output does not depend on the release.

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

[0.1.2]: https://github.com/Neo-Pragnya/SAMYA/releases/tag/v0.1.2
[0.1.1]: https://github.com/Neo-Pragnya/SAMYA/releases/tag/v0.1.1
[0.1.0]: https://github.com/Neo-Pragnya/SAMYA/releases/tag/v0.1.0
