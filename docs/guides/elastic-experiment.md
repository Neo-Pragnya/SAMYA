# The elastic data-space experiment

This guide runs SAMYA's own replication protocol (packet SAM-ELASTIC): do seeded samples carried by a
pressure-deformed lattice with breakable bonds acquire structure that a smooth deformation or a different
density bandwidth would not produce?

## 1. Freeze the manifest

```python
import samya

lattice = samya.Lattice("L", samya.LatticeKind.TRIANGULATED, 9, 9, stiffness=100.0,
                        strength=(2.0, 4.0, 3), supports="perimeter")
exp = samya.ElasticExperiment(
    experiment_id="crowding-20", lattice=lattice, sample_count=400, seed=5,
    mean_m=(4.0, 3.5), std_m=(1.2, 1.0), tolerance=samya.Tolerance(1e-9, 1e-9, 1.0),
    crowding_pressure_N=20.0, fracture=True, inverted_triangle_rule="invalidate",
)
run = samya.run_elastic_experiment(exp)
```

The manifest fixes the lattice and its seeded strength field, the seeded Gaussian sample, the crowding load,
whether bonds may break, the convergence rule, the geometry tolerance and the inverted-triangle rule. The
**run ID** is the digest of the manifest together with the solver version: change any of them and the run ID
changes. Display settings are not part of the manifest.

## 2. What a run records

- **Tracers**: each sample has an immutable ID, mass `1/count`, its containing triangle and barycentric weights.
  Samples outside the mesh are discarded and counted (`mass.discarded_samples`).
- **Tears**: around each vertex, triangles joined through an intact bond share one copy of the vertex; a vertex
  on a tear gains one copy per side (`duplicated_vertices`). Only fractured bonds (`broken_bonds`) tear the mesh.
  Bonds the cascade prunes because they can carry no force (dangling or unsupported pieces) are listed in
  `pruned_bonds`; they are not broken, do not tear the mesh and still join components. A tracer keeps its triangle, so it has exactly one
  destination.
- **Mass**: `mass.retained + mass.discarded_mass + recovery.excluded_mass = 1`, and `mass.invalid_weights`
  counts tracers whose weights are outside `[0, 1]` or do not sum to 1.
- **Controls**: `controls.zero_crowding`, `controls.fracture_enabled`, seed and mesh size; `broken_bonds`,
  `connected_components`, `geometry.max_node_displacement_m` against `geometry_tolerance_m`.
- **Status**: `valid`, `valid_with_recovery` or `invalid` with `invalid_reasons`. A run whose equilibrium did
  not finish is invalid; so is a run with inverted triangles under the `invalidate` rule.

## 3. Controls to run alongside

| Run | Change from the treatment | What it isolates |
|---|---|---|
| zero crowding | `crowding_pressure_N=0` | the solver and mesh alone (must break nothing and stay within the geometry tolerance) |
| no fracture | `fracture=False` | smooth deformation without tears |
| other seeds and mesh sizes | `seed`, `lattice.nx/ny` | seed- and resolution-level variation |

Report seed-level summaries before pooling bandwidths, and disclose invalid and timed-out runs.

## 4. Display at several bandwidths

```python
display = samya.display_elastic_run(run, [0.15, 0.6, 2.0], grid=64)
display.run_id == run.run_id          # True
display.result_kind                   # "display_sensitivity"
display.modes                         # mode counts per bandwidth
```

At most 16 bandwidths per display; `grid` is 8 to 512 (default 64). The cost is tracers x grid² per bandwidth
(about 14 s for 20,000 tracers at grid 512, `docs/concepts/resource-use.md`).

The run is verified against its seal and never re-solved. Every estimate keeps the run's ID and is labelled a
display-sensitivity result: a mode that appears at one bandwidth and not another is a property of the display,
not additional evidence.

## 5. Inverted triangles

A triangle whose signed area is not positive after the solve is inverted. Choose the rule before running:
`invalidate` marks the run invalid; `exclude_tracers` keeps the run, leaves the tracers of inverted triangles
out of the transformed data and records the rule's use (`recovery.applied`, `excluded_tracers`,
`excluded_mass`).

## Limits of this release

- The network solve keeps one position per node, so the copies of a duplicated vertex start where the node
  settled; only reconstruction treats the two sides apart.
- Crowding is a static load proportional to interpolated tracer mass, pointing away from the tracers' centre of
  mass; it does not move with the deformation.
- A torn-off fragment that is still loaded has no static equilibrium: the run reports `no_load_path` and is
  marked invalid rather than hiding the fragment.

From the command line: `samya elastic --manifest m.json > run.json`, then
`samya elastic-display --run run.json --display d.json` with `d.json` holding `{"bandwidths_m": [...]}`.
