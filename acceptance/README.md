# Capability acceptance suite

Behaviour-level checks run against the real `samya` command before a release. Unit tests (`tests/`) prove the
parts; this suite installs the package and uses each capability the way a caller would, then decides whether
the build may ship.

## Run it

```bash
make acceptance          # against the development environment
make acceptance-wheel    # build the wheel, install it alone in a fresh venv, run the suite there (what ships)
```

`make acceptance-wheel` is the specification's `INT-RELEASE-AC01` check for SAMYA: the wheel runs the capacity
and fracture conformance suites and these scenarios with no other package, no network and no credentials.
Reports land in `acceptance/report/` (`acceptance.json`, `summary.md`; git-ignored).

## Layout

| Path | What it is |
| --- | --- |
| `capabilities.yaml` | Capabilities (IDs are the specification's packet IDs), blockers, and the CLI surface |
| `features/NN_*.feature` | Scenarios, tagged `@cap_<id>` (lower case, dashes become underscores) |
| `fixtures/projects/models/` | Model and scenario JSON copied into each scenario's sandbox |
| `harness.py` | Shared steps, sandbox and release gate. A byte-identical copy from Ananke Plexus: change it there |
| `conftest.py` | SAMYA-specific steps |

## The gate

**BLOCK** when a blocker capability fails or has no scenario; **CONDITIONAL** when anything else falls short or
CLI coverage is below `surface_target`; **PROMOTE** otherwise. Steps assert behaviour (exit codes, JSON fields),
never wording that is free to change. Every `@adversarial` scenario (a refused input) sits beside a valid twin.
