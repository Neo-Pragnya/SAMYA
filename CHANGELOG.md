# Changelog

All notable changes to SAMYA are documented here.

Format: [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) — [SemVer](https://semver.org/).

---

## [Unreleased]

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
