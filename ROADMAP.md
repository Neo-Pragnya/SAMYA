# Roadmap

Nothing here is promised until it is released.

## Now — 0.1 reference kernel

Single-fallback capacity allocation, member laws with residuals and reactions, batch and sequential rupture
protocols, and exact parallel-member fracture under force and extension control. See [CHANGELOG.md](CHANGELOG.md).

## Next — 0.2 generalized models

| Area | What |
|---|---|
| Elastic networks | Pin-jointed networks in 1–3 dimensions with an iterative equilibrium solver that honours tension-only and compression-only members, residual and reaction reports, and the same rupture protocols on networks. Must reproduce the exact parallel-member results within tolerance. |
| Shared resources | Several routes and shared resources with integer costs: maximize completed units, then minimize cost, then a declared stable route order; an explicit work budget. |
| Time-expanded flow | Facility-time networks, integer min-cost max-flow, inclusive deadlines at seconds resolution. |
| Graph geometry | Distance graphs, connected components across thresholds, relabeling invariance. |
| Baselines | Benchmark manifests with a declared baseline, temporal cut-off and paired reports that keep negative results. |
| Lattice experiments | A reproducible lattice protocol with conserved tracer weights and inverted-triangle detection. |
