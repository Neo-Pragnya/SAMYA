# Contributing

Read [AGENTS.md](AGENTS.md) first: it sets what SAMYA owns and what it never does.

1. `make install` (uv builds the Rust extension through maturin; you need a stable Rust toolchain). Then make your
   change with tests: domain logic goes in `crates/samya-core` with Rust tests beside it; the Python layer only
   converts types.
2. `make verify` must pass: cargo fmt, clippy `-D warnings`, cargo test, cargo deny, ruff, ruff format, strict
   mypy, pytest with the 85% coverage floor, the traceability check, the conformance vectors, and the built wheel
   on the oldest supported Python (3.11).
3. If you change user-facing behaviour, add or update a scenario in `acceptance/features/` and run
   `make acceptance-wheel`. The gate must not say BLOCK.
4. If you add an acceptance ID, give its test a docstring that starts with the ID and a `Not proven:` paragraph,
   then run `python scripts/traceability.py`.
5. Update `CHANGELOG.md` under *Unreleased*.
6. Releases are published from CI-built artifacts only (the release workflow's wheels and sdist), never from
   local builds: a local build embeds this machine's paths in the wheel's SBOM. `make publish-pypi` and
   `make publish-testpypi` refuse such a wheel (`scripts/check_release_paths.py`).

Commits use [Conventional Commits](https://www.conventionalcommits.org/) (`feat:`, `fix:`, `docs:`…).

## How this repo adapts the house Python standard to maturin

- The build backend is maturin, not hatchling. The version has one source, `[workspace.package] version` in
  `Cargo.toml`; `pyproject.toml` declares it dynamic and `samya.__version__` comes from the native module
  (`tests/test_packaging.py` asserts they agree).
- Python sources live in `python/samya` (`python-source = "python"`), so lint and type paths name `python`, not
  `src`. The native module has a hand-written stub, `python/samya/_native.pyi`.
- `[tool.uv] cache-keys` lists the Rust sources so `uv sync` rebuilds the extension after a Rust edit.
- `dist/` can hold several platform wheels. `make acceptance-dist`, `make conformance-wheel` and
  `make py-compat-wheel` install with `--no-index --find-links dist samya==<version>` so the resolver picks this
  machine's wheel, and `make scan-dist` copies only the host wheel and the sdist before calling the shared
  `scripts/scan_dist.py`. The shared copies (`scripts/scan_dist.py`, `scripts/prepush_scan.py`,
  `acceptance/harness.py`) are byte-identical to Ananke Plexus and are not edited here.
- Rust dependencies are invisible to pip-audit, so `cargo deny check` (and `cargo audit` in `make security`) gate
  them.
