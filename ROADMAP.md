# Roadmap

Work planned after 0.1.0. Nothing here is promised for a particular release; items move into the changelog when
they ship with tests and, where speed is involved, committed measurements.

## Integrations with other tools

- Read and write models in formats other tools already produce: graph exchange formats (GraphML, edge-list
  CSV), NumPy and Arrow columns for every column-shaped input, and finite-element style node and element
  tables for networks.
- Adapters that turn a monitoring or inventory export into a `samya.capacity-model/1` document offline, so a
  model can be rebuilt from data the user already holds. SAMYA itself stays offline and holds no credentials.
- A result viewer that renders sealed results (event history, binding constraints, per-round forces) without
  re-running the solver, and verifies each seal before it draws anything.

## Dynamic fracture

- The cascade is quasi-static: each round is a new equilibrium. A dynamic variant would integrate motion in
  time after a member breaks (explicit or implicit time stepping with damping), so load can overshoot and
  break members a static cascade keeps.
- Open points: the time-step rule, how to record a run so it reproduces bit for bit, and which statuses apply
  when an integration does not settle.

## Alternate strength laws

- Today a member breaks when its working force passes one strength value. Planned: strain-based limits,
  strength that depends on load duration or cycle count (fatigue), and seeded statistical strengths beyond the
  uniform range lattices use now (for example Weibull).
- Each law needs a stated threshold rule, the same exact-or-banded comparison the current rule has, and golden
  vectors before it is offered.

## An npm / WebAssembly build

- `samya-core` has no I/O and no unsafe code, so it can compile to WebAssembly. A package for Node and browsers
  would expose the same JSON-text entry point and return byte-identical sealed results.
- Open points: thread-pool behaviour without shared memory (a single-threaded fallback gives the same bytes),
  and binary size.

## crates.io publication of samya-core

- Publish `samya-core` so Rust programs can call the solvers directly. Before that: a reviewed public Rust API
  (the crate's public surface was shaped for the Python binding), semver rules for the crate separate from the Python
  package, and documentation examples that compile.

## Next schema major

Changes that alter schemas, seals or public Python names, held for the next major version
([open questions](docs/open-questions.md#future-work-for-the-next-schema-major)):

- A logistics delivery that states a demand of its own (a new `samya.shipment-scenario` major), so that
  `complete` can mean every order was filled while some supply stays where it is.
- One spelling for unit suffixes: the Python names that spell newtons and joules in lower case (`reaction_n`,
  `total_energy_j`, ...) take the JSON keys' SI spelling (`reaction_N`, `total_energy_J`). The full list is in
  [the Python API reference](docs/reference/python-api.md#field-names).

## Known limits carried forward

- Network cascades on large lattices that tear apart often end `resource_limited`: pruning removes members
  that can carry no force, but collective mechanisms remain (`docs/open-questions.md`).
- The multi-route search proves optimality up to about 16–20 routes within the default node budget
  (`benchmarks/search-results.md`).
- Further open questions are listed in `docs/open-questions.md`.
