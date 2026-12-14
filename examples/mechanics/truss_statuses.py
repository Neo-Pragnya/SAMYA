"""The four statuses an equilibrium solve can return, each from a small change to the two-bar truss.

converged:        the truss as built, 120 N pressing down on the joint T.
underdetermined:  R is no longer a support, so bar b can swing about T for free (a mechanism).
no_load_path:     no supports at all: the load has nothing to push against.
resource_limited: the same good truss, but Newton's method may take only one iteration.

    python truss_statuses.py
"""

import samya


def two_bar(supports: tuple[str, ...]) -> samya.ElasticModel:
    return samya.ElasticModel(
        model_id="two-bar",
        topology=samya.Topology.NETWORK,
        dimension=2,
        nodes=(
            samya.Node("L", (0.0, 0.0)),
            samya.Node("R", (4.0, 0.0)),
            samya.Node("T", (2.0, 1.5)),
        ),
        supports=supports,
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
press = (samya.NetworkLoad("T", (0.0, -120.0)),)
cases = (
    ("as built", two_bar(("L", "R")), samya.SolverSettings()),
    ("R not a support", two_bar(("L",)), samya.SolverSettings()),
    ("no supports", two_bar(()), samya.SolverSettings()),
    ("one Newton iteration", two_bar(("L", "R")), samya.SolverSettings(max_iterations=1)),
)

for label, model, settings in cases:
    scenario = samya.NetworkScenario("press-down", tolerance, loads=press, solver=settings)
    r = samya.solve_equilibrium(model, scenario)
    d = r.diagnostics
    print(f"{label}: {r.status.value}")
    print(f"  stop_reason:              {d['stop_reason']}")
    print(f"  mechanism_nodes:          {d['mechanism_nodes']}")
    print(f"  floating_parts:           {d['floating_parts']}")
    print(f"  unsupported_loaded_nodes: {d['unsupported_loaded_nodes']}")
    print(f"  newton_iterations:        {d['newton_iterations']}")
    print(
        f"  leftover force on free nodes: {r.free_residual_inf_N:.1e} N"
        f" (threshold {r.to_dict()['tolerance']['threshold_N']:.2e} N)"
    )
