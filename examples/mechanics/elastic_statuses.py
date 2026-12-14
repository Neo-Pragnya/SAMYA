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
