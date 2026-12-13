# Release

The version lives in `Cargo.toml` (`[workspace.package] version`) only; `pyproject.toml` reads it
(`dynamic = ["version"]`).

## Before a release

1. Update `CHANGELOG.md` and the version in `Cargo.toml`; run `cargo update -w`.
2. `make verify SPEC_VAULT=<path to the specification vault>` (also runs the specification's own runner).
3. `make acceptance-wheel`: a venv holding only the built wheel runs both conformance suites, then the Gherkin
   scenarios and the release gate (must say PROMOTE).
4. `make dist`: sdist, host wheel and manylinux2014 x86_64 and aarch64 wheels (cross-built with zig), for
   testing only: these local files are never uploaded.
5. `make scan` (needs the scanners listed in `scripts/scan_dist.py`).

## Publishing

Releases are published from CI-built artifacts only, never from local builds: a wheel built on a developer
machine embeds that machine's paths (under the home directory) in maturin's SBOM, `*.dist-info/sboms/*.json`.
The local wheel targets map the build paths out of the native module (`--remap-path-prefix`), but not out of
the SBOM.

- **By hand (only when the workflow cannot publish).** Download the workflow's artifacts into an emptied
  `dist/`, then run `make publish-pypi`. It first runs `scripts/check_release_paths.py`, which refuses the
  upload when any wheel in `dist/` contains the local home directory, then reads only the `UV_PUBLISH_TOKEN`
  line from the untracked `.env` and uploads `dist/samya-<version>*`. `make publish-testpypi` does the same
  for TestPyPI with `UV_PUBLISH_TOKEN_TESTPYPI`.
- **From CI.** Pushing a tag `vX.Y.Z` runs `.github/workflows/release-pypi.yml`: the tag must equal the Cargo
  version; `make verify`; wheels for manylinux2014 x86_64 and aarch64, macOS arm64 and x86_64 and Windows
  x86_64, plus the sdist; acceptance on the exact files; distribution scan; Trivy; provenance attestation;
  publish with OIDC Trusted Publishing, falling back to a `UV_PUBLISH_TOKEN` or `PYPI_API_TOKEN` secret on the
  `pypi` environment. If the version is already on PyPI the build and publish are skipped and only the GitHub
  Release is created.

To set up Trusted Publishing, add a publisher on PyPI for this repository, workflow `release-pypi.yml`,
environment `pypi` (and `release-testpypi.yml`, environment `testpypi`, on TestPyPI).
