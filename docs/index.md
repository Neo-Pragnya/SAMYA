# SAMYA documentation

SAMYA computes how a system redistributes load when part of it is lost or overloaded, and says plainly when it
cannot decide. Its solvers share one core written in Rust:

- **Capacity and allocation**: how much displaced demand one or several fallback routes can absorb under shared
  limits (`allocate_capacity`, `allocate_capacity_many`), and on-time delivery on a time-expanded network
  (`solve_logistics`).
- **Geometry and benchmarking**: component counts and persistence of a distance graph (`component_counts`,
  `component_counts_columns`), and paired comparison against a declared baseline (`evaluate_benchmark`).
- **Mechanics**: member forces for a given configuration (`evaluate_members`), static equilibrium of networks
  (`solve_equilibrium`), fracture cascades of parallel members and networks (`solve_fracture`), and the elastic
  data-space experiment (`run_elastic_experiment`).

Every result is versioned (`samya.<kind>/1`), carries the digests of its inputs and its own `result_sha256`,
and verifies against its seal. Allocation and fracture results can also be compared with another result of
the same kind (`compare`).

## Start here

![Two real runs of the guide-mirror case. The mirror serves 50 reads/min at most and already carries 35. With 30 reads/min of new demand, 15 are recovered and 15 are unmet: partial. With 10, all 10 are recovered: complete.](assets/figures/capacity-fill.svg)

| You are | Start with |
|---|---|
| new to SAMYA | the learning track, from [1. What SAMYA is](learn/01-what-samya-is.md) to [11. Where to go next](learn/11-where-next.md) |
| deciding whether it fits your problem | [where this applies](applications/shared-rate-limit.md): a shared rate limit, a [worker fleet](applications/worker-fleet.md), [stock before a deadline](applications/stock-before-deadline.md), [parallel supports when one fails](applications/load-redistribution.md), [SAMYA inside Ananke Plexus](applications/with-ananke-plexus.md) |
| working on load, fracture or networks | the mechanics track, from [1. A rope made of strands](mechanics/01-a-rope-of-strands.md) to [9. Limits](mechanics/09-limits.md) |
| looking for a signature or a rule | the [Python API](reference/python-api.md), the [discrete solvers reference](reference/discrete.md) and the concept pages below |

The learning track:

1. [What SAMYA is, and when to use it](learn/01-what-samya-is.md)
2. [Install SAMYA and run your first example](learn/02-first-run.md)
3. [Reading a result](learn/03-reading-a-result.md)
4. [Your first capacity question](learn/04-first-capacity-question.md)
5. [Several routes and shared resources](learn/05-several-routes.md)
6. [Moving things over time](learn/06-logistics.md)
7. [When the answer is not "ok"](learn/07-when-not-ok.md)
8. [Checking a seal](learn/08-checking-a-seal.md)
9. [The command line](learn/09-command-line.md)
10. [From a script or a service](learn/10-scripts-and-services.md)
11. [Where to go next](learn/11-where-next.md)

Also: [glossary](learn/glossary.md), [FAQ](learn/faq.md), [troubleshooting](learn/troubleshooting.md). Every
code block in the track is a checked example from [`examples/`](../examples/), and every figure is drawn from a
real run.

The mechanics track covers the other half of the package: load, fracture and networks.

1. [A rope made of strands](mechanics/01-a-rope-of-strands.md)
2. [Run your first fracture and read the record](mechanics/02-first-fracture.md)
3. [From a bundle to a network](mechanics/03-bundle-to-network.md)
4. [Solve a small truss and read forces and energy](mechanics/04-solve-a-truss.md)
5. [Break it: network fracture, pruned versus fractured](mechanics/05-network-fracture.md)
6. [The elastic experiment, start to finish](mechanics/06-elastic-experiment.md)
7. [Counting pieces: components and thresholds](mechanics/07-counting-pieces.md)
8. [How fast, and when it is slower than plain Python](mechanics/08-how-fast.md)
9. [Limits, and what resource_limited means](mechanics/09-limits.md)

Also: [mechanics words](mechanics/glossary.md), and a worked case,
[when one of several parallel supports fails](applications/load-redistribution.md).

## Contents

- Concepts
  - [Architecture](concepts/architecture.md): Rust core, Python package, JSON boundary, thread pool.
  - [Results and statuses](concepts/results-and-statuses.md): what each status means and what decides it.
  - [Several fallback routes and shared resources](concepts/multi-route-allocation.md): exact integer
    allocation, units, eligibility and deadlines, and the batch entry point (SAM-RESOURCE, INT-ROUTES).
  - [On-time delivery on a time-expanded network](concepts/logistics.md): min-cost max-flow, inclusive
    deadlines, a shared dock (SAM-LOGISTICS).
  - [Component counts of a distance graph](concepts/component-counts.md): thresholds, persistence,
    relabeling and the column entry point (SAM-GEOMETRY).
  - [Paired comparison against a declared baseline](concepts/benchmark-protocol.md): manifest, leakage and
    negative results (SAM-BENCH).
  - [Network equilibrium and the network cascade](concepts/network-equilibrium.md): method, statuses and
    pruning between rounds.
  - [Network fracture](concepts/network-fracture.md): rounds, fractured and pruned members, the final state.
  - [Exact fracture of a bundle](concepts/exact-fracture.md): parallel members, exact rationals, the two
    rupture protocols.
  - [Exact fracture performance](concepts/exact-fracture-performance.md)
  - [Resource use](concepts/resource-use.md): enforced limits, measured costs, and what callers handling
    untrusted input must limit themselves.
- Guides
  - [Getting started](guides/getting-started.md)
  - [The elastic data-space experiment](guides/elastic-experiment.md)
  - [Release](guides/release.md)
  - [Security findings](guides/security-findings.md)
- Reference
  - [Command line](reference/cli.md)
  - [Python API](reference/python-api.md)
  - [Discrete solvers](reference/discrete.md): signatures, statuses, schemas and commands.
  - [Schemas](reference/schemas.md)
- Decisions and status
  - [ADR 0001: Rust core from the first release](adr/0001-rust-core.md)
  - [ADR 0002: Newton with incomplete-Cholesky CG for networks](adr/0002-network-solver.md)
  - [Open questions and assumptions](open-questions.md)
  - [Acceptance traceability](traceability.md) (generated by `scripts/traceability.py`)
- Performance
  - [benchmarks/README.md](../benchmarks/README.md): a summary of every measured case, including where SAMYA
    is slower than pure Python, with links to each results file.
- Plans: [ROADMAP.md](../ROADMAP.md)
