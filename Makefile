.PHONY: check-uv install develop fmt fmt-check clippy rust-test deny audit lint format format-check typecheck \
        test coverage traceability conformance spec-conformance verify build build-check wheel dist dist-linux \
        py-compat py-compat-wheel acceptance acceptance-wheel acceptance-dist conformance-wheel scan scan-dist \
        sbom trivy-scan security bench docs-site docs-check clean release-paths-check publish-testpypi publish-pypi \
        docs-figures docs-figures-check examples-check examples-update docs-regen

UV ?= uv
CARGO ?= cargo
# maturin refuses to build while an Anaconda environment is active (CONDA_PREFIX set).
unexport CONDA_PREFIX
export PATH := $(HOME)/.cargo/bin:$(PATH)

VERSION := $(shell sed -n 's/^version = "\(.*\)"/\1/p' Cargo.toml | head -1)
PY_MIN := $(shell sed -n 's/^requires-python = ">=\(.*\)"/\1/p' pyproject.toml | head -1)
# Optional path to a local copy of the specification (it is not part of this repository and CI never needs it).
# When set, the conformance targets also run the specification's own runner (Lab/check_specs.py) against
# conformance/adapter.py. When unset, that step is skipped and only the vendored vectors in conformance/ run.
SPEC_VAULT ?=
PY_DIRS := python tests conformance scripts examples acceptance benchmarks

check-uv:
	@command -v $(UV) >/dev/null || { echo "uv is required: https://docs.astral.sh/uv/"; exit 1; }

# ── Environment ──────────────────────────────────────────────────────────────
# uv sync builds the Rust extension through maturin; [tool.uv] cache-keys rebuild it after Rust edits.
install: check-uv
	$(UV) sync

develop: install

# ── Rust ─────────────────────────────────────────────────────────────────────
fmt:
	$(CARGO) fmt --all

fmt-check:
	$(CARGO) fmt --all --check

clippy:
	$(CARGO) clippy --workspace --all-targets -- -D warnings

rust-test:
	$(CARGO) test --workspace

deny:
	$(CARGO) deny check

audit:
	$(CARGO) audit

# ── Python quality ───────────────────────────────────────────────────────────
lint:
	$(UV) run ruff check $(PY_DIRS)

format:
	$(UV) run ruff format $(PY_DIRS)

format-check:
	$(UV) run ruff format --check $(PY_DIRS)

typecheck:
	$(UV) run mypy

test:
	$(UV) run pytest

coverage:
	$(UV) run pytest --cov=samya --cov-report=term --cov-report=xml --cov-fail-under=85

traceability:
	$(UV) run python scripts/traceability.py --check

# ── Conformance (golden vectors through conformance/adapter.py) ──────────────
conformance:
	$(UV) run python conformance/run.py --suite all
	$(MAKE) spec-conformance PY=.venv/bin/python

PY ?= .venv/bin/python
spec-conformance:
	@if [ -n "$(SPEC_VAULT)" ]; then \
	  test -f "$(SPEC_VAULT)/Lab/check_specs.py" || { echo "SPEC_VAULT=$(SPEC_VAULT) has no Lab/check_specs.py"; exit 1; }; \
	  $(PY) "$(SPEC_VAULT)/Lab/check_specs.py" --suite capacity --adapter conformance/adapter.py && \
	  $(PY) "$(SPEC_VAULT)/Lab/check_specs.py" --suite fracture --adapter conformance/adapter.py; \
	else echo "SPEC_VAULT not set: skipped the external specification runner (the vendored conformance vectors ran)"; fi

verify: fmt-check clippy rust-test deny lint format-check typecheck coverage traceability conformance py-compat \
        wheel py-compat-wheel

# ── Build ────────────────────────────────────────────────────────────────────
# Build-machine paths (the cargo registry, the toolchain, this checkout) would otherwise be embedded in the
# native module's panic locations; map them to neutral prefixes in every wheel build. (maturin's SBOM in the
# wheel still names local paths, so only CI-built wheels are published: see release-paths-check.)
REMAP_PATHS := --remap-path-prefix=$(HOME)/.cargo/registry/src=/cargo-registry \
  --remap-path-prefix=$(HOME)/.rustup=/rustup --remap-path-prefix=$(CURDIR)=/samya
# Delete __pycache__ first or .pyc files end up in the wheel.
build: check-uv
	rm -rf dist
	find python -name __pycache__ -prune -exec rm -rf {} +
	$(UV) run maturin sdist --out dist
	RUSTFLAGS="$(REMAP_PATHS)" $(UV) run maturin build --release --out dist
	ls -lh dist/

build-check: build
	$(UV) run --with twine twine check dist/*

# The host wheel only (used by verify and acceptance).
wheel: check-uv
	find python -name __pycache__ -prune -exec rm -rf {} +
	RUSTFLAGS="$(REMAP_PATHS)" $(UV) run maturin build --release --out dist

# Release set from this machine: sdist + host wheel + manylinux2014 wheels (ESHANA precedent).
dist: build dist-linux

# manylinux2014 x86_64 and aarch64 through zig (ziglang is in the dev dependency group; .venv/bin must be on PATH for it).
dist-linux:
	rustup target add x86_64-unknown-linux-gnu aarch64-unknown-linux-gnu
	PATH="$(CURDIR)/.venv/bin:$$PATH" RUSTFLAGS="$(REMAP_PATHS)" $(UV) run maturin build --release --zig \
	  --target x86_64-unknown-linux-gnu --compatibility manylinux2014 --out dist
	PATH="$(CURDIR)/.venv/bin:$$PATH" RUSTFLAGS="$(REMAP_PATHS)" $(UV) run maturin build --release --zig \
	  --target aarch64-unknown-linux-gnu --compatibility manylinux2014 --out dist

# ── Oldest supported Python ──────────────────────────────────────────────────
py-compat:
	$(UV) run -q --no-project --python $(PY_MIN) python -I scripts/py_compat.py

# The built host wheel on the floor Python, resolved from dist/ only (no index). --no-cache stops uv from
# reusing a cached build of an earlier wheel with the same version number.
py-compat-wheel:
	$(UV) run -q --no-project --isolated --no-cache --python $(PY_MIN) --no-index --find-links dist \
	  --with samya==$(VERSION) python -I scripts/py_compat.py --wheel

# ── Acceptance (capability scenarios + release gate) ─────────────────────────
# See acceptance/README.md. The gate writes acceptance/report/{acceptance.json,summary.md}; BLOCK fails.
ACCEPTANCE_VENV := .acceptance-venv
WHEEL_ONLY_VENV := .wheel-only-venv
ACCEPTANCE_ARGS ?=

acceptance:
	$(UV) run --frozen pytest acceptance -n auto -p no:cacheprovider $(ACCEPTANCE_ARGS)

# What ships: build the host wheel, then test it from clean environments.
acceptance-wheel: wheel
	$(MAKE) acceptance-dist

# dist/ may hold several platform wheels; --no-index --find-links lets the resolver pick this machine's wheel
# instead of `ls -t dist/*.whl | head -1` (see CONTRIBUTING.md).
acceptance-dist: conformance-wheel
	rm -rf $(ACCEPTANCE_VENV)
	$(UV) venv -q --python 3.12 $(ACCEPTANCE_VENV)
	$(UV) pip install -q --no-cache --python $(ACCEPTANCE_VENV)/bin/python --no-index --find-links dist samya==$(VERSION)
	$(UV) pip install -q --python $(ACCEPTANCE_VENV)/bin/python pytest pytest-bdd pytest-xdist pyyaml
	ACCEPTANCE_BIN_DIR=$(CURDIR)/$(ACCEPTANCE_VENV)/bin $(ACCEPTANCE_VENV)/bin/python -m pytest acceptance \
	  -n auto -p no:cacheprovider $(ACCEPTANCE_ARGS)

# INT-RELEASE-AC01: a venv holding nothing but the built wheel runs both conformance suites offline.
conformance-wheel:
	rm -rf $(WHEEL_ONLY_VENV)
	$(UV) venv -q --python 3.12 $(WHEEL_ONLY_VENV)
	$(UV) pip install -q --no-cache --python $(WHEEL_ONLY_VENV)/bin/python --no-index --find-links dist samya==$(VERSION)
	$(UV) pip list --python $(WHEEL_ONLY_VENV)/bin/python
	env -u UV_PUBLISH_TOKEN -u UV_PUBLISH_TOKEN_TESTPYPI $(WHEEL_ONLY_VENV)/bin/python -I -c \
	  "import samya, sys; assert 'site-packages' in samya.__file__, samya.__file__; print('samya', samya.__version__, 'from', samya.__file__)"
	env -u UV_PUBLISH_TOKEN -u UV_PUBLISH_TOKEN_TESTPYPI $(WHEEL_ONLY_VENV)/bin/python conformance/run.py --suite all
	$(MAKE) spec-conformance PY=$(WHEEL_ONLY_VENV)/bin/python

# ── Distribution scan and security ───────────────────────────────────────────
scan: build scan-dist

# scan_dist.py installs each wheel it finds, so scan only this machine's wheel and the sdist (see CONTRIBUTING.md).
HOST_OS := $(shell uname -s | sed 's/Darwin/macosx/; s/Linux/linux/')
HOST_ARCH := $(shell uname -m)
scan-dist:
	rm -rf scan-dist && mkdir -p scan-dist
	cp dist/samya-$(VERSION).tar.gz dist/samya-$(VERSION)-*$(HOST_OS)*_$(HOST_ARCH).whl scan-dist/
	$(UV) run --no-project python scripts/scan_dist.py --dist scan-dist --out scan-report $(SCAN_ARGS)

sbom:
	$(UV) run --with cyclonedx-bom cyclonedx-py environment --output-format json --output-file sbom.cdx.json

trivy-scan:
	trivy fs . --exit-code 1 --severity CRITICAL,HIGH --ignore-unfixed --ignorefile .trivyignore --format table

security: deny audit trivy-scan

# ── Benchmarks ───────────────────────────────────────────────────────────────
bench:
	$(UV) run python benchmarks/bench.py --out benchmarks/results.md

# ── Documentation site (website/: Astro, reads docs/ directly; needs Node 22) ─────────────────────────────────
# SITE_BASE=/SAMYA/ builds the site as GitHub Pages serves it; unset, it is served from /.
docs-site:
	cd website && npm ci && $(if $(SITE_BASE),SITE_BASE=$(SITE_BASE) )npm run build
docs-check: docs-site
	python3 website/scripts/check_site.py website/dist --base $(or $(SITE_BASE),/)
	@grep -q "· $(VERSION)</p>" website/dist/index.html \
	  && echo "landing page shows samya $(VERSION) (from Cargo.toml)" \
	  || { echo "website/dist/index.html does not show samya $(VERSION)"; exit 1; }

# ── Documentation figures, walkthroughs and examples (scripts/docs_figures/README.md) ─────────────────────────
# Every figure, terminal walkthrough, explainer data file and example output is generated from real runs of the
# package. The *-check targets regenerate in memory and fail on any difference (tests/test_docs_figures.py runs
# them in CI). DOCS_PY must be a Python where `import samya` works: the project venv by default, or for example
# DOCS_PY=/path/to/venv/bin/python with the released wheel installed.
DOCS_PY ?= $(UV) run python
docs-figures:
	$(DOCS_PY) scripts/docs_figures/build.py
docs-figures-check:
	$(DOCS_PY) scripts/docs_figures/build.py --check
examples-check:
	$(DOCS_PY) scripts/docs_figures/examples_check.py
examples-update:
	$(DOCS_PY) scripts/docs_figures/examples_check.py --update

# After a code change (a merge, a version bump): regenerate every example output, walkthrough, figure and explainer
# data file from the package built from this tree, carry changed digests into the prose, then run both checks.
# Examples first: the compare walkthrough and check_seal.py read saved example outputs. Review the diff after.
docs-regen:
	$(DOCS_PY) scripts/docs_figures/examples_check.py --update
	$(DOCS_PY) scripts/docs_figures/build.py --update-flows
	$(DOCS_PY) scripts/docs_figures/examples_check.py
	$(DOCS_PY) scripts/docs_figures/build.py --check

clean:
	rm -rf build dist .pytest_cache .mypy_cache .ruff_cache htmlcov coverage.xml .coverage scan-report scan-dist \
	  $(ACCEPTANCE_VENV) $(WHEEL_ONLY_VENV) acceptance/report

# ── Publishing (run by the release owner, never by CI on its own) ────────────
# Reads only the one token line from .env and uploads only this version's files.
# Only CI-built artifacts are published: a locally built wheel embeds this machine's paths in its SBOM, so the
# upload is refused when any wheel in dist/ contains the home directory (scripts/check_release_paths.py).
release-paths-check:
	$(UV) run --no-project python scripts/check_release_paths.py dist/samya-$(VERSION)*

publish-testpypi: release-paths-check py-compat-wheel
	@set -a; eval "$$(grep -E '^UV_PUBLISH_TOKEN_TESTPYPI=' .env)"; set +a; \
	  $(UV) publish --publish-url https://test.pypi.org/legacy/ --token "$$UV_PUBLISH_TOKEN_TESTPYPI" dist/samya-$(VERSION)*

publish-pypi: release-paths-check py-compat-wheel
	@set -a; eval "$$(grep -E '^UV_PUBLISH_TOKEN=' .env)"; set +a; \
	  $(UV) publish --token "$$UV_PUBLISH_TOKEN" dist/samya-$(VERSION)*
