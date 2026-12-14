# The elastic data-space experiment

This guide runs SAMYA's own replication protocol (packet SAM-ELASTIC): do seeded samples carried by a
pressure-deformed lattice with breakable bonds acquire structure that a smooth deformation or a different
density bandwidth would not produce?

In plain words: scatter sample points (**tracers**) over a sheet made of springs (a **lattice**), push the sheet
outward where the points are crowded, let overloaded springs (**bonds**) snap, and see where the points end up.
Then run the same thing with the push switched off and with breaking switched off (the **controls**), so you
can tell which structure comes from tearing and which from the method. This guide is for someone who wants to
run the experiment and read its record; [the elastic experiment](../mechanics/06-elastic-experiment.md) is the
beginner version, and [network fracture](../concepts/network-fracture.md) explains the cascade underneath.

## In one picture

![A 10 x 10 triangulated spring lattice, held all round its edge, with bond strengths between 1 and 8 N (seed 11) and 400 tracers (seed 5) under a crowding load of 50 N. In the treatment run 9 bonds broke and 5 vertices were duplicated along the tears; the status is valid. A table compares the run with its controls: treatment valid, 9 broken, largest node move 0.2119 m; zero crowding valid, 0 broken, 0.0000 m; no fracture valid, 0 broken, 0.0238 m. Only the treatment tears. The same saved run displayed at three bandwidths gives 22 modes at 0.15 m, 1 mode at 0.6 m and 1 mode at 2.0 m, with result_kind display_sensitivity: a mode seen at one bandwidth and not another is a property of the display. run_id 2c89ef1791e70947…, tracers kept 400 of 400, connected components 1, equilibrium state equilibrium.](../assets/figures/mech-elastic-experiment.svg)

The words used below:

- A **manifest** (`samya.elastic-experiment/1`, Python `ElasticExperiment`) fixes everything about a run before
  it starts.
- A **tracer** is one seeded sample point; it rides on the lattice triangle it starts in.
- **Crowding** is an outward load on the lattice, proportional to how much tracer mass sits near each node.
- A **broken bond** fractured in the cascade; a **pruned bond** was taken out because it could carry no force.
  A **duplicated vertex** is a lattice node split into copies by a tear.
- A **display** estimates the tracers' density at a chosen smoothing width (**bandwidth**) and counts its peaks
  (**modes**).

## 1. Freeze the manifest

The checked example below defines the lattice and one manifest per run: the treatment (crowding 50 N, bonds
may break) and its two controls. It prints what each run recorded, then displays the treatment at three
bandwidths. The file is [`examples/mechanics/elastic_experiment.py`](../../examples/mechanics/elastic_experiment.py).

<!-- include: examples/mechanics/elastic_experiment.py -->
```python
"""The elastic experiment from start to finish: a treatment run, its two controls, and a display at three
bandwidths.

A 10 x 10 triangulated lattice of springs, held all round its edge, carries 400 seeded sample points (tracers).
A crowding load of 50 N pushes the lattice outward from where the tracers are dense; bonds have seeded
strengths between 1 and 8 N and break when overloaded. The controls switch off the crowding, then the
breaking. The numbers are synthetic.

    python elastic_experiment.py
"""

import samya

lattice = samya.Lattice(
    "mesh-10",
    samya.LatticeKind.TRIANGULATED,
    10,
    10,
    stiffness=100.0,
    strength=(1.0, 8.0, 11),
    supports="perimeter",
)


def manifest(pressure: float, fracture: bool) -> samya.ElasticExperiment:
    return samya.ElasticExperiment(
        experiment_id="crowding-50",
        lattice=lattice,
        sample_count=400,
        seed=5,
        mean_m=(4.5, 4.5),
        std_m=(1.2, 1.0),
        tolerance=samya.Tolerance(1e-9, 1e-9, 1.0),
        crowding_pressure_N=pressure,
        fracture=fracture,
        inverted_triangle_rule="invalidate",
    )


runs = {
    "treatment": samya.run_elastic_experiment(manifest(50.0, True)),
    "zero crowding": samya.run_elastic_experiment(manifest(0.0, True)),
    "no fracture": samya.run_elastic_experiment(manifest(50.0, False)),
}

for label, run in runs.items():
    print(f"{label}: {run.status}")
    print(f"  run_id:               {run.run_id[:16]}...")
    print(f"  broken_bonds:         {len(run.broken_bonds)}")
    print(f"  duplicated vertices:  {len(run.to_dict()['duplicated_vertices'])}")
    print(f"  connected_components: {run.connected_components}")
    print(f"  equilibrium:          {run.equilibrium['state']}")
    print(f"  tracers kept:         {sum(run.retained)} of {run.mass['sample_count']}")
    print(f"  largest node move:    {run.geometry['max_node_displacement_m']:.4f} m")

treatment = runs["treatment"]
print("bonds broken in the treatment:", ", ".join(treatment.broken_bonds))

display = samya.display_elastic_run(treatment, [0.15, 0.6, 2.0], grid=64)
print(f"display of {display.run_id[:16]}... ({display.result_kind})")
for bandwidth, modes in zip(display.bandwidths_m, display.modes, strict=True):
    print(f"  bandwidth {bandwidth} m: {modes} mode(s)")
print(f"  mode_count_varies: {display.mode_count_varies}")
```

<!-- include: examples/mechanics/expected/elastic_experiment.txt -->
```text
treatment: valid
  run_id:               2c89ef1791e70947...
  broken_bonds:         9
  duplicated vertices:  5
  connected_components: 1
  equilibrium:          equilibrium
  tracers kept:         400 of 400
  largest node move:    0.2119 m
zero crowding: valid
  run_id:               e161ce66a531c5a8...
  broken_bonds:         0
  duplicated vertices:  0
  connected_components: 1
  equilibrium:          equilibrium
  tracers kept:         400 of 400
  largest node move:    0.0000 m
no fracture: valid
  run_id:               201f47ab74a71cf0...
  broken_bonds:         0
  duplicated vertices:  0
  connected_components: 1
  equilibrium:          equilibrium
  tracers kept:         400 of 400
  largest node move:    0.0238 m
bonds broken in the treatment: a00004_00004, a00005_00004, a00007_00003, b00004_00003, b00006_00003, b00007_00002, b00008_00004, h00006_00001, h00006_00004
display of 2c89ef1791e70947... (display_sensitivity)
  bandwidth 0.15 m: 22 mode(s)
  bandwidth 0.6 m: 1 mode(s)
  bandwidth 2.0 m: 1 mode(s)
  mode_count_varies: True
```

Reading the treatment: the status is `valid`; 9 bonds broke (named by direction and position: `h` horizontal,
`a` and `b` the two slanted directions), which split 5 vertices into copies; the lattice is still one connected
component; all 400 tracers were kept; the largest node moved 0.2119 m. The zero-crowding control breaks nothing
and moves nothing; the no-fracture control moves the lattice (0.0238 m) without tearing it. Same seed, same
lattice: the tears come from crowding plus breaking.

The weaker setting this guide used before (a 9 x 9 lattice, strengths 2 to 4 N, crowding 20 N) gives a `valid`
run with 0 broken bonds, 1 connected component and 400 of 400 tracers kept (a run done for this guide): it
deforms the lattice but never tears it, so it does not exercise the experiment's question.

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
  The masses are floating-point sums of `1/count`, so the identity holds up to rounding: the treatment run
  above records `retained` `0.9999999999999897`, `discarded_mass` `0.0` and `excluded_mass` `-0.0`.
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

<!-- include: examples/mechanics/elastic_experiment.py lines=59-63 -->
```python
display = samya.display_elastic_run(treatment, [0.15, 0.6, 2.0], grid=64)
print(f"display of {display.run_id[:16]}... ({display.result_kind})")
for bandwidth, modes in zip(display.bandwidths_m, display.modes, strict=True):
    print(f"  bandwidth {bandwidth} m: {modes} mode(s)")
print(f"  mode_count_varies: {display.mode_count_varies}")
```

The display keeps the run's ID (`2c89ef1791e70947...` above), has `result_kind` `display_sensitivity`, and
gives one mode count per bandwidth: 22, 1 and 1 for 0.15, 0.6 and 2.0 m, so `mode_count_varies` is `True`.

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

![A terminal in examples/mechanics runs samya elastic --manifest crowding-50.json --indent 2 and prints the run, with broken_bonds starting a00004_00004, connected_components 1, run_id 2c89ef1791e70947104b63edaf303f722b3992e4d52f6c28929bf852061378f1, schema samya.elastic-run/1 and status valid. It then runs python elastic_experiment.py: treatment valid with 9 broken bonds, zero crowding valid with 0, and the display of the same run_id at bandwidths 0.15, 0.6 and 2.0 m with 22, 1 and 1 modes, mode_count_varies True.](../assets/flows/mech-elastic-cli.svg)

The manifest file of that walkthrough is
[`examples/mechanics/crowding-50.json`](../../examples/mechanics/crowding-50.json), the JSON form of the
treatment manifest above; `samya elastic` on it gives the same `run_id` as the Python call.
`samya elastic-display --run run.json --display d.json` with `{"bandwidths_m": [0.15, 0.6, 2.0]}` returns a
`samya.elastic-display/1` document with `run_status` `valid`, `tracers_used` 400 and `mode_count_varies` true.

## Statuses and what each asks you to do

| Status | What it means | What to do |
|---|---|---|
| `valid` | Equilibrium finished and no rule was broken. | Use the run; report it with its controls. |
| `valid_with_recovery` | Equilibrium finished, some triangles inverted, and the `exclude_tracers` rule left their tracers out. | Report `recovery.applied`, `excluded_tracers` and `excluded_mass` with the result. |
| `invalid` | `invalid_reasons` says why: "equilibrium did not finish: …" with the cascade's state (for example `no_load_path` for a torn-off loaded fragment), or "N inverted triangle(s)" under the `invalidate` rule. | Do not use the transformed data. Disclose the run, change the manifest (a lower crowding, a larger solver budget) and run again. |

## Common mistakes

- **Pooling bandwidths as evidence.** Modes that appear at one bandwidth only are a display property. Report
  per-bandwidth counts as display sensitivity.
- **Comparing a treatment with a control that changed two things.** Change one manifest field per control.
- **Reading pruned bonds as broken.** Only `broken_bonds` tear the mesh; `pruned_bonds` are listed apart.
- **Expecting the run ID to survive a solver update.** The run ID includes the solver version.

## Where this applies

Any question of the form "does this structure come from the data, or from how I deformed or smoothed it?": a
deformation-based clustering or layout, a mesh that carries measurements, a density map whose peaks depend on
the smoothing width. The controls and the display-sensitivity label keep the answer honest.

## What you learned

- A manifest fixes the lattice, the samples, the crowding, the fracture setting and the rules; its digest and
  the solver version are the run ID.
- A run records tracers, tears, mass, controls and a status; only fractured bonds tear the mesh.
- Controls isolate the effect of crowding and of breaking; displays at several bandwidths show display
  sensitivity, not new evidence.

## Next

- [Network fracture](../concepts/network-fracture.md): the cascade under the experiment.
- [Resource use](../concepts/resource-use.md): the display's cost and limits.
