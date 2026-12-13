# Security findings

How security scans are run and how findings are handled. Report vulnerabilities as described in
[SECURITY.md](../../SECURITY.md).

| Check | Where | Blocks |
|---|---|---|
| `cargo deny check` (licences, advisories, bans, sources; `deny.toml`) | `make verify`, CI security | yes |
| `cargo audit` (RustSec) | `make audit`, CI security | yes |
| Trivy filesystem scan, CRITICAL and HIGH with a fix | `make trivy-scan`, CI security and release | yes |
| gitleaks over git history | CI security | yes |
| Distribution scan of the wheel and sdist (`scripts/scan_dist.py`) | `make scan`, release | yes |
| pip-audit of the development environment | CI security | yes |

The installed package has no Python runtime dependencies; its Rust dependencies are compiled in and covered by
`cargo deny` and `cargo audit`.

## Handling a finding

1. Reproduce it locally with the same tool and version as CI.
2. Fix it by upgrading or removing the dependency where possible.
3. If it does not apply, add a suppression with a reason and a review date: `deny.toml` (`[advisories] ignore`),
   `.trivyignore`, `.gitleaks.toml` or `.scan-dist.toml`. Never suppress a finding to get a release out
   without writing down why it does not apply.
4. Note the change in `CHANGELOG.md` under Security.
