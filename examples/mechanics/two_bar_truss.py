"""Solve a two-bar truss under three loads and read the forces, the reactions and the energy.

Two springy bars, a and b, run from the supports L (0, 0) and R (4, 0) up to the joint T (2, 1.5); each is
2.5 m long and stretches 20,000 N per metre. A load of 120 N acts on T: straight down, down and to the right,
and straight up. Forces are floating-point numbers; they are printed to two decimals (the solver stops when
the leftover force on T is below the tolerance, about 1e-7 N here).

    python two_bar_truss.py
"""

import samya

truss = samya.ElasticModel(
    model_id="two-bar",
    topology=samya.Topology.NETWORK,
    dimension=2,
    nodes=(
        samya.Node("L", (0.0, 0.0)),
        samya.Node("R", (4.0, 0.0)),
        samya.Node("T", (2.0, 1.5)),
    ),
    supports=("L", "R"),
    members=(
        samya.Member(
            "a",
            stiffness=20000.0,
            law=samya.MemberLaw.SPRING,
            from_node="L",
            to_node="T",
            rest_length=2.5,
        ),
        samya.Member(
            "b",
            stiffness=20000.0,
            law=samya.MemberLaw.SPRING,
            from_node="R",
            to_node="T",
            rest_length=2.5,
        ),
    ),
)
tolerance = samya.Tolerance(absolute_n=1e-9, relative=1e-9, reference_force_n=100.0)

for name, force in (("down", (0.0, -120.0)), ("down-right", (90.0, -120.0)), ("up", (0.0, 120.0))):
    scenario = samya.NetworkScenario(name, tolerance, loads=(samya.NetworkLoad("T", force),))
    r = samya.solve_equilibrium(truss, scenario)
    print(f"load {name} {force} N: {r.status.value}")
    for i, member in enumerate(r.member_ids):
        print(
            f"  member {member}: {r.forces_N[i]:+8.2f} N  {r.states[i]:<11}"
            f" length {r.lengths_m[i]:.4f} m  energy {r.energies_J[i]:.4f} J"
        )
    for node in ("L", "R"):
        rx, ry = r.reaction(node)
        print(f"  support {node} pushes back ({rx:+.2f}, {ry:+.2f}) N")
    x, y = r.position("T")
    print(f"  joint T moved to ({x:.4f}, {y:.4f}) m")
    print(
        f"  total elastic energy {r.total_energy_J:.4f} J;"
        f" Newton iterations {r.diagnostics['newton_iterations']};"
        f" stop_reason {r.diagnostics['stop_reason']}"
    )
