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
