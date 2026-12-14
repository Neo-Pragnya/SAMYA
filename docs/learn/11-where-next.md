# 11. Where to go next

You have finished the learning track. You can install SAMYA, ask capacity and logistics questions, read every
part of a result, act on each status, check a seal, and run SAMYA from the command line and from a service. This
page points to what comes next, depending on what you want to do.

## If you want to apply SAMYA to your system

1. Write down your unit, your routes and their measured capacity and load, and your shared limits. Mark every
   number nobody has measured as `None`, not 0.
2. Start with one outage you remember. Check that SAMYA's answer matches what happened. If it does not, look at
   `assumptions` first: one of them is probably false for your system.
3. Keep the model's sources (`sources` in `CapacityModel`) so the next reader can check the numbers.
4. Store `result_sha256` with every decision you make from a result.

The worked examples show the step from a real situation to a model:
[shared rate limit](../applications/shared-rate-limit.md), [worker fleet](../applications/worker-fleet.md),
[stock before a deadline](../applications/stock-before-deadline.md) and, on the mechanics side,
[parallel supports when one fails](../applications/load-redistribution.md).

## If you want the full rules

| Topic | Page |
|---|---|
| Every status and what decides it | [Results and statuses](../concepts/results-and-statuses.md) |
| Several routes: units, deadlines, costs, the search | [Multi-route allocation](../concepts/multi-route-allocation.md) |
| Time-expanded networks, storage, docks | [Logistics](../concepts/logistics.md) |
| Canonical JSON, digests, threads | [Architecture](../concepts/architecture.md) |
| What SAMYA limits and what you must limit | [Resource use](../concepts/resource-use.md) |

## If you want the exact signatures

- [Python API](../reference/python-api.md): every class and function the package exports.
- [Discrete solvers](../reference/discrete.md): capacity, batch and logistics signatures, statuses and schemas.
- [Command line](../reference/cli.md): every command and its inputs.
- [Schemas](../reference/schemas.md): the JSON document types and their versions.

## SAMYA's other solvers

This track covered the capacity side. The same package has a mechanics side, with its own learning track of nine
pages: [the mechanics track](../mechanics/01-a-rope-of-strands.md) starts with a bundle of strands breaking under
load and goes on to trusses, network cascades, the elastic experiment, counting pieces and the limits. Its words
are in [Mechanics words](../mechanics/glossary.md). The solvers it covers, each with its own concept page:

- [Component counts of a distance graph](../concepts/component-counts.md) (`component_counts`).
- [Paired comparison against a declared baseline](../concepts/benchmark-protocol.md) (`evaluate_benchmark`).
- [Exact fracture of a bundle](../concepts/exact-fracture.md) (`solve_fracture` with a `LoadScenario`).
- [Network equilibrium](../concepts/network-equilibrium.md) and [network fracture](../concepts/network-fracture.md)
  (`solve_equilibrium`, `solve_fracture` with a `NetworkScenario`).
- [The elastic data-space experiment](../guides/elastic-experiment.md) (`run_elastic_experiment`).

## When something goes wrong

- [Troubleshooting](troubleshooting.md): install problems, refused inputs, surprising answers.
- [FAQ](faq.md): short answers to common questions.
- [Glossary](glossary.md): every term used in this track. Mechanics terms are in [Mechanics words](../mechanics/glossary.md).

## Performance

[`benchmarks/README.md`](../../benchmarks/README.md) summarises every measured case, including the cases where
SAMYA is slower than plain Python. [Page 10](10-scripts-and-services.md#how-long-it-takes) has the capacity
numbers.
