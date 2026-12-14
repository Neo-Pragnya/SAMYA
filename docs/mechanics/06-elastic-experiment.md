# 6. The elastic experiment, start to finish

This page runs SAMYA's elastic experiment from a frozen manifest to a sealed run and a display, and reads every
field the run records. The experiment asks a question about data, not about bridges: if sample points sit on a
sheet of springs that is pushed apart where the points are crowded, and the springs can break, does the torn
sheet give the points a structure that a smooth stretch would not?

You need SAMYA installed ([page 2](../learn/02-first-run.md)) and the ideas of a network, a member and a
cascade from [page 3](03-bundle-to-network.md) and [page 5](05-network-fracture.md). Everything here is
synthetic: the lattice, the strengths and the sample points are made from seeds.

## The words first

- A **lattice** is a regular network of springs. Here it is **triangulated**: the nodes sit in rows, every other
  row shifted by half a spacing, so the springs form equilateral triangles. Each spring is a **bond**.
- A **tracer** is one sample point (one row of your data) placed on the lattice. It is attached to the triangle
  it falls in, so when the triangle moves, the tracer moves with it.
- **Crowding** is the load that pushes the lattice apart. It is a static force on the nodes, proportional to how
  much tracer mass sits near each node, pointing away from the tracers' centre of mass. Where the tracers are
  dense, the push is strongest.
- A **tear** is a line of broken bonds. A bond breaks when its force is above its strength, exactly as a member
  does in [page 5](05-network-fracture.md).
- A **duplicated vertex** is a node on a tear. The triangles on one side of the tear keep one copy of the node
  and the triangles on the other side get a second copy, so the two sides can be drawn apart.
- A **connected component** is a piece of the lattice that is still held together by unbroken bonds. A lattice
  that tore all the way through has two or more.
- A **density estimate** turns a cloud of points into a smooth surface that is high where the points are dense.
  It is made by placing a small bump on each point and adding the bumps up.
- The **bandwidth** is the width of each bump, in metres. A narrow bandwidth shows every small cluster; a wide
  one blurs them into one hill.
- A **mode** is a peak of that surface: a place higher than everything around it. Counting modes is one way to
  say how many clusters the points form.

## In one picture

![A 10 by 10 triangulated lattice held on its edge carries 400 tracers. A 50 N crowding load breaks 9 bonds, drawn red, and 5 vertices are duplicated along the tears, circled in yellow; the run is valid. A table beside it shows the treatment run, valid with 9 broken bonds and a largest node move of 0.2119 m, against the zero-crowding control (valid, 0 broken, 0.0000 m) and the no-fracture control (valid, 0 broken, 0.0238 m). Below, one saved run displayed at three bandwidths finds 22 modes at 0.15 m, 1 mode at 0.6 m and 1 mode at 2.0 m, labelled display_sensitivity.](../assets/figures/mech-elastic-experiment.svg)

The tracers start where the seeded sample put them, then move with the deformed lattice. Only the treatment
run tears. The same saved run, smoothed three ways, shows 22, 1 and 1 modes: the count belongs to the display,
not to the data.

## The experiment in four steps

```mermaid
flowchart LR
  M["Freeze a manifest<br/>lattice, samples, crowding,<br/>fracture, tolerance, rules"] --> R["run_elastic_experiment<br/>solve, break, tear,<br/>carry the tracers"]
  R --> S["A sealed run<br/>run_id, status,<br/>broken bonds, tracers"]
  S --> D["display_elastic_run<br/>density at several<br/>bandwidths"]
  S -.->|"repeat with the<br/>controls"| C["zero crowding<br/>no fracture"]
```

1. **Freeze the manifest.** Every choice that can change the answer goes in before anything runs.
2. **Run it.** SAMYA solves the lattice's equilibrium under the crowding load, breaks overloaded bonds in rounds
   (the network cascade of [page 5](05-network-fracture.md)), tears the mesh along the broken bonds and moves
   every tracer with its triangle.
3. **Run the controls.** The same manifest with the crowding switched off, then with breaking switched off.
4. **Display.** Smooth the moved tracers at several bandwidths. This step reads the sealed run and never solves
   again.

## The manifest

A **manifest** is the frozen description of one experiment. This one is in the repository as
[`examples/mechanics/crowding-50.json`](../../examples/mechanics/crowding-50.json):

<!-- include: examples/mechanics/crowding-50.json -->
```json
{
  "schema": "samya.elastic-experiment/1",
  "experiment_id": "crowding-50",
  "lattice": {
    "schema": "samya.lattice/1",
    "model_id": "mesh-10",
    "units": {
      "force": "N",
      "length": "m",
      "stiffness": "N/m"
    },
    "kind": "triangulated",
    "nx": 10,
    "ny": 10,
    "spacing_m": 1.0,
    "law": "spring",
    "stiffness": 100.0,
    "prestrain": 0.0,
    "supports": "perimeter",
    "strength": {
      "min": 1.0,
      "max": 8.0,
      "seed": 11
    }
  },
  "samples": {
    "count": 400,
    "seed": 5,
    "mean_m": [
      4.5,
      4.5
    ],
    "std_m": [
      1.2,
      1.0
    ]
  },
  "crowding": {
    "pressure_N": 50.0
  },
  "fracture": {
    "enabled": true,
    "protocol": "batch",
    "overload_rule": "strict"
  },
  "tolerance": {
    "absolute_N": 1e-09,
    "relative": 1e-09,
    "reference_force_N": 1.0
  },
  "solver": {
    "method": "newton_cg",
    "max_iterations": 200,
    "max_linear_iterations": 20000
  },
  "geometry_tolerance_m": 1e-09,
  "inverted_triangle_rule": "invalidate"
}
```

| Field | What it fixes |
|---|---|
| `lattice` | The network: `kind` triangulated, `nx` by `ny` = 10 by 10 nodes, `spacing_m` 1 m between neighbours, every bond a `spring` of `stiffness` 100 N/m, no `prestrain`. `supports: "perimeter"` holds every node on the outer edge in place. |
| `lattice.strength` | Each bond's strength is drawn between `min` 1 N and `max` 8 N from the seed 11. The same seed gives the same strengths on every machine. |
| `samples` | 400 tracers drawn from a Gaussian (a bell-shaped cloud) centred at (4.5, 4.5) m with spreads 1.2 m and 1.0 m, from seed 5. |
| `crowding.pressure_N` | The total crowding load, 50 N. |
| `fracture` | `enabled: true` lets bonds break; `protocol` batch and `overload_rule` strict are the cascade rules of [page 5](05-network-fracture.md). |
| `tolerance` | When an equilibrium counts as reached: the leftover force on every free node must be at most `absolute_N + relative · reference_force_N`, here 2e-9 N. |
| `solver` | Newton's method with at most 200 iterations and 20,000 inner linear steps per iteration ([page 9](09-limits.md) explains these budgets). |
| `geometry_tolerance_m` | How far a node may move and still count as "did not move", 1e-9 m. It is used to judge the zero-crowding control. |
| `inverted_triangle_rule` | What to do if a triangle turns inside out: `invalidate` the run, or `exclude_tracers` (leave out the tracers in it and record that). It is chosen before running. |

The same manifest runs from the command line. The walkthrough below shows the real command and its real output,
then the Python script that follows.

![A terminal changes into examples/mechanics and runs samya elastic --manifest crowding-50.json --indent 2. The JSON output, shortened, lists the broken bonds starting with a00004_00004, connected_components 1, run_id 1b8ed4b7200acb22d5ba54288f4f7c3cc00354f78b7b1f961fa32aa2c2f49660, schema samya.elastic-run/1 and status valid. Then python elastic_experiment.py prints treatment: valid, 9 broken bonds, zero crowding valid with 0 broken bonds, and a display with 22, 1 and 1 modes at bandwidths 0.15, 0.6 and 2.0 m, and mode_count_varies True.](../assets/flows/mech-elastic-cli.svg)

## The script

[`examples/mechanics/elastic_experiment.py`](../../examples/mechanics/elastic_experiment.py) builds the same
manifest in Python, runs the treatment and both controls, then displays the treatment at three bandwidths:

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

- `samya.Lattice(...)` is the `lattice` part of the manifest. `strength=(1.0, 8.0, 11)` is (min, max, seed).
- `samya.ElasticExperiment(...)` is the whole manifest. The helper `manifest(pressure, fracture)` changes only
  the two settings the controls switch off.
- `samya.run_elastic_experiment(...)` runs one manifest and returns an `ElasticRun`.
- `samya.display_elastic_run(treatment, [0.15, 0.6, 2.0], grid=64)` smooths the treatment's moved tracers at
  three bandwidths on a 64 by 64 grid and returns an `ElasticDisplay`.

## Run it and read every line

<!-- include: examples/mechanics/expected/elastic_experiment.txt -->
```text
treatment: valid
  run_id:               1b8ed4b7200acb22...
  broken_bonds:         9
  duplicated vertices:  5
  connected_components: 1
  equilibrium:          equilibrium
  tracers kept:         400 of 400
  largest node move:    0.2119 m
zero crowding: valid
  run_id:               0deedab6e64e7ed3...
  broken_bonds:         0
  duplicated vertices:  0
  connected_components: 1
  equilibrium:          equilibrium
  tracers kept:         400 of 400
  largest node move:    0.0000 m
no fracture: valid
  run_id:               49bb1ace5a545a05...
  broken_bonds:         0
  duplicated vertices:  0
  connected_components: 1
  equilibrium:          equilibrium
  tracers kept:         400 of 400
  largest node move:    0.0238 m
bonds broken in the treatment: a00004_00004, a00005_00004, a00007_00003, b00004_00003, b00006_00003, b00007_00002, b00008_00004, h00006_00001, h00006_00004
display of 1b8ed4b7200acb22... (display_sensitivity)
  bandwidth 0.15 m: 22 mode(s)
  bandwidth 0.6 m: 1 mode(s)
  bandwidth 2.0 m: 1 mode(s)
  mode_count_varies: True
```

| Line | Field | What it tells you |
|---|---|---|
| `treatment: valid` | `run.status` | Equilibrium was reached and no triangle turned inside out. Read this first. |
| `run_id: 1b8ed4b7200acb22...` | `run.run_id` | A SHA-256 digest of the manifest together with the solver's name and version. Change any setting and it changes. The three runs have three different IDs because their manifests differ. |
| `broken_bonds: 9` | `run.broken_bonds` | Nine bonds were overloaded and broke during the cascade. |
| `duplicated vertices: 5` | `duplicated_vertices` | Five nodes lie on a tear and were split into two copies each. |
| `connected_components: 1` | `run.connected_components` | The tears did not cut the lattice into separate pieces. |
| `equilibrium: equilibrium` | `run.equilibrium["state"]` | The cascade ended with the surviving bonds carrying the load. |
| `tracers kept: 400 of 400` | `run.retained`, `run.mass["sample_count"]` | Every tracer has a place in the result. |
| `largest node move: 0.2119 m` | `run.geometry["max_node_displacement_m"]` | The node that moved furthest moved about a fifth of a spacing. |
| `zero crowding: valid` ... `0.0000 m` | the first control | With no push, nothing breaks and nothing moves. This checks the solver and the mesh on their own. |
| `no fracture: valid` ... `0.0238 m` | the second control | With the same push but unbreakable bonds, the lattice stretches smoothly: no tears and a much smaller largest move. |
| `bonds broken in the treatment: ...` | `treatment.broken_bonds` | The IDs of the nine broken bonds, sorted. The next section explains the names. |
| `display of 1b8ed4b7200acb22... (display_sensitivity)` | `display.run_id`, `display.result_kind` | The display names the run it read, and labels itself a display-sensitivity result. |
| `bandwidth 0.15 m: 22 mode(s)` and the next two lines | `display.bandwidths_m`, `display.modes` | The same tracers show 22 peaks with narrow bumps and 1 peak with wider ones. |
| `mode_count_varies: True` | `display.mode_count_varies` | The mode count changed with the bandwidth. Any claim about "clusters" has to say which bandwidth it used. |

The treatment and the no-fracture control differ only in whether bonds may break. The treatment's tears are what
the experiment studies; the smooth stretch of the no-fracture control is what they are compared against.

## How bonds and nodes are named

A generated lattice names its nodes `n<row>_<column>`, each number written with five digits: `n00005_00003` is
row 5, column 3, counting from 0 at the bottom left. Rows are horizontal; odd rows are shifted half a spacing
to the right.

Bonds are named after the node they start from, with a letter for the direction:

| Letter | Direction | Example in a 3 by 3 lattice |
|---|---|---|
| `h` | horizontal, to the next node in the same row | `h00000_00000` joins `n00000_00000` to `n00000_00001` |
| `a` | slanted up and to the left, to the row above | `a00000_00001` joins `n00000_00001` to `n00001_00000` |
| `b` | slanted up and to the right, to the row above | `b00000_00000` joins `n00000_00000` to `n00001_00000` |

These examples come from `samya.build_lattice` on a 3 by 3 triangulated lattice, which has 9 nodes and 16 bonds.
So `h00006_00001` in the treatment is the horizontal bond from row 6, column 1 to row 6, column 2, and
`b00004_00003` is the bond from row 4, column 3 up and to the right. (Lattices of kind `grid` use `h` and `v`
for horizontal and vertical bonds, and `d` and `e` for the two diagonals.)

## Every field of the run

`run.to_dict()` is the sealed JSON document; the `ElasticRun` object gives the same data as attributes. The
values quoted here are from the treatment run above.
[`examples/mechanics/elastic_fields.py`](../../examples/mechanics/elastic_fields.py) prints them; the check
re-runs it:

<!-- include: examples/mechanics/expected/elastic_fields.txt -->
```text
schema:            samya.elastic-run/1
run_id:            1b8ed4b7200acb22d5ba54288f4f7c3cc00354f78b7b1f961fa32aa2c2f49660
experiment_id:     crowding-50
manifest_sha256:   f01a7813bdb20823e960deaae25e540da9185fff097b8e743b2fbd5bdc3df62f
lattice_sha256:    98eec6ad0c1da3fdd2a893597ffeea81d541d2f41ae0120dd8bb98f8fef122de
status:            valid
broken_bonds:      9
pruned_bonds:      0
duplicated:        5, copies {'copies': 2, 'node': 'n00005_00003'}
components:        1
inverted:          0
recovery:          applied False, excluded_tracers 0, excluded_mass 0.0
mass:              initial 1.0, assigned == 1: False, retained == 1: False, within 1e-12 of 1: True
geometry:          max_node_displacement_m 0.2119 (4 decimals), within_tolerance False
equilibrium:       equilibrium, free residual below tolerance: True, tolerance_N 2e-09
result_sha256:     64 hex digits
```

The table below shortens digests to their first 8 and last 4 hex digits. Values with many decimal places
(`0.9999999999999897`, `0.21186624952322106`, `3.821512550850059e-12`, 43 Newton steps) come from one run on an
Apple M3 (arm64). Network solves use floating point and are not promised bit-identical across processor types
([ADR 0002](../adr/0002-network-solver.md)), so the last digits can differ on your machine; the example above
prints them rounded or compared, which is the same everywhere.

| Field | Treatment value | Meaning |
|---|---|---|
| `schema` | `samya.elastic-run/1` | The document type and version. |
| `run_id` | `1b8ed4b7…9660` | Digest of the manifest and the solver version (`solver`: `samya.elastic.tracer_lattice` and the SAMYA version that ran). The name of this run. |
| `experiment_id` | `crowding-50` | The name you gave the manifest. It is not unique: all three runs above share it. |
| `manifest_sha256` | `f01a7813…f62f` | Digest of the manifest alone. |
| `lattice_sha256` | `98eec6ad…22de` | Digest of the expanded lattice. Both controls use the same lattice, so they share it. |
| `status` | `valid` | `valid`, `valid_with_recovery` or `invalid`; see below. |
| `invalid_reasons` | `[]` | Why a run is invalid, in words. Empty when it is not. |
| `broken_bonds` | 9 IDs | Bonds the cascade broke because they were overloaded. Only these tear the mesh. |
| `pruned_bonds` | `[]` | Bonds the cascade took out because they could carry no force (dangling, or part of an unloaded piece with no support; see [page 5](05-network-fracture.md)). They are not broken, do not tear the mesh and still hold components together. |
| `duplicated_vertices` | 5 entries | Each `{"node", "copies"}`: a node on a tear and how many copies it now has. Here every one has 2, for example `n00005_00003`. |
| `connected_components` | `1` | The number of pieces the lattice is in after the tears. |
| `inverted_triangles` | `[]` | Triangles whose signed area is not positive after the solve: turned inside out. |
| `inverted_triangle_rule` | `invalidate` | The rule from the manifest. |
| `recovery` | `applied: false`, `excluded_tracers: 0`, `excluded_mass: 0.0`, `rule: invalidate` | Whether the `exclude_tracers` rule was used, and how many tracers and how much mass it left out. |
| `mass` | `initial 1.0`, `assigned 0.9999999999999897`, `retained 0.9999999999999897`, `discarded_mass 0.0`, `discarded_samples 0`, `invalid_weights 0`, `sample_count 400` | Each tracer has mass 1/400 = 0.0025. `discarded_samples` counts samples that fell outside the mesh and were dropped. `invalid_weights` counts tracers whose position weights are outside 0 to 1 or do not add to 1. |
| `geometry` | `max_node_displacement_m 0.21186624952322106`, `geometry_tolerance_m 1e-09`, `within_tolerance false` | The largest node move, and whether it is within the geometry tolerance. |
| `equilibrium` | `state equilibrium`, `newton_iterations 43`, `free_residual_inf_N 3.821512550850059e-12`, `tolerance_N 2e-09` | How the final solve ended: its state, the Newton steps it took, the largest leftover force on a free node and the threshold it had to get under. |
| `controls` | `crowding_pressure_N 50.0`, `fracture_enabled true`, `zero_crowding false`, `nx 10`, `ny 10`, `seed 5`, `spacing_m 1.0`, `supports perimeter` | The settings that tell a treatment from a control, copied into the run so a reader does not need the manifest. |
| `tracers` | columns `id`, `initial_m`, `transformed_m`, `retained`, `mass`, `triangle`, `weights` | One row per tracer: its fixed ID (`t0000000` …), where it started, where it ended, whether it is kept, its mass, the triangle it belongs to and its three position weights inside that triangle. The attributes `tracer_ids`, `initial_m`, `transformed_m` and `retained` give the main columns directly. |
| `assumptions` | four sentences | What the run takes as given, for example that "crowding is a static nodal load proportional to interpolated tracer mass, pointing away from the centre of mass". |
| `result_sha256` | 64 hex digits | Digest of the whole sealed document. It covers the floats, so it can differ between processor types like they do. The display checks the run against it before reading. |

Two values look odd and are worth saying plainly:

- **`within_tolerance` is `false` for the treatment.** That is expected. The geometry tolerance asks "did nothing
  move?", which is only the right question for the zero-crowding control. A treatment that pushes the lattice
  0.21 m is meant to move it.
- **`mass.retained` is `0.9999999999999897`, not exactly 1.** The masses are binary floating-point numbers,
  and adding 400 copies of 0.0025 does not land exactly on 1. The identity
  `retained + discarded_mass + excluded_mass = 1` holds to about 1e-14, not exactly. (`excluded_mass` is a plain
  `0.0` when nothing is excluded; SAMYA 0.1.0 wrote `-0.0` there.)

## Every field of the display

`display.to_dict()` holds:

| Field | Value for the treatment at 0.15, 0.6, 2.0 m | Meaning |
|---|---|---|
| `schema` | `samya.elastic-display/1` | The document type. |
| `run_id`, `run_result_sha256`, `run_status` | the treatment's `run_id`, `result_sha256` and `valid` | Which run was read, the seal it was checked against, and that run's status. |
| `result_kind` | `display_sensitivity` | Always this. A display is never new evidence about the experiment. |
| `interpretation` | "every estimate displays the same saved run; differences between bandwidths are display sensitivity, not additional evidence" | The same warning, written into the result. |
| `space` | `transformed` | Which tracer positions were smoothed: where the tracers ended (`transformed`, the default) or where they started (`initial`). |
| `tracers_used` | `400` | Kept tracers that went into the estimate. |
| `grid` | `n 64` and a bounding box `bbox_m` | The estimate is evaluated on a 64 by 64 grid of points covering the tracers. |
| `estimates` | one entry per bandwidth: `bandwidth_m`, `modes`, `peak_density` | For 0.15 m: 22 modes, peak density 0.17558776169992504. For 0.6 m: 1 mode, 0.0980624246550365. For 2.0 m: 1 mode, 0.030283936807237243. |
| `mode_count_varies` | `true` | The mode count is not the same at every bandwidth. |
| `solver` | `samya.elastic.gaussian_kde` and the version | The estimator: a Gaussian bump per tracer. |
| `display_sha256`, `result_sha256` | digests | Digests of the display request and of the display result. The request is hashed as written: a request file that leaves out `grid`, `space` and `include_density` gets a different `display_sha256` from Python's call, which always writes them, even though the estimates are the same. |

A mode is counted as a grid point higher than all its neighbours and above 0.1 % of the peak
([open questions](../open-questions.md)). Another definition of "peak" would give other counts.

From the command line the display takes a saved run and a small request file:

<!-- not-run: a command recipe; the walkthrough above shows the real samya elastic run -->
```bash
samya elastic --manifest crowding-50.json > run.json
samya elastic-display --run run.json --display bandwidths.json
```

with `bandwidths.json` holding `{"bandwidths_m": [0.15, 0.6, 2.0]}`. A display allows at most 16 bandwidths and a
`grid` from 8 to 512 (default 64); see [page 9](09-limits.md).

## Statuses, and what each asks you to do

| Status | When | What to do |
|---|---|---|
| `valid` | The final equilibrium was reached and no triangle is inverted. | Use the run. Compare it with its controls before reading anything into the tears. |
| `valid_with_recovery` | Some triangles inverted, the manifest chose `exclude_tracers`, and everything else is fine. | Use the run, and report `recovery.excluded_tracers` and `recovery.excluded_mass` with it: part of the data was left out. |
| `invalid` | The final equilibrium did not finish (for example the lattice tore into a loaded piece with no support: `no_load_path`), or triangles inverted under `invalidate`. | Do not read the tracers. Read `invalid_reasons`, lower the load or change the lattice, and report the invalid run alongside the valid ones. |

These three runs show each status. They use the treatment's lattice and samples with a larger push;
[`examples/mechanics/elastic_statuses.py`](../../examples/mechanics/elastic_statuses.py) is checked like the
other examples:

<!-- include: examples/mechanics/elastic_statuses.py -->
```python
"""The three statuses of an elastic run: valid is in elastic_experiment.py; here invalid twice and
valid_with_recovery once.

The treatment's lattice and samples with a larger push. At 70 N the lattice tears into a loaded piece with no
support (no_load_path), so the run is invalid. At 4000 N without fracture, triangles turn inside out: invalid
under the rule "invalidate", valid_with_recovery under "exclude_tracers", which leaves their tracers out and
says how many. The numbers are synthetic.

    python elastic_statuses.py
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


def run(pressure: float, fracture: bool, rule: str) -> None:
    r = samya.run_elastic_experiment(
        samya.ElasticExperiment(
            experiment_id="crowding-50",
            lattice=lattice,
            sample_count=400,
            seed=5,
            mean_m=(4.5, 4.5),
            std_m=(1.2, 1.0),
            tolerance=samya.Tolerance(1e-9, 1e-9, 1.0),
            crowding_pressure_N=pressure,
            fracture=fracture,
            inverted_triangle_rule=rule,
        )
    )
    print(f"{pressure} N, fracture={fracture}, {rule}: {r.status}")
    print(f"  invalid_reasons:    {list(r.invalid_reasons)}")
    print(f"  equilibrium:        {r.equilibrium['state']}")
    print(f"  broken / inverted:  {len(r.broken_bonds)} / {len(r.inverted_triangles)}")
    print(f"  pieces:             {r.connected_components}")
    print(f"  recovery:           {r.recovery}")


run(70.0, True, "invalidate")
run(4000.0, False, "invalidate")
run(4000.0, False, "exclude_tracers")
```

It prints:

<!-- include: examples/mechanics/expected/elastic_statuses.txt -->
```text
70.0 N, fracture=True, invalidate: invalid
  invalid_reasons:    ['equilibrium did not finish: no_load_path', '2 inverted triangle(s)']
  equilibrium:        no_load_path
  broken / inverted:  20 / 2
  pieces:             2
  recovery:           {'applied': False, 'excluded_mass': 0.0, 'excluded_tracers': 0, 'rule': 'invalidate'}
4000.0 N, fracture=False, invalidate: invalid
  invalid_reasons:    ['34 inverted triangle(s)']
  equilibrium:        equilibrium
  broken / inverted:  0 / 34
  pieces:             1
  recovery:           {'applied': False, 'excluded_mass': 0.0, 'excluded_tracers': 0, 'rule': 'invalidate'}
4000.0 N, fracture=False, exclude_tracers: valid_with_recovery
  invalid_reasons:    []
  equilibrium:        equilibrium
  broken / inverted:  0 / 34
  pieces:             1
  recovery:           {'applied': True, 'excluded_mass': 0.11250000000000006, 'excluded_tracers': 45, 'rule': 'exclude_tracers'}
```

- At **70 N** with breaking on, 20 bonds break and the lattice tears into 2 pieces. One piece is still loaded
  but holds no supported node, so it has no static equilibrium: `no_load_path`. The run is `invalid` and says
  so, rather than hiding the loose piece. It also has 2 inverted triangles.
- At **4000 N** with unbreakable bonds, nothing tears but the push is so large that 34 triangles turn inside
  out. Under `invalidate` that alone makes the run `invalid`.
- The **same 4000 N run under `exclude_tracers`** is `valid_with_recovery`: the 45 tracers sitting in inverted
  triangles (mass 0.1125, about 11 %) are left out of the moved data and the rule's use is recorded.

The `exclude_tracers` rule does not rescue a run whose equilibrium did not finish. At 70 N with that rule the run
is still `invalid` for `no_load_path`, even though it excludes 29 tracers.

## Common mistakes

- **Reading the tracers of an `invalid` run.** The positions exist, but the lattice they rode on was not in
  equilibrium. Check `status` first, every time.
- **Treating modes as findings.** 22 modes at 0.15 m and 1 mode at 0.6 m come from the same run. Report the
  bandwidth with any mode count, and report how the count changes across bandwidths (`mode_count_varies`).
- **Choosing the inverted-triangle rule after looking.** Switching to `exclude_tracers` because a run came back
  `invalid` changes the experiment after seeing the result. The rule is in the manifest, and in the `run_id`,
  for that reason.
- **Skipping the controls.** Without the zero-crowding run you cannot tell solver noise from an effect; without
  the no-fracture run you cannot tell tears from plain stretching.
- **Expecting `within_tolerance` to be `true` for a treatment.** It only matters for zero crowding.
- **Expecting mass sums to be exactly 1.** They are floating point; see `mass.retained` above.
- **Comparing run IDs of manifests written differently.** The manifest is hashed as written. The no-fracture
  control built in Python writes `"fracture": {"enabled": false}` and gets `run_id` `49bb1ace…`. The same
  control made by editing `crowding-50.json` to `"enabled": false`, with its `protocol` and `overload_rule`
  left in, gets `7cb75040…`, although nothing breaks in either
  ([`examples/mechanics/digests_as_written.py`](../../examples/mechanics/digests_as_written.py) runs both). Write manifests one way, for example always
  from Python or always from one template, or write every default out before hashing
  ([open questions](../open-questions.md#decided-on-2026-12-14)).

## Where this applies

The experiment is a test bench for one idea: that pushing data points apart on a breakable sheet can make
clusters appear. It is a way to see whether such clusters survive controls and bandwidth changes, or whether
they come from the display. The same protocol fits any study where a deformation is applied to sample points
and someone wants to know whether the structure that appears is real: freeze the settings, run controls that
switch off each ingredient, and label every smoothing choice as display, not evidence. The
[elastic experiment guide](../guides/elastic-experiment.md) is the reference form of this page.

## What you learned

- An elastic run is one frozen manifest in, one sealed run out; its `run_id` names the manifest and the solver.
- Crowding pushes the lattice apart where tracers are dense; overloaded bonds break, nodes on tears are
  duplicated, and tracers move with their triangles.
- Two controls, zero crowding and no fracture, separate the tears from solver noise and from plain stretching.
- `valid`, `valid_with_recovery` and `invalid` say whether the tracers can be read; `invalid_reasons` says why
  not.
- A display reads a saved run at several bandwidths and is always labelled `display_sensitivity`: 22, 1 and 1
  modes here, from the same data.

## Next

[7. Counting pieces](07-counting-pieces.md): how many groups a set of points forms at each distance, counted
exactly.
